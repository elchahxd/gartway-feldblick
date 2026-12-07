"""Erzeugung, Prüfung und Ablage der ökologischen Beschreibung.

Die App-Aufgabe `summary` stellt das Belegpaket zusammen, fragt das Sprachmodell je
Sprache mit strukturierter Ausgabe, prüft jeden Satz gegen das Paket und legt das Ergebnis
als neue Version in `summary` ab, als Entwurf und als automatisch erstellt gekennzeichnet.
Reicht das Paket nicht, steht ein fester Hinweis statt einer Beschreibung.
"""

from __future__ import annotations

import hashlib
import re
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import __version__
from feldblick.config import Settings
from feldblick.db.models import Job, Summary, SummaryScope, SummaryStatus
from feldblick.errors import NotFoundError
from feldblick.instance import SummarySettings
from feldblick.llm.client import LlmClient, TokenBudget
from feldblick.logs import get_logger
from feldblick.summary import check
from feldblick.summary.package import Package, build, known_genera
from feldblick.worker import app_task

log = get_logger("feldblick.beschreibung")

TASK = "summary"
LANGUAGES = ("de", "en")
PROMPT_VERSION = "beschreibung-v4"
PROMPTS = Path(__file__).parent / "prompts"
MAX_TOKENS = 1200
TEMPERATURE = 0.0
SEED = 0
CHECK_VERSION = 2

SCOPE_WORDS = {
    SummaryScope.PHOTO: ("das Foto", "the photo"),
    SummaryScope.PLOT: ("die Probefläche", "the plot"),
    SummaryScope.SURVEY: ("die Erhebung", "the survey"),
}
TASK_TEXT = {
    "de": (
        "Schreibe drei bis acht Sätze über {scope}. Antworte als JSON-Objekt mit dem Feld "
        '"saetze", einer Liste von Objekten mit "text" (ein Satz) und "belege" (Marken wie "B1").'
    ),
    "en": (
        "Write three to eight sentences about {scope}. Answer with a JSON object with the field "
        '"saetze", a list of objects with "text" (one sentence) and "belege" (markers like "B1").'
    ),
}
NOT_ENOUGH = {
    "de": (
        "Für eine Beschreibung reichen die Belege noch nicht aus. Sie entsteht, sobald mehr "
        "Ergebnisse vorliegen, etwa bestätigte Bestimmungen, Zählungen oder Angaben zur "
        "Landbedeckung."
    ),
    "en": (
        "The evidence is not yet sufficient for a description. It will be created once more "
        "results are available, such as confirmed identifications, counts or land cover."
    ),
}
NOTHING_SUPPORTED = {
    "de": (
        "Aus den Belegen ließ sich keine geprüfte Beschreibung erstellen. Kein erzeugter Satz "
        "hat die Belegprüfung bestanden."
    ),
    "en": (
        "No checked description could be created from the evidence. No generated sentence "
        "passed the evidence check."
    ),
}
UNSUPPORTED_NOTE = {"de": "(nicht belegt)", "en": "(not supported)"}
MARKERS = re.compile(r"\s*\[(B\d+(?:\s*,\s*B\d+)*)\]")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


class Sentence(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    belege: list[str] = Field(default_factory=list, max_length=8)


class Answer(BaseModel):
    saetze: list[Sentence] = Field(min_length=1, max_length=12)


@cache
def prompt(language: str) -> tuple[str, str]:
    """Systemprompt und seine Prüfsumme."""
    text = (PROMPTS / f"{PROMPT_VERSION}.{language}.txt").read_text(encoding="utf-8").strip()
    return text, hashlib.sha256(text.encode()).hexdigest()


def messages(package: Package, language: str) -> list[dict[str, str]]:
    system, _ = prompt(language)
    scope = SCOPE_WORDS[package.scope][0 if language == "de" else 1]
    task = TASK_TEXT[language].format(scope=scope)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"{package.render(language)}\n{task}"},
    ]


