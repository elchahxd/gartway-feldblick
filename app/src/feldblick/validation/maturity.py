"""Reifegrad je Arbeitsablauf nach der TRL-Skala.

Die Einstufung steht mit Nachweisen, fehlenden Nachweisen und Risiken in
`daten/validierung/reifegrad.yaml`. Die Regeln in `ceiling` legen fest, welche Stufe die
Nachweise höchstens tragen. Eine Einstufung darüber wird abgewiesen. `feldblick reifegrad
laden` schreibt jede geänderte Einstufung als neue Fassung nach `trl_assessment`.
"""

from __future__ import annotations

import ast
import json
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import TrlAssessment

WORKFLOWS = (
    "bildzuordnung",
    "artbestimmung",
    "bluetenzaehlung",
    "kronenerkennung",
    "strukturanalyse",
    "zusammensetzung",
    "lebensraumkontext",
    "beschreibung",
)
Workflow = Literal[
    "bildzuordnung",
    "artbestimmung",
    "bluetenzaehlung",
    "kronenerkennung",
    "strukturanalyse",
    "zusammensetzung",
    "lebensraumkontext",
    "beschreibung",
]
LABELS = {
    "bildzuordnung": "Bildzuordnung",
    "artbestimmung": "Artbestimmung",
    "bluetenzaehlung": "Blütenzählung",
    "kronenerkennung": "Kronenerkennung",
    "strukturanalyse": "Strukturanalyse",
    "zusammensetzung": "Zusammensetzung",
    "lebensraumkontext": "Lebensraumkontext",
    "beschreibung": "Beschreibung",
}
EvidenceKind = Literal["dokument", "test", "lauf", "betrieb", "stichprobe"]
# Arten der Prüfung, die eine Messung mit echtem Modell belegen (docs/validierung/kennzahlen.md).
MEASURED = frozenset(
    {
        "mit echtem Modell auf CPU gemessen",
        "auf GPU gemessen",
        "mit echtem Sprachmodell gemessen",
    }
)
# Prüfsatz 6 entsteht aus der Begutachtung im Betrieb (docs/validierung/pruefsaetze.md).
FIELD_DATASET = "REVIEW"
EVIDENCE_LABELS = {
    "dokument": "Dokument",
    "test": "Test",
    "lauf": "Lauf",
    "betrieb": "Betrieb",
    "stichprobe": "Stichprobe",
}
DEFAULT_FILE = Path("daten/validierung/reifegrad.yaml")
DOC_START = "<!-- reifegrad:anfang -->"
DOC_END = "<!-- reifegrad:ende -->"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Evidence(_Model):
    """Ein Nachweis. `ziel` ist ein Pfad im Repository, bei Tests mit `::` und Testname."""

    art: EvidenceKind
    ziel: str = Field(min_length=3, max_length=300)
    beschreibung: str = Field(min_length=5, max_length=400)
    pruefung: str | None = None
    pruefsatz_art: str | None = None

    @model_validator(mode="after")
    def _run_fields(self) -> Evidence:
        if self.art == "lauf" and not self.pruefung:
            raise ValueError("Ein Lauf nennt die Art der Prüfung")
        if self.art != "lauf" and (self.pruefung or self.pruefsatz_art):
            raise ValueError("Art der Prüfung und Prüfsatz gibt es nur bei Läufen")
        if self.art == "test" and "::" not in self.ziel:
            raise ValueError("Ein Test wird als Datei::Testname angegeben")
        return self


class Assessment(_Model):
    ablauf: Workflow
    stufe: int = Field(ge=1, le=9)
    begruendung: str = Field(min_length=10, max_length=1000)
    nachweise: tuple[Evidence, ...] = Field(min_length=1)
    fehlend: tuple[str, ...] = Field(min_length=1)
    risiken: tuple[str, ...] = Field(min_length=1)

    def content(self) -> dict[str, Any]:
        """Inhalt, wie er in `trl_assessment` steht."""
        return {
            "level": self.stufe,
            "rationale": self.begruendung,
            "evidence": [e.model_dump(exclude_none=True) for e in self.nachweise],
            "missing": list(self.fehlend),
            "risks": list(self.risiken),
        }


class MaturityFile(_Model):
    version: int = Field(ge=1)
    stand: date
    ablaeufe: tuple[Assessment, ...]

    @model_validator(mode="after")
    def _complete(self) -> MaturityFile:
        names = [a.ablauf for a in self.ablaeufe]
        if sorted(names) != sorted(WORKFLOWS):
            raise ValueError("Jeder Arbeitsablauf steht genau einmal in der Datei")
        for item in self.ablaeufe:
            highest, reason = ceiling(item.nachweise)
            if item.stufe > highest:
                raise ValueError(
                    f"{item.ablauf} ist mit Stufe {item.stufe} höher eingestuft, als die "
                    f"Nachweise tragen (höchstens {highest}, es fehlt {reason})"
                )
        return self


def ceiling(evidence: tuple[Evidence, ...]) -> tuple[int, str]:
    """Höchste Stufe, die die Nachweise tragen, und was für die nächste fehlt."""
    kinds = {e.art for e in evidence}
    measured = [e for e in evidence if e.art == "lauf" and e.pruefung in MEASURED]
    if "test" not in kinds:
        return 2, "ein Test, der den Ablauf an Beispielen zeigt"
    if not measured:
        return 3, "ein abgelegter Lauf mit echtem Modell auf einem Prüfsatz"
    in_field = [e for e in measured if e.pruefsatz_art == FIELD_DATASET]
    if not in_field or "betrieb" not in kinds:
        return 4, "eine Messung auf Daten aus dem Einsatzumfeld im betriebenen System"
    if "stichprobe" not in kinds:
        return 5, "eine Messung über die Zufallsstichprobe der Begutachtung im Betrieb"
    return 6, "nichts, die Skala dieser Anwendung endet mit Stufe 6"


