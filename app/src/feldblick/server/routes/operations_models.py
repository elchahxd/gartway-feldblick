"""Betrieb: Modellregister mit Versionen und Lizenzen, aktive Konfiguration und Nachtest."""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from feldblick import audit, instance_store
from feldblick.db.models import ModelRegistry
from feldblick.errors import NotFoundError
from feldblick.server.deps import Access, CurrentPrincipal, DbSession, access

router = APIRouter(prefix="/api/v1/operations", tags=["Betrieb"])

LOCK_FILE = Path(__file__).resolve().parents[5] / "deploy" / "modelle.lock"
# Prüfsatz und Arbeitsablauf, mit denen eine Änderung je Aufgabe des Registers
# nachgeprüft wird. Die Schwellen der Begutachtung gehören zur Artbestimmung.
RETEST: dict[str, tuple[str, str]] = {
    "species": ("pflanzen-de-2026", "artbestimmung"),
    "detection": ("blueten-ewd", "blueten"),
    "crowns": ("baumkronen-neon", "kronen"),
}
REVIEW_TASK = "species"
# Standardeinsatz der Modelle der Artbestimmung (E-284). Dieselben Werte stehen in den
# Vorlagen als ANALYSE_BEVORZUGT_GPU, ein Test vergleicht beide.
STANDARD_USE: dict[str, str] = {"bioclip-2": "cpu", "bioclip-2.5-vith14": "gpu"}


class LockedModel(BaseModel):
    name: str
    task: str
    source: str
    revision: str
    license: str
    access: str
    files: int
    bytes: int
    # Gerät, auf dem das Modell Standard ist, sonst None.
    standard_use: str | None = None


class RegistryEntry(BaseModel):
    id: str
    task: str
    name: str
    source: str
    revision: str
    license: str
    config_version: int
    active: bool
    reason: str
    created_at: datetime
    temperature: float | None
    conformal_scores: int
    dataset: dict[str, Any]
    prior_weight: float | None
    platt: dict[str, float] | None


class Retest(BaseModel):
    task: str
    dataset: str
    workflow: str
    command: str


class ModelOverview(BaseModel):
    models: list[LockedModel]
    registry: list[RegistryEntry]
    review: dict[str, Any]
    retest: list[Retest]


class Activation(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class ActivationResult(BaseModel):
    entry: RegistryEntry
    retest: Retest | None


def retest_for(task: str) -> Retest | None:
    found = RETEST.get(task)
    if found is None:
        return None
    dataset, workflow = found
    return Retest(
        task=task,
        dataset=dataset,
        workflow=workflow,
        command=(
            f"feldblick validierung run --pruefsatz {dataset} --ablauf {workflow} "
            "--konfig config/validierung/standard.yaml --warten"
        ),
    )


def locked_models(path: Path = LOCK_FILE) -> list[LockedModel]:
    """Modelle aus `deploy/modelle.lock`, je Modell zusammengefasst."""
    if not path.exists():
        return []
    found: dict[str, LockedModel] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 9:
            continue
        name, task, source, revision, _file, _digest, size, license_, access_ = parts[:9]
        entry = found.get(name)
        if entry is None:
            found[name] = LockedModel(
                name=name,
                task=task,
                source=source,
                revision=revision,
                license=license_,
                access=access_,
                files=1,
                bytes=int(size),
                standard_use=STANDARD_USE.get(name),
            )
        else:
            entry.files += 1
            entry.bytes += int(size)
    return list(found.values())


def _entry(row: ModelRegistry) -> RegistryEntry:
    config = dict(row.config or {})
    prior = dict(config.get("prior") or {})
    platt = config.get("platt")
    return RegistryEntry(
        id=str(row.id),
        task=row.task,
        name=row.name,
        source=row.source,
        revision=row.revision,
        license=row.license,
        config_version=row.config_version,
        active=row.active,
        reason=row.reason,
        created_at=row.created_at,
        temperature=float(config["temperature"]) if "temperature" in config else None,
        conformal_scores=len(config.get("conformal_scores") or []),
        dataset=dict(config.get("dataset") or {}),
        prior_weight=float(prior["weight"]) if "weight" in prior else None,
        platt={k: float(v) for k, v in platt.items()} if isinstance(platt, dict) else None,
    )


@router.get("/models", dependencies=[access(Access.ADMIN)])
async def models(db: DbSession) -> ModelOverview:
    """Gesperrte Modelle, Fassungen der Konfiguration und Schwellen der Begutachtung."""
    rows = (
        await db.scalars(
            select(ModelRegistry).order_by(
                ModelRegistry.task, ModelRegistry.name, ModelRegistry.config_version.desc()
            )
        )
    ).all()
    current = await instance_store.current(db)
    return ModelOverview(
        models=locked_models(),
        registry=[_entry(r) for r in rows],
        review=current.review.model_dump(),
        retest=[r for task in RETEST if (r := retest_for(task)) is not None],
    )


@router.post("/models/{entry_id}/activate", dependencies=[access(Access.ADMIN)])
async def activate(
    entry_id: uuid.UUID, payload: Activation, principal: CurrentPrincipal, db: DbSession
) -> ActivationResult:
    """Schaltet eine Fassung aktiv, etwa zurück auf eine frühere Kalibrierung."""
    row = await db.get(ModelRegistry, entry_id, with_for_update=True)
    if row is None:
        raise NotFoundError()
    previous = await db.scalar(
        select(ModelRegistry).where(
            ModelRegistry.task == row.task, ModelRegistry.name == row.name, ModelRegistry.active
        )
    )
    if not row.active:
        await db.execute(
            update(ModelRegistry)
            .where(ModelRegistry.task == row.task, ModelRegistry.name == row.name)
            .values(active=False)
        )
        await db.flush()
        row.active = True
        await db.flush()
        await audit.record(
            db,
            actor=principal.account_id,
            action=audit.MODEL_SWITCH,
            object_type="model_registry",
            object_id=row.id,
            before={
                "aktiv": str(previous.id) if previous else None,
                "fassung": previous.config_version if previous else None,
            },
            after={"aktiv": str(row.id), "fassung": row.config_version, "grund": payload.reason},
        )
    await db.refresh(row)
    return ActivationResult(entry=_entry(row), retest=retest_for(row.task))
