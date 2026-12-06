"""Befehle der Kommandozeile für Validierungsläufe."""

from __future__ import annotations

import asyncio
import json
import shutil
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis import species, uncertainty
from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.db.models import CandidateList, Dataset, ModelRegistry, RunStatus, ValidationRun
from feldblick.errors import (
    CalibrationNotPossibleError,
    ConflictError,
    SimulatorCalibrationError,
)
from feldblick.validation import report, runconfig
from feldblick.validation import run as validation_run
from feldblick.validation.evaluate import _combine
from feldblick.validation.split import CALIBRATION

WORKFLOWS = runconfig.WORKFLOWS
POLL_SECONDS = 5.0
# Fehlt die richtige Art unter den Kandidaten, ist der Konformitätswert unendlich. Gespeichert
# wird 2, das wirkt gleich, weil die kumulierte Wahrscheinlichkeit höchstens 1 erreicht.
MISSING_SCORE = 2.0


async def _dataset(slug: str, version: str | None) -> Dataset:
    async with db_session.session_scope() as db:
        query = select(Dataset).where(Dataset.slug == slug)
        if version:
            query = query.where(Dataset.version == version)
        dataset = await db.scalar(query.order_by(Dataset.version.desc()).limit(1))
    if dataset is None:
        raise SystemExit(f"Prüfsatz {slug} ist nicht geladen (feldblick pruefsaetze laden).")
    return dataset


async def run(
    settings: Settings,
    *,
    slug: str,
    version: str | None,
    workflow: str,
    config_path: Path,
    simulator: bool,
    wait: bool,
    report_dir: Path | None,
) -> str:
    config = runconfig.load(config_path)
    dataset = await _dataset(slug, version)
    async with db_session.session_scope() as db:
        created = await validation_run.create(
            db,
            dataset=dataset,
            workflow=workflow,  # type: ignore[arg-type]
            config=config,
            simulator=simulator,
        )
        run_id = created.id
    if not wait:
        return f"Lauf {run_id} angelegt."
    while True:
        await asyncio.sleep(POLL_SECONDS)
        async with db_session.session_scope() as db:
            current = await db.get(ValidationRun, run_id)
            assert current is not None
            status, progress = current.status, current.progress
        if status in (RunStatus.SUCCEEDED, RunStatus.FAILED):
            break
        print(f"Lauf {run_id}: {status.value}, Fortschritt {progress:.0%}", flush=True)
    if report_dir is not None:
        await copy_report(settings, str(run_id), report_dir)
    return f"Lauf {run_id} {status.value}."


async def copy_report(settings: Settings, run_id: str, target: Path) -> str:
    async with db_session.session_scope() as db:
        current = await db.get(ValidationRun, uuid.UUID(run_id))
    if current is None or current.report_path is None:
        raise SystemExit(f"Lauf {run_id} hat noch keinen Bericht.")
    source = (settings.data_dir / current.report_path).parent
    await asyncio.to_thread(shutil.copytree, source, target, dirs_exist_ok=True)
    return f"Bericht nach {target} kopiert."


async def reevaluate(run_id: str) -> str:
    """Wertet einen abgeschlossenen Lauf neu aus, ohne die Aufträge neu zu rechnen."""
    async with db_session.session_scope() as db:
        current = await db.get(ValidationRun, uuid.UUID(run_id))
        if current is None:
            raise SystemExit("Den Lauf gibt es nicht.")
        if current.status not in (RunStatus.SUCCEEDED, RunStatus.FAILED):
            raise SystemExit(f"Lauf {run_id} ist noch nicht abgeschlossen.")
        await validation_run.enqueue_evaluation(db, current, again=True)
    return f"Auswertung von Lauf {run_id} angelegt, der App-Worker schreibt den Bericht neu."


async def compare(run_ids: list[str], target: Path) -> str:
    pairs: list[tuple[ValidationRun, Dataset | None]] = []
    async with db_session.session_scope() as db:
        for run_id in run_ids:
            current = await db.get(ValidationRun, uuid.UUID(run_id))
            if current is None or current.status is not RunStatus.SUCCEEDED:
                raise SystemExit(f"Lauf {run_id} ist nicht abgeschlossen.")
            dataset = await db.get(Dataset, current.dataset_id) if current.dataset_id else None
            pairs.append((current, dataset))
    if len({r.workflow for r, _ in pairs}) != 1:
        raise SystemExit("Verglichen werden nur Läufe desselben Ablaufs.")
    text = report.compare(pairs)

    def save() -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    await asyncio.to_thread(save)
    return f"Vergleich nach {target} geschrieben."


@dataclass(frozen=True)
class Activated:
    model: str
    version: int
    temperature: float
    examples: int


async def activate(settings: Settings, run_id: str, reason: str) -> str:
    """Neue Fassung der Kalibrierung aus dem Kalibrierteil eines Laufs der Artbestimmung."""
    async with db_session.session_scope() as db:
        current = await db.get(ValidationRun, uuid.UUID(run_id))
        if current is None:
            raise SystemExit("Den Lauf gibt es nicht.")
        try:
            done = await activate_run(db, settings, current, reason)
        except ConflictError as error:
            raise SystemExit(error.message_de) from None
    return (
        f"Kalibrierung für {done.model} in Fassung {done.version} aktiv, "
        f"Temperatur {done.temperature:.3f}, {done.examples} Beispiele."
    )


