"""Artvorschläge eines Fotos lesen, die Bestimmung eines Bildausschnitts oder einer Markierung
anfordern und die Kandidatenlisten nennen."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from feldblick import audit
from feldblick.analysis import pathways, species_lists, uncertainty
from feldblick.analysis.species import set_sentence, stored_calibrated
from feldblick.db.models import CandidateList, Detection, Queue, ResultStatus, SpeciesPrediction
from feldblick.errors import NotFoundError, ValidationFailedError
from feldblick.jobs import queue
from feldblick.server.deps import Access, ApiScope, CurrentPrincipal, DbSession, access
from feldblick.server.inputs import MAX_INT
from feldblick.server.routes.photos import load_photo

router = APIRouter(prefix="/api/v1", tags=["Artbestimmung"])

MIN_REGION_PX = 32
# Rand um eine Markierung, damit der Ausschnitt etwas Umgebung zeigt, je Seite als Anteil.
DETECTION_MARGIN = 0.1
EXPLANATION_PATH = "/hilfe/unsicherheit"


class SpeciesInfo(BaseModel):
    id: str
    photo_id: str
    job_id: str | None
    region: dict[str, float] | None
    model: str
    model_revision: str
    calibrated: bool
    temperature: float
    set_level: float
    # Verfahren der kalibrierten Menge, `lac` oder bei älteren Ergebnissen `aps`.
    set_method: str | None
    set_sentence: dict[str, str]
    explanation_path: str
    candidates: list[dict[str, Any]]
    prediction_set: list[dict[str, Any]]
    top: dict[str, Any] | None
    top_probability: float | None
    higher_rank: dict[str, Any] | None
    hints: list[Any]
    prior: dict[str, Any]
    without_prior: dict[str, Any] | None
    needs_review: bool
    review_reasons: list[str]
    status: str
    automatic: bool
    candidate_list: dict[str, Any] | None
    created_at: datetime


def _set_method(params: dict[str, Any]) -> str:
    """Ergebnisse vor E-291 nennen kein Verfahren und rechneten mit APS."""
    return str((params.get("kalibrierung") or {}).get("verfahren") or uncertainty.LEGACY_METHOD)


def _without_prior(row: SpeciesPrediction) -> dict[str, Any] | None:
    """Ergebnis allein aus dem Bild, wenn das Vorwissen angewandt wurde."""
    if not row.prior_used:
        return None
    stored = dict(row.params.get("vorwissen", {}).get("ohne_vorwissen") or {})
    members = set(stored.get("prediction_set", []))
    candidates = list(row.candidates_without_prior)
    calibrated = bool(stored.get("kalibriert"))
    return {
        "candidates": candidates,
        "prediction_set": [c for c in candidates if c["taxon_key"] in members],
        "top": candidates[0] if candidates else None,
        "top_probability": stored.get("top_probability"),
        "higher_rank": stored.get("higher_rank"),
        "review_reasons": stored.get("review_reasons", []),
        "calibrated": calibrated,
        "set_sentence": set_sentence(row.set_level, calibrated),
    }


def _prior(row: SpeciesPrediction) -> dict[str, Any]:
    state = dict(row.params.get("vorwissen") or {"status": "aus"})
    return {
        "status": state.get("status", "aus"),
        "reason": state.get("grund"),
        "used": row.prior_used,
        "level": state.get("stufe"),
        "weight": state.get("gewicht"),
        "weight_source": state.get("gewicht_quelle"),
        "calibrated": state.get("kalibriert"),
        "cell": state.get("zelle"),
        "radius_km": state.get("radius_km"),
        "years": state.get("jahre"),
        "month": state.get("monat"),
        "state": state.get("bundesland"),
        "limitations": state.get("einschraenkungen", []),
        "evidence": state.get("belege", []),
        "occurrences": state.get("fundpunkte"),
    }


def _candidate_list(row: SpeciesPrediction) -> dict[str, Any] | None:
    """Liste der Bestimmung mit dem Grund ihrer Wahl und der Markierung, falls vorhanden."""
    stored = row.params.get("kandidatenliste")
    if not isinstance(stored, dict):
        return None
    return {
        "slug": stored.get("slug"),
        "name": stored.get("name"),
        "group": stored.get("artengruppe"),
        "reason": stored.get("grund"),
        "subject": stored.get("motiv"),
        "not_loaded": stored.get("nicht_geladen"),
        "detection": row.params.get("markierung"),
    }


def species_info(row: SpeciesPrediction) -> SpeciesInfo:
    calibrated = stored_calibrated(row.params, row.prior_used)
    members = set(row.prediction_set)
    return SpeciesInfo(
        id=str(row.id),
        photo_id=str(row.photo_id),
        job_id=str(row.job_id) if row.job_id else None,
        region=row.region,
        model=row.model,
        model_revision=row.model_revision,
        calibrated=calibrated,
        temperature=row.temperature,
        set_level=row.set_level,
        set_method=_set_method(row.params) if calibrated else None,
        set_sentence=set_sentence(row.set_level, calibrated),
        explanation_path=EXPLANATION_PATH,
        candidates=list(row.candidates),
        prediction_set=[c for c in row.candidates if c["taxon_key"] in members],
        top=row.candidates[0] if row.candidates else None,
        top_probability=row.top_probability,
        higher_rank=row.higher_rank,
        hints=list(row.hints),
        prior=_prior(row),
        without_prior=_without_prior(row),
        needs_review=row.needs_review,
        review_reasons=list(row.review_reasons),
        status=row.status.value,
        automatic=True,
        candidate_list=_candidate_list(row),
        created_at=row.created_at,
    )


@router.get("/photos/{photo_id}/species", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def list_species(
    photo_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    all: bool = False,
    clusters: bool = False,
) -> list[SpeciesInfo]:
    """Aktuelle Artvorschläge je Bild und Ausschnitt, mit `all` auch frühere.

    Ausschnitte für Clustervorschläge erscheinen nur mit `clusters`."""
    await load_photo(db, principal, photo_id)
    query = select(SpeciesPrediction).where(SpeciesPrediction.photo_id == photo_id)
    if not clusters:
        query = query.where(~SpeciesPrediction.params.has_key("cluster"))
    if not all:
        query = query.where(SpeciesPrediction.current)
    rows = await db.scalars(query.order_by(SpeciesPrediction.created_at.desc()))
    return [species_info(r) for r in rows]


class Region(BaseModel):
    x0: float = Field(ge=0, le=MAX_INT)
    y0: float = Field(ge=0, le=MAX_INT)
    x1: float = Field(ge=0, le=MAX_INT)
    y1: float = Field(ge=0, le=MAX_INT)


class SpeciesRequest(BaseModel):
    region: Region | None = None
    detection_id: uuid.UUID | None = None


class SpeciesRequested(BaseModel):
    job_id: str
    region: dict[str, float] | None
    candidate_list: str


@router.post(
    "/photos/{photo_id}/species",
    status_code=202,
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)],
)
async def request_species(
    photo_id: uuid.UUID, payload: SpeciesRequest, principal: CurrentPrincipal, db: DbSession
) -> SpeciesRequested:
    """Legt eine Artbestimmung für das ganze Bild, einen Ausschnitt in Pixeln oder den Rahmen
    einer Markierung an.

    Die Kandidatenliste folgt den Regeln in `species_lists`. Eine Markierung wählt die Liste
    ihrer Gruppe, etwa Bestäuber für Insekten auf Blüten."""
    photo = await load_photo(db, principal, photo_id)
    if payload.region is not None and payload.detection_id is not None:
        raise ValidationFailedError(fields=["region", "detection_id"])
    detection = None
    region = payload.region
    if payload.detection_id is not None:
        detection = await db.get(Detection, payload.detection_id)
        if detection is None or detection.photo_id != photo.id:
            raise NotFoundError()
        if detection.status is ResultStatus.REJECTED:
            raise ValidationFailedError(fields=["detection_id"])
        region = detection_region(detection.bbox, photo.width, photo.height)
    if region is not None:
        width, height = region.x1 - region.x0, region.y1 - region.y0
        inside = region.x1 <= photo.width and region.y1 <= photo.height
        if width < MIN_REGION_PX or height < MIN_REGION_PX or not inside:
            raise ValidationFailedError(fields=["detection_id" if detection else "region"])
    rules = pathways.active()
    analysis = rules.analyses.get("species")
    params: dict[str, Any] = dict(analysis.params) if analysis else {}
    params["pathway"] = "species"
    params["manuell"] = True
    choice = await species_lists.choose(
        db, rules.species_lists, photo, detection=detection, whole_photo=region is None
    )
    params |= choice.params()
    if region is not None:
        params["region"] = region.model_dump()
    if detection is not None:
        params["markierung"] = {
            "id": str(detection.id),
            "gruppe": detection.group_name,
            "klasse": detection.label,
            "objektsatz": detection.object_set,
        }
    job = await queue.enqueue(
        db,
        queue=Queue(analysis.queue) if analysis else Queue.GPU,
        kind="species",
        params=params,
        priority=analysis.priority if analysis else 100,
        photo_id=photo.id,
        project_id=photo.project_id,
        created_by=principal.account_id,
    )
    await audit.record(
        db,
        actor=principal.account_id,
        action="art.bestimmung_anfordern",
        object_type="photo",
        object_id=photo.id,
        after={
            "job_id": str(job.id),
            "ausschnitt": params.get("region"),
            "markierung": str(detection.id) if detection else None,
            "kandidatenliste": choice.slug,
        },
    )
    return SpeciesRequested(
        job_id=str(job.id), region=params.get("region"), candidate_list=choice.slug
    )


def detection_region(bbox: list[Any], width: int, height: int) -> Region:
    """Rahmen einer Markierung mit Rand, mindestens MIN_REGION_PX groß und im Bild."""
    x0, y0, x1, y1 = (float(v) for v in bbox)
    pad_x = max((x1 - x0) * DETECTION_MARGIN, (MIN_REGION_PX - (x1 - x0)) / 2, 0.0)
    pad_y = max((y1 - y0) * DETECTION_MARGIN, (MIN_REGION_PX - (y1 - y0)) / 2, 0.0)
    left, top = max(x0 - pad_x, 0.0), max(y0 - pad_y, 0.0)
    right, bottom = min(x1 + pad_x, float(width)), min(y1 + pad_y, float(height))
    # Am Bildrand fehlt der Rand auf einer Seite. Die andere Seite gleicht ihn aus.
    if right - left < MIN_REGION_PX:
        left, right = max(right - MIN_REGION_PX, 0.0), min(left + MIN_REGION_PX, float(width))
    if bottom - top < MIN_REGION_PX:
        top, bottom = max(bottom - MIN_REGION_PX, 0.0), min(top + MIN_REGION_PX, float(height))
    return Region(x0=round(left, 1), y0=round(top, 1), x1=round(right, 1), y1=round(bottom, 1))


class CandidateListInfo(BaseModel):
    slug: str
    name: str
    group: str
    size: int
    retrieved_at: datetime | None
    default: bool
    detection_groups: list[str]
    subjects: list[str]


@router.get("/candidate-lists", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def list_candidate_lists(db: DbSession) -> list[CandidateListInfo]:
    """Geladene Kandidatenlisten mit Artengruppe und den Regeln, die sie wählen."""
    rules = pathways.active().species_lists
    rows = await db.scalars(select(CandidateList).order_by(CandidateList.name))
    return [
        CandidateListInfo(
            slug=row.slug,
            name=row.name,
            group=row.group,
            size=row.size,
            retrieved_at=row.retrieved_at,
            default=row.slug == rules.default,
            detection_groups=sorted(g for g, s in rules.detection_groups.items() if s == row.slug),
            subjects=sorted(n for n, s in rules.subjects.items() if s.candidate_list == row.slug),
        )
        for row in rows
    ]
