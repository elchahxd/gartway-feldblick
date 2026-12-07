"""Vorlagen für die Erkennung nach Beispielen.

Fachleute markieren zwei bis fünf Beispiele eines Objekts in Fotos eines Projekts und speichern
sie unter einem Namen. Eine Vorlage lässt sich auf das Foto selbst, auf einzelne Fotos oder auf
alle Fotos einer Erhebung anwenden. Jede Anwendung ist ein Erkennungsauftrag mit OWLv2, der die
Beispiele als Bildabfrage nutzt. Das Ergebnis ist eine gewöhnliche Zählung mit dem Objektsatz
`vorlage:<id>`, die Kennung ohne Bindestriche. Die Werte sind nicht kalibriert, denn die
Kalibrierung gilt für Abfragen mit Text.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.analysis import objects, pathways
from feldblick.db.models import DetectionTemplate, Photo, Queue
from feldblick.errors import NotFoundError, TemplateNameTakenError, ValidationFailedError
from feldblick.jobs import queue
from feldblick.server.deps import (
    Access,
    ApiScope,
    CurrentPrincipal,
    DbSession,
    access,
    require_project,
)
from feldblick.server.inputs import MAX_INT

router = APIRouter(prefix="/api/v1", tags=["Zählung"])

PREFIX = objects.TEMPLATE_PREFIX
MODEL = "owlv2-base-ensemble"
MIN_EXAMPLES = 2
MAX_EXAMPLES = 5
MAX_PHOTOS = 500
JOB_PARAMS = {
    "prompt_set": "beispiele",
    "tile_size": 1024,
    "tile_overlap": 0.25,
    "nms_iou": 0.5,
    "max_side": 4096,
    "model": MODEL,
}

Coordinates = Annotated[
    list[Annotated[float, Field(ge=-MAX_INT, le=MAX_INT)]], Field(min_length=4, max_length=4)
]


def object_set(template_id: uuid.UUID | str) -> str:
    """Objektsatz einer Vorlage. Die Kennung ohne Bindestriche passt in 40 Zeichen."""
    return f"{PREFIX}{uuid.UUID(str(template_id)).hex}"


def is_template_set(name: str | None) -> bool:
    return bool(name) and str(name).startswith(PREFIX)


class Example(BaseModel):
    photo_id: uuid.UUID
    box: Coordinates

    @field_validator("box")
    @classmethod
    def _ordered(cls, value: list[float]) -> list[float]:
        x0, y0, x1, y1 = value
        if not (0 <= x0 < x1 and 0 <= y0 < y1):
            raise ValueError("Rahmen ungültig")
        return value


class TemplateCreate(BaseModel):
    """Name und Beispiele sind optional, damit die Projektprüfung vor der Feldprüfung greift."""

    name: str | None = Field(default=None, max_length=80)
    examples: list[Example] | None = Field(default=None, max_length=MAX_EXAMPLES)
    min_score: float = Field(default=0.1, ge=0.01, le=0.9)
    display_threshold: float = Field(default=0.3, gt=0.0, lt=1.0)

    @field_validator("name")
    @classmethod
    def _trimmed(cls, value: str | None) -> str | None:
        return " ".join(value.split()) if value is not None else None


class TemplateInfo(BaseModel):
    id: str
    project_id: str
    name: str
    object_set: str
    examples: list[dict[str, Any]]
    min_score: float
    display_threshold: float
    created_at: datetime


class TemplateApply(BaseModel):
    """Genau eine Angabe: einzelne Fotos oder alle Fotos einer Erhebung."""

    photo_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=MAX_PHOTOS)
    survey_id: uuid.UUID | None = None


class TemplateApplied(BaseModel):
    template_id: str
    object_set: str
    job_ids: list[str]


def template_info(t: DetectionTemplate) -> TemplateInfo:
    return TemplateInfo(
        id=str(t.id),
        project_id=str(t.project_id),
        name=t.name,
        object_set=object_set(t.id),
        examples=list(t.examples),
        min_score=t.min_score,
        display_threshold=t.display_threshold,
        created_at=t.created_at,
    )


async def load_template(
    db: AsyncSession, principal: Any, template_id: uuid.UUID
) -> DetectionTemplate:
    template = await db.get(DetectionTemplate, template_id)
    if template is None:
        raise NotFoundError()
    await require_project(db, principal, template.project_id)
    return template


async def template_for_set(db: AsyncSession, name: str | None) -> DetectionTemplate | None:
    """Vorlage zu einem Objektsatz `vorlage:<id>`, sonst None."""
    if not is_template_set(name):
        return None
    try:
        template_id = uuid.UUID(str(name)[len(PREFIX) :])
    except ValueError:
        return None
    return await db.get(DetectionTemplate, template_id)


def job_params(template: DetectionTemplate) -> dict[str, Any]:
    """Parameter eines Erkennungsauftrags. Beispiele aus demselben Foto teilen eine Eingabe."""
    inputs: dict[str, str] = {}
    examples = []
    for example in template.examples:
        photo = str(example["photo_id"])
        inputs.setdefault(photo, f"beispiel-{len(inputs)}")
        examples.append({"eingabe": inputs[photo], "foto": photo, "box": list(example["box"])})
    return JOB_PARAMS | {
        "object_set": object_set(template.id),
        "label": template.name,
        "groups": {template.name: template.name},
        "beispiele": examples,
        "min_score": template.min_score,
        "display_threshold": template.display_threshold,
        "vorlage": str(template.id),
        "pathway": "flower_count",
        "manuell": True,
    }


@router.get(
    "/projects/{project_id}/templates",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
)
async def list_templates(
    project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> list[TemplateInfo]:
    """Vorlagen eines Projekts, die neueste zuerst."""
    await require_project(db, principal, project_id)
    rows = await db.scalars(
        select(DetectionTemplate)
        .where(DetectionTemplate.project_id == project_id)
        .order_by(DetectionTemplate.created_at.desc(), DetectionTemplate.name)
    )
    return [template_info(t) for t in rows]


@router.post(
    "/projects/{project_id}/templates",
    status_code=201,
    dependencies=[access(Access.REVIEWER, ApiScope.JOBS)],
)
async def create_template(
    project_id: uuid.UUID, payload: TemplateCreate, principal: CurrentPrincipal, db: DbSession
) -> TemplateInfo:
    """Speichert markierte Beispiele als Vorlage. Rahmen gelten in Pixeln des Fotos."""
    await require_project(db, principal, project_id)
    name, examples = payload.name, payload.examples or []
    missing = [
        *(["name"] if not name else []),
        *(["examples"] if len(examples) < MIN_EXAMPLES else []),
    ]
    if missing or name is None:
        raise ValidationFailedError(fields=missing or ["name"])
    photo_ids = {e.photo_id for e in examples}
    photos = {p.id: p for p in await db.scalars(select(Photo).where(Photo.id.in_(photo_ids)))}
    invalid = [
        f"examples.{i}"
        for i, e in enumerate(examples)
        if (photo := photos.get(e.photo_id)) is None
        or photo.project_id != project_id
        or e.box[2] > photo.width
        or e.box[3] > photo.height
    ]
    if invalid:
        raise ValidationFailedError(fields=invalid)
    taken = await db.scalar(
        select(DetectionTemplate.id).where(
            DetectionTemplate.project_id == project_id, DetectionTemplate.name == name
        )
    )
    if taken is not None:
        raise TemplateNameTakenError()
    template = DetectionTemplate(
        project_id=project_id,
        name=name,
        examples=[
            {"photo_id": str(e.photo_id), "box": [round(v, 1) for v in e.box]} for e in examples
        ],
        min_score=payload.min_score,
        display_threshold=payload.display_threshold,
        created_by=principal.account_id,
    )
    db.add(template)
    try:
        await db.flush()
    except IntegrityError:
        raise TemplateNameTakenError() from None
    await db.refresh(template)
    await audit.record(
        db,
        actor=principal.account_id,
        action="vorlage.anlegen",
        object_type="detection_template",
        object_id=template.id,
        after={"name": template.name, "beispiele": len(template.examples)},
    )
    return template_info(template)


@router.delete(
    "/templates/{template_id}",
    status_code=204,
    dependencies=[access(Access.REVIEWER, ApiScope.JOBS)],
)
async def delete_template(
    template_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> Response:
    """Entfernt die Vorlage. Zählungen, die mit ihr entstanden sind, bleiben erhalten."""
    template = await load_template(db, principal, template_id)
    await audit.record(
        db,
        actor=principal.account_id,
        action="vorlage.entfernen",
        object_type="detection_template",
        object_id=template.id,
        before={"name": template.name},
    )
    await db.delete(template)
    return Response(status_code=204)


@router.post(
    "/templates/{template_id}/apply",
    status_code=202,
    dependencies=[access(Access.REVIEWER, ApiScope.JOBS)],
)
async def apply_template(
    template_id: uuid.UUID, payload: TemplateApply, principal: CurrentPrincipal, db: DbSession
) -> TemplateApplied:
    """Reiht je Foto einen Erkennungsauftrag mit den Beispielen der Vorlage ein."""
    template = await load_template(db, principal, template_id)
    if (payload.photo_ids is None) == (payload.survey_id is None):
        raise ValidationFailedError(fields=["photo_ids", "survey_id"])
    query = select(Photo).where(Photo.project_id == template.project_id)
    if payload.photo_ids is not None:
        query = query.where(Photo.id.in_(payload.photo_ids))
    else:
        query = query.where(Photo.survey_id == payload.survey_id)
    photos = list(await db.scalars(query.order_by(Photo.created_at).limit(MAX_PHOTOS + 1)))
    if payload.photo_ids is not None and len(photos) != len(set(payload.photo_ids)):
        raise ValidationFailedError(fields=["photo_ids"])
    if not photos or len(photos) > MAX_PHOTOS:
        raise ValidationFailedError(fields=["survey_id" if payload.survey_id else "photo_ids"])
    analysis = pathways.active().analyses.get("flower_count")
    params = job_params(template)
    job_ids = []
    for photo in photos:
        job = await queue.enqueue(
            db,
            queue=Queue.GPU,
            kind="detection",
            params=params,
            priority=analysis.priority if analysis else 110,
            photo_id=photo.id,
            project_id=photo.project_id,
            created_by=principal.account_id,
        )
        job_ids.append(str(job.id))
    await audit.record(
        db,
        actor=principal.account_id,
        action="vorlage.anwenden",
        object_type="detection_template",
        object_id=template.id,
        after={"fotos": len(photos), "erhebung": str(payload.survey_id or "") or None},
    )
    return TemplateApplied(
        template_id=str(template.id), object_set=object_set(template.id), job_ids=job_ids
    )
