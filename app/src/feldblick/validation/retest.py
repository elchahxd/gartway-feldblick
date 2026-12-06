"""Nachtest auf dem Begutachtungs-Prüfsatz nach geänderter Modellkonfiguration.

Der Stand der Modellkonfiguration ist ein Fingerabdruck aus dem aktiven Eintrag der
Artbestimmung im Modellregister (Modell, Revision, Fassung der Kalibrierung) und den Schwellen
der Prüfliste. Der Takt des App-Workers vergleicht ihn mit dem letzten Nachtest je Projekt. Hat
ein Projekt genug begutachtete Bestimmungen und noch keinen Nachtest, entsteht ein erster Lauf
als Bezug. Ändert sich der Stand, entsteht ein neuer Lauf, der seinen Vorgänger kennt. Beide
Läufe vergleicht `feldblick.validation.report.compare` wie jeden anderen Vergleich.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import instance_store
from feldblick.analysis import species
from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.db.models import (
    CandidateList,
    Dataset,
    DatasetItem,
    DatasetKind,
    ModelRegistry,
    Photo,
    RunStatus,
    SpeciesPrediction,
    Split,
    ValidationRun,
)
from feldblick.logs import get_logger
from feldblick.validation import run as validation_run
from feldblick.validation import runconfig

log = get_logger("feldblick.nachtest")

KEY = "nachtest"
# Unter dieser Zahl begutachteter Bestimmungen im Prüfteil sagt ein Nachtest nichts.
MIN_ITEMS = 5
CONFIG_FILE = Path("config/validierung/standard.yaml")
INTERVAL_SECONDS = 60.0
_last_tick = 0.0


async def fingerprint(db: AsyncSession) -> tuple[str, dict[str, Any]]:
    """Stand der Modellkonfiguration als Prüfsumme und lesbare Angaben."""
    entries = list(
        await db.scalars(
            select(ModelRegistry)
            .where(ModelRegistry.task == species.TASK, ModelRegistry.active)
            .order_by(ModelRegistry.name)
        )
    )
    thresholds = (await instance_store.current(db)).review
    # Jedes Modell hat seine eigene aktive Fassung (E-290). Ändert sich eine, gilt der Stand
    # als neu.
    state: dict[str, Any] = {
        "modelle": [
            {"modell": e.name, "revision": e.revision, "fassung": e.config_version} for e in entries
        ],
        "schwellen": thresholds.model_dump(mode="json"),
    }
    digest = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
    return digest[:16], state


def _config(candidate_list: str | None, settings: Settings) -> runconfig.RunConfig:
    """Standardkonfiguration ohne Vorwissen mit der Kandidatenliste des Projekts. Die Aufträge
    rechnet das Modell, das die Worker gerade für die Artbestimmung nutzen, also der neue Stand.
    Ohne GPU-Anbieter rechnet der Nachtest auf der CPU."""
    base = runconfig.load(CONFIG_FILE)
    changes: dict[str, Any] = {"prior": False}
    if candidate_list:
        changes["candidate_list"] = candidate_list
    if settings.gpu_provider == "none":
        changes["queue"] = "CPU"
    section = base.species.model_copy(update=changes)
    return base.model_copy(
        update={
            "name": KEY,
            "version": 1,
            "reason": "Nachtest auf dem Begutachtungs-Prüfsatz nach neuer Modellkonfiguration.",
            "species": section,
        }
    )


async def _usable(db: AsyncSession, dataset: Dataset) -> int:
    count = await db.scalar(
        select(func.count(DatasetItem.id)).where(
            DatasetItem.dataset_id == dataset.id,
            DatasetItem.split == Split.TEST,
            DatasetItem.labels.has_key("taxon_key"),
        )
    )
    return int(count or 0)


async def _candidate_list(db: AsyncSession, project_id: uuid.UUID | None) -> str | None:
    """Die Kandidatenliste, mit der das Projekt am häufigsten bestimmt hat."""
    if project_id is None:
        return None
    count = func.count(SpeciesPrediction.id)
    return await db.scalar(
        select(CandidateList.slug)
        .join(SpeciesPrediction, SpeciesPrediction.candidate_list_id == CandidateList.id)
        .join(Photo, Photo.id == SpeciesPrediction.photo_id)
        .where(Photo.project_id == project_id)
        .group_by(CandidateList.slug)
        .order_by(count.desc(), CandidateList.slug)
        .limit(1)
    )


async def latest(db: AsyncSession, dataset_id: uuid.UUID) -> ValidationRun | None:
    return await db.scalar(
        select(ValidationRun)
        .where(ValidationRun.dataset_id == dataset_id, ValidationRun.context.has_key(KEY))
        .order_by(ValidationRun.created_at.desc())
        .limit(1)
    )


async def plan(db: AsyncSession, settings: Settings) -> list[ValidationRun]:
    """Legt für jedes Projekt mit neuem Stand einen Nachtest an."""
    digest, state = await fingerprint(db)
    created: list[ValidationRun] = []
    datasets = list(await db.scalars(select(Dataset).where(Dataset.kind == DatasetKind.REVIEW)))
    for dataset in datasets:
        if await _usable(db, dataset) < MIN_ITEMS:
            continue
        previous = await latest(db, dataset.id)
        if previous is not None:
            if previous.status in (RunStatus.QUEUED, RunStatus.RUNNING):
                continue
            if previous.context[KEY].get("stand") == digest:
                continue
        created_run = await validation_run.create(
            db,
            dataset=dataset,
            workflow="artbestimmung",
            config=_config(await _candidate_list(db, dataset.project_id), settings),
            simulator=settings.gpu_provider == "simulator",
        )
        created_run.context = {
            KEY: {
                "stand": digest,
                "angaben": state,
                "vorher": str(previous.id) if previous is not None else None,
                "projekt": str(dataset.project_id) if dataset.project_id else None,
            }
        }
        created.append(created_run)
        log.info(
            "nachtest_angelegt",
            extra={"lauf": str(created_run.id), "vorher": str(previous.id) if previous else None},
        )
    await db.flush()
    return created


async def retest_tick(settings: Settings) -> None:
    """Prüft höchstens einmal je Minute, ob ein Nachtest fällig ist."""
    global _last_tick
    now = time.monotonic()
    if now - _last_tick < INTERVAL_SECONDS:
        return
    _last_tick = now
    async with db_session.session_scope() as db:
        await plan(db, settings)