async def activate_run(
    db: AsyncSession, settings: Settings, current: ValidationRun, reason: str
) -> Activated:
    """Kalibrierung aus dem Kalibrierteil eines Laufs als neue aktive Fassung im Register."""
    if current.workflow != "artbestimmung" or current.status is not RunStatus.SUCCEEDED:
        raise CalibrationNotPossibleError("lauf_ungeeignet")
    # Gegen den Simulator gilt eine Kalibrierung nur dort, wo auch die Analysen simuliert sind.
    if current.simulator and settings.gpu_provider != "simulator":
        raise SimulatorCalibrationError("simulator")
    dataset = await db.get(Dataset, current.dataset_id) if current.dataset_id else None
    rows = [r for r in await validation_run.rows_of(db, current) if r.split == CALIBRATION]
    models = {(r.predicted["modell"]["name"], r.predicted["modell"]["revision"]) for r in rows}
    if len(models) != 1:
        raise CalibrationNotPossibleError("modelle")
    name, revision = models.pop()
    logits = [np.asarray(r.predicted["werte"], dtype=float) for r in rows]
    keys = [[int(k) for k in r.predicted["keys"]] for r in rows]
    labels = [
        k.index(int(r.expected["taxon_key"])) if int(r.expected["taxon_key"]) in k else -1
        for k, r in zip(keys, rows, strict=True)
    ]
    temperature = uncertainty.fit_temperature(logits, labels)
    probabilities = [uncertainty.softmax(v, temperature) for v in logits]
    # Die Kalibrierung speichert die Werte des Standardverfahrens LAC (E-291).
    scores = [
        uncertainty.conformity_score(p, y) for p, y in zip(probabilities, labels, strict=True)
    ]
    prior_block = current.metrics.get("kennzahlen", {}).get("vorwissen", {})
    weight: float | None = None
    prior_scores: list[float] | None = None
    if prior_block.get("status") == "gemessen":
        from feldblick.validation.prior import priors_for

        config = runconfig.RunConfig.model_validate(current.config)
        priors = await priors_for(db, settings, rows, config.species.candidate_list)
        weight = float(prior_block["gewicht"])
        prior_scores = [
            min(
                uncertainty.conformity_score(_combine(p, priors[r.external_id], weight), y),
                MISSING_SCORE,
            )
            for p, y, r in zip(probabilities, labels, rows, strict=True)
            if r.external_id in priors
        ]
    # Die Kalibrierung gilt nur für die Artengruppe der Liste, mit der der Lauf rechnete.
    listed = (current.config.get("species") or {}).get("candidate_list")
    group = await db.scalar(select(CandidateList.group).where(CandidateList.slug == listed))
    previous = await db.scalar(
        select(ModelRegistry)
        .where(ModelRegistry.task == species.TASK, ModelRegistry.name == name)
        .order_by(ModelRegistry.config_version.desc())
        .limit(1)
    )
    entry = await species.activate_calibration(
        db,
        model=name,
        revision=revision,
        source=previous.source if previous else name,
        license=previous.license if previous else "siehe docs/modellwahl.md",
        temperature=temperature,
        conformal_scores=[min(s, MISSING_SCORE) for s in scores],
        dataset={
            "pruefsatz": dataset.slug if dataset else None,
            "version": dataset.version if dataset else None,
            "lauf": str(current.id),
            "kalibrierteil": len(rows),
            "artengruppe": group,
        },
        reason=reason,
        prior_weight=weight,
        prior_scores=prior_scores,
    )
    return Activated(name, entry.config_version, temperature, len(rows))


async def export_calibrations(settings: Settings, run_ids: list[str], target: Path) -> str:
    """Schreibt die Kalibrierung aus dem Kalibrierteil mehrerer Läufe in eine Datei, die mit
    der Anwendung ausgeliefert wird. Das Register der Datenbank bleibt unverändert, die
    Fassungen werden nur in einer Transaktion berechnet, die danach verworfen wird."""
    from feldblick.server.routes.operations_models import locked_models

    locked = {m.name: m for m in locked_models()}
    found: dict[str, dict[str, object]] = {}
    lines: list[str] = []
    async with db_session.session_scope() as db:
        for run_id in run_ids:
            current = await db.get(ValidationRun, uuid.UUID(run_id))
            if current is None:
                raise SystemExit(f"Den Lauf {run_id} gibt es nicht.")
            done = await activate_run(db, settings, current, "")
            entry = await db.scalar(
                select(ModelRegistry).where(
                    ModelRegistry.task == species.TASK,
                    ModelRegistry.name == done.model,
                    ModelRegistry.active,
                )
            )
            if entry is None:
                raise SystemExit(f"Für {done.model} entstand keine Fassung.")
            if done.model in found:
                raise SystemExit(f"Zwei Läufe für {done.model}, bitte nur einen angeben.")
            lock = locked.get(done.model)
            found[done.model] = {
                "name": done.model,
                "revision": entry.revision,
                "source": lock.source if lock else entry.source,
                "license": lock.license if lock else entry.license,
                "reason": (
                    f"Mitgelieferte Kalibrierung aus Lauf {run_id[:8]} auf "
                    f"{entry.config['dataset'].get('pruefsatz')} "
                    f"{entry.config['dataset'].get('version')}"
                ),
                "config": entry.config,
            }
            lines.append(
                f"{done.model}: Temperatur {done.temperature:.3f}, {done.examples} Beispiele, "
                f"Lauf {run_id}"
            )
        await db.rollback()
    content = {
        "beschreibung": (
            "Temperatur, Konformitätswerte und Vorwissen je Modell der Artbestimmung aus dem "
            "Kalibrierteil der genannten Läufe, mit echtem Modell auf CPU gemessen. Die Anwendung "
            "spielt einen Eintrag ein, wenn das Modell noch keinen im Register hat."
        ),
        "modelle": [found[name] for name in sorted(found)],
    }
    _write_json(target, content)
    return "\n".join(sorted(lines))


def _write_json(target: Path, content: Mapping[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(content, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
