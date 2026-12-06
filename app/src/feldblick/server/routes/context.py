"""Lebensraumkontext je Foto und Probefläche und Schutzgebiete für die Karte."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit, evidence
from feldblick.analysis import habitat, pathways
from feldblick.db.models import HabitatContext, Job, JobStatus, Photo, Plot, Queue
from feldblick.errors import NoLocationError, NotFoundError, ValidationFailedError
from feldblick.geo import protected, worldcover
from feldblick.jobs import queue
from feldblick.server.deps import Access, ApiScope, CurrentPrincipal, DbSession, access
from feldblick.server.routes.composition import load_survey
from feldblick.server.routes.photos import load_photo

router = APIRouter(prefix="/api/v1", tags=["Lebensraum"])

MAX_MAP_FEATURES = 2000
MAX_BBOX_DEGREES = 2.0
ELEVATION = {"wert_m": None, "status": "nicht_erhoben"}


class HabitatContextView(BaseModel):
    id: str
    created_at: str
    landcover: dict[str, Any]
    protected_areas: list[dict[str, Any]]
    nearest_protected_area: dict[str, Any] | None
    elevation: dict[str, Any]
    habitat_suggestion: dict[str, Any] | None
    comparison: dict[str, Any] | None
    conflict: str | None
    evidence: list[dict[str, Any]]
    sources: list[dict[str, str]]


class ContextResponse(BaseModel):
    photo_id: str | None = None
    plot_id: str | None = None
    has_location: bool
    context: HabitatContextView | None
    open_job: dict[str, Any] | None
    labels: dict[str, dict[str, str]]


class ContextRequested(BaseModel):
    job_id: str


def _sources(context: HabitatContext) -> list[dict[str, str]]:
    sources = []
    if context.landcover_composition.get("status") == "ok":
        sources.append({"source": "ESA WorldCover 10 m 2021 v200", "license": worldcover.LICENSE})
    if context.protected_areas or (context.nearest_protected_area or {}).get("kategorie"):
        sources.append({"source": "Bundesamt für Naturschutz (BfN)", "license": protected.LICENSE})
    return sources


async def _view(db: AsyncSession, context: HabitatContext | None) -> HabitatContextView | None:
    if context is None:
        return None
    suggestion = dict(context.habitat_suggestion) if context.habitat_suggestion else None
    return HabitatContextView(
        id=str(context.id),
        created_at=context.created_at.isoformat(),
        landcover=context.landcover_composition,
        protected_areas=context.protected_areas,
        nearest_protected_area=context.nearest_protected_area,
        elevation=ELEVATION,
        habitat_suggestion=suggestion,
        comparison=(suggestion or {}).get("abgleich"),
        conflict=context.conflict,
        evidence=await evidence.load(db, context.evidence_ids),
        sources=_sources(context),
    )


async def _open_job(db: AsyncSession, **where: Any) -> dict[str, Any] | None:
    query = select(Job).where(
        Job.kind == habitat.TASK, Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING))
    )
    if "photo_id" in where:
        query = query.where(Job.photo_id == where["photo_id"])
    else:
        query = query.where(Job.params["plot_id"].astext == str(where["plot_id"]))
    job = await db.scalar(query.order_by(Job.created_at.desc()).limit(1))
    return {"id": str(job.id), "status": job.status.value} if job else None


def _labels() -> dict[str, dict[str, str]]:
    return {name: habitat.habitat_label(name) for name in habitat.HABITAT_LABELS}


async def _has_location(db: AsyncSession, photo: Photo) -> bool:
    return bool(
        await db.scalar(
            select(func.count()).where(Photo.id == photo.id, Photo.location.is_not(None))
        )
    )


@router.get("/photos/{photo_id}/context", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def photo_context(
    photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> ContextResponse:
    """Landbedeckung, Schutzgebiete laut BfN und Lebensraumvorschlag mit Belegen."""
    photo = await load_photo(db, principal, photo_id)
    context = await db.scalar(
        select(HabitatContext)
        .where(HabitatContext.photo_id == photo.id, HabitatContext.current)
        .order_by(HabitatContext.created_at.desc())
        .limit(1)
    )
    return ContextResponse(
        photo_id=str(photo.id),
        has_location=await _has_location(db, photo),
        context=await _view(db, context),
        open_job=await _open_job(db, photo_id=photo.id),
        labels=_labels(),
    )


async def _enqueue(
    db: AsyncSession, principal: Any, project_id: uuid.UUID, **target: Any
) -> ContextRequested:
    analysis = pathways.active().analyses.get(habitat.TASK)
    params: dict[str, Any] = {"manuell": True}
    if "plot_id" in target:
        params["plot_id"] = str(target["plot_id"])
    job = await queue.enqueue(
        db,
        queue=Queue.APP,
        kind=habitat.TASK,
        params=params,
        priority=analysis.priority if analysis else 150,
        photo_id=target.get("photo_id"),
        project_id=project_id,
        created_by=principal.account_id,
    )
    object_type, object_id = (
        ("photo", target["photo_id"])
        if "photo_id" in target
        else (
            "plot",
            target["plot_id"],
        )
    )
    await audit.record(
        db,
        actor=principal.account_id,
        action="lebensraum.anfordern",
        object_type=object_type,
        object_id=object_id,
        after={"job_id": str(job.id)},
    )
    return ContextRequested(job_id=str(job.id))


@router.post(
    "/photos/{photo_id}/context",
    status_code=202,
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)],
)
async def request_photo_context(
    photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> ContextRequested:
    """Erhebt den Kontext neu, etwa nach dem Import der Schutzgebiete."""
    photo = await load_photo(db, principal, photo_id)
    if not await _has_location(db, photo):
        raise NoLocationError()
    return await _enqueue(db, principal, photo.project_id, photo_id=photo.id)


async def _load_plot(db: AsyncSession, principal: Any, plot_id: uuid.UUID) -> tuple[Plot, Any]:
    plot = await db.get(Plot, plot_id)
    if plot is None:
        raise NotFoundError()
    survey = await load_survey(db, principal, plot.survey_id)
    return plot, survey


@router.get("/plots/{plot_id}/context", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def plot_context(
    plot_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> ContextResponse:
    """Kontext der Probefläche. Der Lebensraumvorschlag ist das Mittel ihrer Fotos."""
    plot, _survey = await _load_plot(db, principal, plot_id)
    context = await db.scalar(
        select(HabitatContext)
        .where(
            HabitatContext.plot_id == plot.id,
            HabitatContext.photo_id.is_(None),
            HabitatContext.current,
        )
        .order_by(HabitatContext.created_at.desc())
        .limit(1)
    )
    return ContextResponse(
        plot_id=str(plot.id),
        has_location=True,
        context=await _view(db, context),
        open_job=await _open_job(db, plot_id=plot.id),
        labels=_labels(),
    )


@router.post(
    "/plots/{plot_id}/context",
    status_code=202,
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)],
)
async def request_plot_context(
    plot_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> ContextRequested:
    """Fordert den Lebensraumkontext einer Probefläche an."""
    plot, survey = await _load_plot(db, principal, plot_id)
    return await _enqueue(db, principal, survey.project_id, plot_id=plot.id)


def _bbox(value: str) -> tuple[float, float, float, float]:
    try:
        west, south, east, north = (float(v) for v in value.split(","))
    except ValueError:
        raise ValidationFailedError(fields=["bbox"]) from None
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValidationFailedError(fields=["bbox"])
    if east - west > MAX_BBOX_DEGREES or north - south > MAX_BBOX_DEGREES:
        raise ValidationFailedError(fields=["bbox"])
    return west, south, east, north


@router.get("/protected-areas", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def protected_areas(
    db: DbSession,
    bbox: Annotated[str, Query(description="west,süd,ost,nord in WGS84")],
    category: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_MAP_FEATURES)] = 500,
) -> dict[str, Any]:
    """Vereinfachte Umrisse der importierten Schutzgebiete als GeoJSON (RFC 7946)."""
    unknown = sorted(set(category or []) - set(protected.BY_CODE))
    if unknown:
        raise ValidationFailedError(fields=["category"])
    features, truncated = await protected.map_features(db, _bbox(bbox), category, limit)
    return {
        "type": "FeatureCollection",
        "features": features,
        "truncated": truncated,
        "attribution": "Schutzgebiete laut Bundesamt für Naturschutz (BfN), dl-de/by-2-0",
        "categories": {c.code: {"de": c.de, "en": c.en} for c in protected.CATEGORIES},
    }
