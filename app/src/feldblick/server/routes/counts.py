"""Zählungen, Markierungen, Korrekturen durch Fachleute und Maßstab im Bild."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.analysis import counting, crowns, objects, pathways
from feldblick.analysis.detections import corrected
from feldblick.db.models import (
    CaptureKind,
    CountResult,
    Detection,
    DetectionKind,
    Photo,
    Plot,
    Provenance,
    Queue,
    ResultStatus,
    ReviewTarget,
)
from feldblick.errors import NotFoundError, ValidationFailedError
from feldblick.jobs import queue
from feldblick.review import service as review_service
from feldblick.server.deps import Access, ApiScope, CurrentPrincipal, DbSession, access
from feldblick.server.inputs import MAX_INT
from feldblick.server.routes.photos import load_photo

router = APIRouter(prefix="/api/v1", tags=["Zählung"])

CALIBRATION_NOTE = {
    "de": "Die Wahrscheinlichkeiten der Markierungen sind Modellwerte und noch nicht kalibriert.",
    "en": "The probabilities of the markings are model scores and not calibrated yet.",
}
TEMPLATE_NOTE = {
    "de": (
        "Die Werte stammen aus einer Suche nach den Beispielen der Vorlage. Sie sind Modellwerte "
        "und nicht kalibriert, die Zählung ist deshalb nur ein Anhalt."
    ),
    "en": (
        "The scores come from a search for the examples of the template. They are model scores "
        "and not calibrated, so the count is only a rough guide."
    ),
}


def _texts(de: str, en: str) -> dict[str, str]:
    return {"de": de, "en": en}


ASSUMPTION_PROBABILITY = _texts(
    "Die Wahrscheinlichkeit einer Markierung gilt als Wahrscheinlichkeit, dass sie ein "
    "echtes Objekt zeigt.",
    "The probability of a marking is taken as the probability that it shows a real object.",
)
ASSUMPTION_HIDDEN = _texts(
    "Verdeckte und nicht erkannte Objekte fehlen in der Zählung.",
    "Hidden and undetected objects are missing from the count.",
)
ASSUMPTION_FRAME = [
    _texts(
        "Der Rahmen ist quadratisch mit der angegebenen Kantenlänge und liegt flach.",
        "The frame is square with the given edge length and lies flat.",
    ),
    _texts(
        "Gezählt werden Markierungen, deren Mitte im Rahmen liegt.",
        "Markings whose centre lies inside the frame are counted.",
    ),
]
ASSUMPTION_PLOT = [
    _texts(
        "Das Foto zeigt genau die Probefläche in der Draufsicht.",
        "The photo shows exactly the plot from above.",
    ),
]


class CountInfo(BaseModel):
    id: str
    photo_id: str
    job_id: str | None
    object_set: str
    group: str
    label: dict[str, str]
    kind: str
    model: str
    model_revision: str
    automatic: dict[str, Any]
    corrected: dict[str, Any] | None
    density: dict[str, Any] | None
    calibrated: bool
    calibration_note: dict[str, str] | None
    params: dict[str, Any]
    seed: int
    code_version: str
    created_at: datetime


class MarkingInfo(BaseModel):
    id: str
    label: str
    label_text: dict[str, str]
    group: str | None
    object_set: str | None
    score: float | None
    probability: float | None
    bbox: list[float]
    origin: str
    status: str
    above_threshold: bool
    job_id: str | None


def _class_texts(object_set: str | None, label: str) -> dict[str, str]:
    if object_set == crowns.CROWN_SET:
        return dict(crowns.CLASS_LABEL)
    known = objects.active().sets.get(object_set or "")
    if known and label in known.classes:
        item = known.classes[label]
        return _texts(item.label_de, item.label_en)
    return _texts(label, label)


def group_texts(object_set: str, group: str) -> dict[str, str]:
    if object_set == crowns.CROWN_SET:
        return dict(crowns.GROUP_LABEL)
    known = objects.active().sets.get(object_set)
    if known and group in known.groups:
        item = known.groups[group]
        return _texts(item.label_de, item.label_en)
    return _texts(group, group)


def _probability(d: Detection) -> float:
    return float(d.probability if d.probability is not None else d.score or 0.0)


def _center(d: Detection) -> tuple[float, float]:
    x0, y0, x1, y1 = (float(v) for v in d.bbox)
    return (x0 + x1) / 2, (y0 + y1) / 2


async def markings_of(db: AsyncSession, row: CountResult) -> list[Detection]:
    """Markierungen einer Zählung: aus ihrem Auftrag und von Fachleuten ergänzt."""
    query = select(Detection).where(
        Detection.photo_id == row.photo_id,
        Detection.group_name == row.group_name,
        Detection.object_set == row.object_set,
        or_(Detection.job_id == row.job_id, Detection.origin == Provenance.REVIEW),
    )
    return list(await db.scalars(query))


def _per_area(estimate: counting.CountEstimate, area: float) -> dict[str, float]:
    return {
        "expected": round(estimate.expected / area, 4),
        "lower": round(estimate.lower / area, 4),
        "upper": round(estimate.upper / area, 4),
    }


async def density_of(
    db: AsyncSession, photo: Photo, row: CountResult, rows: list[Detection]
) -> dict[str, Any] | None:
    scale = (photo.geo or {}).get("massstab")
    assumptions = [ASSUMPTION_PROBABILITY, ASSUMPTION_HIDDEN]
    model_rows = [d for d in rows if d.origin is Provenance.MODEL]
    if scale:
        frame = scale["rahmen"]
        area = float(scale["kante_m"]) ** 2
        chosen = [d for d in model_rows if counting.inside(_center(d), frame)]
        reviewed = [d for d in rows if counting.inside(_center(d), frame)]
        source, assumptions = "rahmen", [*ASSUMPTION_FRAME, *assumptions]
    else:
        plot = await db.get(Plot, photo.plot_id) if photo.plot_id else None
        if plot is None or photo.capture_kind is not CaptureKind.TOPDOWN:
            return None
        area = float(plot.area_m2)
        chosen, reviewed = model_rows, rows
        source, assumptions = "probeflaeche", [*ASSUMPTION_PLOT, *assumptions]
    if area <= 0:
        return None
    automatic = counting.estimate([_probability(d) for d in chosen])
    result: dict[str, Any] = {
        "area_m2": round(area, 4),
        "source": source,
        "counted": len(chosen),
        "automatic": _per_area(automatic, area),
        "level": automatic.level,
        "assumptions": assumptions,
    }
    fixed = corrected(reviewed)
    if fixed is not None:
        result["corrected"] = {
            "expected": round(float(fixed["expected"]) / area, 4),
            "lower": round(int(fixed["lower"]) / area, 4),
            "upper": round(int(fixed["upper"]) / area, 4),
        }
    return result


async def count_info(db: AsyncSession, photo: Photo, row: CountResult) -> CountInfo:
    rows = await markings_of(db, row)
    return CountInfo(
        id=str(row.id),
        photo_id=str(row.photo_id),
        job_id=str(row.job_id) if row.job_id else None,
        object_set=row.object_set,
        group=row.group_name,
        label=group_texts(row.object_set, row.group_name),
        kind=row.kind.value,
        model=row.model,
        model_revision=row.model_revision,
        automatic={
            "expected": row.expected,
            "lower": row.lower,
            "upper": row.upper,
            "level": row.level,
            "method": row.method,
            "detections": row.detections,
            "display_threshold": row.display_threshold,
            "above_threshold": row.above_threshold,
        },
        corrected=corrected(rows),
        density=await density_of(db, photo, row, rows),
        calibrated=row.calibrated,
        calibration_note=None
        if row.calibrated
        else TEMPLATE_NOTE
        if row.object_set.startswith(objects.TEMPLATE_PREFIX)
        else CALIBRATION_NOTE,
        params=dict(row.params),
        seed=row.seed,
        code_version=row.code_version,
        created_at=row.created_at,
    )


class MarkingClass(BaseModel):
    object_set: str
    label: str
    group: str
    label_text: dict[str, str]
    group_text: dict[str, str]


@router.get("/marking-classes", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def marking_classes() -> list[MarkingClass]:
    """Klassen, mit denen Fachleute Markierungen ergänzen können, je Objektsatz."""
    found = [
        MarkingClass(
            object_set=name,
            label=label,
            group=entry.group,
            label_text={"de": entry.label_de, "en": entry.label_en},
            group_text=group_texts(name, entry.group),
        )
        for name, known in objects.active().sets.items()
        if name != objects.PRIVACY_SET
        for label, entry in known.classes.items()
    ]
    found.append(
        MarkingClass(
            object_set=crowns.CROWN_SET,
            label=crowns.CROWN_CLASS,
            group=crowns.CROWN_GROUP,
            label_text=dict(crowns.CLASS_LABEL),
            group_text=dict(crowns.GROUP_LABEL),
        )
    )
    return found


@router.get("/photos/{photo_id}/counts", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def list_counts(
    photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> list[CountInfo]:
    """Aktuelle Zählungen je Gruppe mit automatischer und korrigierter Zahl und Dichte."""
    photo = await load_photo(db, principal, photo_id)
    rows = await db.scalars(
        select(CountResult)
        .where(CountResult.photo_id == photo_id, CountResult.current)
        .order_by(CountResult.object_set, CountResult.group_name)
    )
    return [await count_info(db, photo, r) for r in rows]


class CountRequest(BaseModel):
    object_set: str = "blueten"
    model: Literal["owlv2-base-ensemble", "grounding-dino-tiny"] | None = None


class CountRequested(BaseModel):
    job_id: str
    object_set: str
    model: str | None


@router.post(
    "/photos/{photo_id}/counts",
    status_code=202,
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)],
)
async def request_count(
    photo_id: uuid.UUID, payload: CountRequest, principal: CurrentPrincipal, db: DbSession
) -> CountRequested:
    """Fordert eine Erkennung und Zählung mit einem Objektsatz an, wahlweise mit einem
    bestimmten Modell für den Vergleich."""
    photo = await load_photo(db, principal, photo_id)
    known = objects.active().sets.get(payload.object_set)
    if known is None or payload.object_set == objects.PRIVACY_SET:
        raise ValidationFailedError(fields=["object_set"])
    analysis = pathways.active().analyses.get("flower_count")
    params = known.job_params(payload.object_set) | {"pathway": "flower_count", "manuell": True}
    if payload.model:
        params["model"] = payload.model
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
    await audit.record(
        db,
        actor=principal.account_id,
        action="zaehlung.anfordern",
        object_type="photo",
        object_id=photo.id,
        after={"job_id": str(job.id), "object_set": payload.object_set, "model": payload.model},
    )
    return CountRequested(job_id=str(job.id), object_set=payload.object_set, model=payload.model)


def marking_info(d: Detection, threshold: float) -> MarkingInfo:
    return MarkingInfo(
        id=str(d.id),
        label=d.label,
        label_text=_class_texts(d.object_set, d.label),
        group=d.group_name,
        object_set=d.object_set,
        score=d.score,
        probability=d.probability,
        bbox=[float(v) for v in d.bbox],
        origin=d.origin.value,
        status=d.status.value,
        above_threshold=d.origin is Provenance.REVIEW or _probability(d) >= threshold,
        job_id=str(d.job_id) if d.job_id else None,
    )


@router.get(
    "/photos/{photo_id}/detections", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def list_detections(
    photo_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    object_set: str = "blueten",
) -> list[MarkingInfo]:
    """Markierungen der aktuellen Zählung und von Fachleuten ergänzte Markierungen."""
    await load_photo(db, principal, photo_id)
    counts = list(
        await db.scalars(
            select(CountResult).where(
                CountResult.photo_id == photo_id,
                CountResult.object_set == object_set,
                CountResult.current,
            )
        )
    )
    threshold = counts[0].display_threshold if counts else 0.3
    job_ids = {c.job_id for c in counts if c.job_id}
    rows = await db.scalars(
        select(Detection)
        .where(
            Detection.photo_id == photo_id,
            Detection.object_set == object_set,
            or_(Detection.job_id.in_(job_ids), Detection.origin == Provenance.REVIEW),
        )
        .order_by(Detection.created_at)
    )
    return [marking_info(d, threshold) for d in rows]


# Pixel des ausgerichteten Bildes. Die Grenzen halten Zahlen endlich, das Bild prüft genauer.
Pixel = Annotated[float, Field(ge=-MAX_INT, le=MAX_INT)]
Coordinates = Annotated[list[Pixel], Field(min_length=4, max_length=4)]


def _check_box(box: list[float], photo: Photo) -> list[float]:
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= photo.width and 0 <= y0 < y1 <= photo.height):
        raise ValidationFailedError(fields=["bbox"])
    return [round(v, 1) for v in box]


class MarkingCreate(BaseModel):
    """Felder sind optional, damit die Projektprüfung vor der Feldprüfung greift."""

    object_set: str = "blueten"
    label: str | None = Field(default=None, min_length=1, max_length=40)
    bbox: Coordinates | None = None
    comment: str = Field(default="", max_length=2000)


@router.post(
    "/photos/{photo_id}/detections",
    status_code=201,
    dependencies=[access(Access.REVIEWER, ApiScope.JOBS)],
)
async def add_detection(
    photo_id: uuid.UUID, payload: MarkingCreate, principal: CurrentPrincipal, db: DbSession
) -> MarkingInfo:
    """Fachleute ergänzen eine Markierung, die das Modell übersehen hat."""
    photo = await load_photo(db, principal, photo_id)
    kind, group, threshold = _marking_class(payload.object_set, payload.label)
    if payload.bbox is None:
        raise ValidationFailedError(fields=["bbox"])
    row = Detection(
        photo_id=photo.id,
        kind=kind,
        label=str(payload.label),
        object_set=payload.object_set,
        group_name=group,
        bbox=_check_box(payload.bbox, photo),
        origin=Provenance.REVIEW,
        status=ResultStatus.CONFIRMED,
        created_by=principal.account_id,
    )
    _reshape(row, photo)
    db.add(row)
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="markierung.ergaenzen",
        object_type="detection",
        object_id=row.id,
        after={"label": row.label, "bbox": row.bbox, "photo_id": str(photo.id)},
    )
    await review_service.record(
        db,
        actor=principal.account_id,
        photo=photo,
        target=ReviewTarget.DETECTION,
        target_id=row.id,
        action="ergaenzen",
        before={},
        after={"label": row.label, "bbox": list(row.bbox), "object_set": row.object_set},
        comment=payload.comment,
    )
    return marking_info(row, threshold)


def _marking_class(object_set: str, label: str | None) -> tuple[DetectionKind, str, float]:
    """Art, Gruppe und Anzeigeschwelle einer Klasse oder ein Eingabefehler."""
    if object_set == crowns.CROWN_SET and label == crowns.CROWN_CLASS:
        return DetectionKind.CROWN, crowns.CROWN_GROUP, crowns.DISPLAY_THRESHOLD
    known = objects.active().sets.get(object_set)
    if known is None or label is None or label not in known.classes:
        raise ValidationFailedError(fields=["label"])
    return DetectionKind(known.kind), known.classes[label].group, known.display_threshold


def _reshape(row: Detection, photo: Photo) -> None:
    """Hält Polygon, Geometrie und Fläche einer Kronenmarkierung zum Rahmen passend."""
    if row.object_set == crowns.CROWN_SET:
        geo = crowns.georeference(photo)
        shapes = crowns.Shapes(geo) if geo else None
        crowns.apply_shape(row, shapes, crowns.resolution_of(photo))


MARKING_ACTIONS = {"CONFIRMED": "bestaetigen", "REJECTED": "verwerfen", "PROPOSED": "zuruecksetzen"}


class MarkingUpdate(BaseModel):
    status: Literal["CONFIRMED", "REJECTED", "PROPOSED"] | None = None
    bbox: Coordinates | None = None
    comment: str = Field(default="", max_length=2000)

    @field_validator("bbox")
    @classmethod
    def _finite(cls, value: list[float] | None) -> list[float] | None:
        if value is not None and any(v != v for v in value):
            raise ValueError("ungültige Koordinate")
        return value


@router.patch("/detections/{detection_id}", dependencies=[access(Access.REVIEWER, ApiScope.JOBS)])
async def update_detection(
    detection_id: uuid.UUID, payload: MarkingUpdate, principal: CurrentPrincipal, db: DbSession
) -> MarkingInfo:
    """Bestätigen, verwerfen, zurücksetzen oder verschieben einer Markierung."""
    row = await db.get(Detection, detection_id)
    if row is None:
        raise NotFoundError()
    photo = await load_photo(db, principal, row.photo_id)
    if payload.status is None and payload.bbox is None:
        raise ValidationFailedError(fields=["status", "bbox"])
    before = {"status": row.status.value, "bbox": list(row.bbox)}
    if payload.bbox is not None:
        row.bbox = _check_box(payload.bbox, photo)
        _reshape(row, photo)
        if row.origin is Provenance.MODEL:
            row.status = ResultStatus.CORRECTED
    if payload.status is not None:
        row.status = ResultStatus(payload.status)
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="markierung.aendern",
        object_type="detection",
        object_id=row.id,
        before=before,
        after={"status": row.status.value, "bbox": list(row.bbox)},
    )
    action = (
        "verschieben"
        if payload.bbox is not None
        else MARKING_ACTIONS.get(row.status.value, "aendern")
    )
    await review_service.record(
        db,
        actor=principal.account_id,
        photo=photo,
        target=ReviewTarget.DETECTION,
        target_id=row.id,
        action=action,
        before=before,
        after={"status": row.status.value, "bbox": list(row.bbox)},
        comment=payload.comment,
        model_snapshot={
            "modell": row.model,
            "revision": row.model_revision,
            "wahrscheinlichkeit": row.probability,
            "herkunft": row.origin.value,
        },
    )
    known = objects.active().sets.get(row.object_set or "")
    return marking_info(row, known.display_threshold if known else 0.3)


class ScaleUpdate(BaseModel):
    frame: list[Annotated[list[Pixel], Field(min_length=2, max_length=2)]] | None = Field(
        default=None, min_length=4, max_length=4
    )
    edge_m: float | None = Field(default=None, gt=0, le=100)


class ScaleInfo(BaseModel):
    photo_id: str
    frame: list[list[float]] | None
    edge_m: float | None
    area_m2: float | None


@router.put("/photos/{photo_id}/scale", dependencies=[access(Access.REVIEWER, ApiScope.JOBS)])
async def set_scale(
    photo_id: uuid.UUID, payload: ScaleUpdate, principal: CurrentPrincipal, db: DbSession
) -> ScaleInfo:
    """Legt einen quadratischen Rahmen mit bekannter Kantenlänge im Bild fest oder entfernt ihn.

    Ecken in Pixeln des ausgerichteten Bildes, im oder gegen den Uhrzeigersinn."""
    photo = await load_photo(db, principal, photo_id)
    geo = dict(photo.geo or {})
    before = geo.get("massstab")
    if payload.frame is None:
        geo.pop("massstab", None)
    else:
        if payload.edge_m is None:
            raise ValidationFailedError(fields=["edge_m"])
        for x, y in payload.frame:
            if not (0 <= x <= photo.width and 0 <= y <= photo.height):
                raise ValidationFailedError(fields=["frame"])
        geo["massstab"] = {
            "rahmen": [[round(x, 1), round(y, 1)] for x, y in payload.frame],
            "kante_m": payload.edge_m,
        }
    photo.geo = geo
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="foto.massstab_setzen",
        object_type="photo",
        object_id=photo.id,
        before={"massstab": before},
        after={"massstab": geo.get("massstab")},
    )
    scale = geo.get("massstab")
    return ScaleInfo(
        photo_id=str(photo.id),
        frame=scale["rahmen"] if scale else None,
        edge_m=scale["kante_m"] if scale else None,
        area_m2=round(float(scale["kante_m"]) ** 2, 4) if scale else None,
    )