def load(path: Path = DEFAULT_FILE) -> MaturityFile:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return MaturityFile.model_validate(data)


def _test_names(source: str) -> set[str]:
    tree = ast.parse(source)
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            names.add(node.name)
    return names


def resolve(evidence: Evidence, root: Path) -> str | None:
    """Prüft, ob ein Nachweis auf einen vorhandenen Lauf, Test oder ein Dokument zeigt.
    Gibt den Befund zurück oder None, wenn der Nachweis stimmt."""
    if evidence.art == "test":
        file, name = evidence.ziel.split("::", 1)
        path = root / file
        if not path.is_file():
            return f"Testdatei {file} fehlt"
        if name not in _test_names(path.read_text(encoding="utf-8")):
            return f"Test {name} fehlt in {file}"
        return None
    path = root / evidence.ziel
    if evidence.art != "lauf":
        return None if path.is_file() else f"Dokument {evidence.ziel} fehlt"
    meta_path = path / "lauf.json"
    if not meta_path.is_file():
        return f"Lauf {evidence.ziel} ist nicht abgelegt"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("art_der_pruefung") != evidence.pruefung:
        return f"Lauf {evidence.ziel} ist {meta.get('art_der_pruefung')}"
    if evidence.pruefsatz_art and meta.get("pruefsatz_art") != evidence.pruefsatz_art:
        return f"Lauf {evidence.ziel} lief auf einem Prüfsatz der Art {meta.get('pruefsatz_art')}"
    if not (path / "kennzahlen.json").is_file():
        return f"Lauf {evidence.ziel} hat keine Kennzahlen"
    return None


def problems(file: MaturityFile, root: Path) -> list[str]:
    found = []
    for item in file.ablaeufe:
        for evidence in item.nachweise:
            problem = resolve(evidence, root)
            if problem:
                found.append(f"{item.ablauf}: {problem}")
    return found


async def store(db: AsyncSession, file: MaturityFile) -> list[str]:
    """Schreibt jede geänderte Einstufung als neue Fassung. Gibt die geänderten Abläufe zurück."""
    assessed = datetime.combine(file.stand, time(12, 0), tzinfo=UTC)
    changed: list[str] = []
    for item in file.ablaeufe:
        latest = await db.scalar(
            select(TrlAssessment)
            .where(TrlAssessment.workflow == item.ablauf)
            .order_by(TrlAssessment.version.desc())
            .limit(1)
        )
        content = item.content()
        if (
            latest is not None
            and {
                "level": latest.level,
                "rationale": latest.rationale,
                "evidence": latest.evidence,
                "missing": latest.missing,
                "risks": latest.risks,
            }
            == content
        ):
            continue
        db.add(
            TrlAssessment(
                workflow=item.ablauf,
                level=item.stufe,
                rationale=item.begruendung,
                evidence=content["evidence"],
                missing=content["missing"],
                risks=content["risks"],
                assessed_at=assessed,
                version=(latest.version + 1) if latest else 1,
            )
        )
        changed.append(item.ablauf)
    await db.flush()
    return changed


async def current(db: AsyncSession) -> list[TrlAssessment]:
    """Jüngste Fassung je Arbeitsablauf in der Reihenfolge von WORKFLOWS."""
    rows = await db.scalars(select(TrlAssessment).order_by(TrlAssessment.version))
    latest = {row.workflow: row for row in rows}
    return [latest[name] for name in WORKFLOWS if name in latest]


def _evidence_line(evidence: Evidence) -> str:
    target = f"`{evidence.ziel}`"
    if evidence.art == "lauf":
        return f"- Lauf {target}, {evidence.pruefung}. {evidence.beschreibung}"
    return f"- {EVIDENCE_LABELS[evidence.art]} {target}. {evidence.beschreibung}"


def render(file: MaturityFile) -> str:
    """Abschnitt „Stand je Arbeitsablauf“ für docs/validierung/reifegrad.md."""
    lines = [
        DOC_START,
        "",
        f"Stand {file.stand:%d.%m.%Y}, Fassung {file.version} der Einstufung.",
        "",
        "| Arbeitsablauf | Stufe | höchstens nach den Nachweisen |",
        "|---|---|---|",
    ]
    for item in file.ablaeufe:
        highest, _ = ceiling(item.nachweise)
        lines.append(f"| {LABELS[item.ablauf]} | TRL {item.stufe} | TRL {highest} |")
    for item in file.ablaeufe:
        highest, reason = ceiling(item.nachweise)
        if item.stufe < highest:
            gap = (
                f"Nach den Regeln trügen die Nachweise Stufe {highest}. In der Sache fehlt für "
                "die nächste Stufe"
            )
        else:
            gap = f"Für die nächste Stufe fehlt nach den Regeln {reason}. Im Einzelnen"
        lines += [
            "",
            f"### {LABELS[item.ablauf]}, TRL {item.stufe}",
            "",
            item.begruendung,
            "",
            "Nachweise",
            "",
            *[_evidence_line(e) for e in item.nachweise],
            "",
            gap,
            "",
            *[f"- {m}" for m in item.fehlend],
            "",
            "Risiken",
            "",
            *[f"- {r}" for r in item.risiken],
        ]
    lines += ["", DOC_END]
    return "\n".join(lines)


def replace_block(document: str, block: str) -> str:
    start = document.index(DOC_START)
    end = document.index(DOC_END) + len(DOC_END)
    return document[:start] + block + document[end:]