def apply_check(
    sentences: list[tuple[str, list[str]]],
    package: Package,
    language: str,
    genera: set[str],
    mode: str,
) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Prüft die Sätze und baut Text, Satzliste und Prüfbericht."""
    rows: list[dict[str, Any]] = []
    kept: list[str] = []
    findings: Counter[str] = Counter()
    for text, markers in sentences:
        result = check.check_sentence(text, markers, package, language, genera)
        findings.update(result.findings)
        if result.supported:
            rows.append(result.as_json("belegt"))
            kept.append(result.text)
        elif mode == "markieren":
            rows.append(result.as_json("markiert"))
            kept.append(f"{result.text} {UNSUPPORTED_NOTE[language]}")
        else:
            rows.append(result.as_json("entfernt"))
    statuses = Counter(r["status"] for r in rows)
    report = {
        "pruefung": CHECK_VERSION,
        "modus": mode,
        "saetze": len(rows),
        "belegt": statuses["belegt"],
        "markiert": statuses["markiert"],
        "entfernt": statuses["entfernt"],
        "befunde": dict(sorted(findings.items())),
    }
    return " ".join(kept), rows, report


def split_edited(text: str) -> list[tuple[str, list[str]]]:
    """Zerlegt einen bearbeiteten Text in Sätze mit den Marken in eckigen Klammern."""
    sentences: list[tuple[str, list[str]]] = []
    for part in SENTENCE_END.split(text.strip()):
        markers = [m.strip() for group in MARKERS.findall(part) for m in group.split(",")]
        plain = MARKERS.sub("", part).strip()
        if plain:
            sentences.append((plain, markers))
    return sentences


async def next_version(db: AsyncSession, scope: SummaryScope, scope_id: str, language: str) -> int:
    current = await db.scalar(
        select(func.max(Summary.version)).where(
            Summary.scope == scope,
            Summary.scope_id == uuid.UUID(scope_id),
            Summary.language == language,
        )
    )
    return int(current or 0) + 1


@dataclass
class Composed:
    """Geprüfter Text ohne Ablage, etwa für den Validierungslauf."""

    body: str
    rows: list[dict[str, Any]]
    report: dict[str, Any]
    model: str
    seconds: float


async def compose(
    llm: LlmClient,
    package: Package,
    language: str,
    rules: SummarySettings,
    genera: set[str],
) -> Composed:
    """Erzeugt und prüft die Beschreibung eines Belegpakets."""
    started = time.perf_counter()
    _, prompt_sha = prompt(language)
    report: dict[str, Any] = {
        "prompt_sha256": prompt_sha,
        "parameter": {"temperature": TEMPERATURE, "seed": SEED, "max_tokens": MAX_TOKENS},
        "code_version": __version__,
        "belege": len(package.items),
        "belege_tragend": package.substantive,
        "belege_verdaechtig": sum(1 for i in package.items if i.suspicious),
    }
    model = llm.settings.llm_model
    if package.substantive < rules.min_evidence:
        body = NOT_ENOUGH[language]
        rows: list[dict[str, Any]] = []
        report |= {"ausreichend": False}
    else:
        result = await llm.structured(
            messages(package, language),
            Answer,
            name="beschreibung",
            max_tokens=MAX_TOKENS,
            seed=SEED,
        )
        model = result.results[-1].model
        sentences = [(s.text, s.belege) for s in result.value.saetze]
        body, rows, checked = apply_check(sentences, package, language, genera, rules.unsupported)
        report |= checked | {
            "ausreichend": True,
            "versuche": result.attempts,
            "tokens": sum(r.usage.total for r in result.results),
        }
        if not body:
            body = NOTHING_SUPPORTED[language]
            report["ohne_belegte_saetze"] = True
    return Composed(body, rows, report, model, time.perf_counter() - started)


async def describe(
    db: AsyncSession,
    llm: LlmClient,
    package: Package,
    language: str,
    rules: SummarySettings,
    genera: set[str],
    created_by: uuid.UUID | None,
) -> Summary:
    composed = await compose(llm, package, language, rules, genera)
    summary = Summary(
        scope=package.scope,
        scope_id=uuid.UUID(package.scope_id),
        language=language,
        version=await next_version(db, package.scope, package.scope_id, language),
        body=composed.body,
        sentences=composed.rows,
        evidence_package=package.as_json(),
        check_report=composed.report,
        prompt_version=PROMPT_VERSION,
        model=composed.model,
        generated=True,
        edited=False,
        status=SummaryStatus.DRAFT,
        created_by=created_by,
    )
    db.add(summary)
    await db.flush()
    return summary


@app_task(TASK)
async def run(db: AsyncSession, settings: Settings, job: Job) -> dict[str, Any]:
    """Ökologische Beschreibung in den angeforderten Sprachen."""
    from feldblick.analysis import species

    scope = SummaryScope(job.params["scope"])
    instance = await species.instance_settings(db)
    rules = instance.summary
    genera = await known_genera(db)
    budget = TokenBudget(rules.token_budget)
    created: list[str] = []
    async with LlmClient(settings, budget=budget) as llm:
        scope_id = uuid.UUID(str(job.params["scope_id"]))
        package = await build(db, scope, scope_id, settings=settings, llm=llm)
        if package is None:
            raise NotFoundError()
        for language in job.params.get("languages") or LANGUAGES:
            summary = await describe(db, llm, package, language, rules, genera, job.created_by)
            created.append(str(summary.id))
    log.info(
        "beschreibung",
        extra={"bereich": scope.value, "belege": len(package.items), "tokens": budget.used},
    )
    return {"beschreibungen": created, "tokens": budget.used}
