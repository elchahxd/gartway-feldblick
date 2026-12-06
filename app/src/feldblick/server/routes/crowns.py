"""Baumkronen: Zusammenfassung, Export als GeoJSON, Anforderung und Bodenauflösung."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from feldblick import audit
from feldblick.analysis import crowns, pathways
from feldblick.db.models import Detection, Queue
from feldblick.errors import NoGeoreferenceError, ValidationFailedError
from feldblick.jobs import queue
from feldblick.server.deps import Access, ApiScope, CurrentPrincipal, DbSession, access
from feldblick.server.routes.counts import CALIBRATION_NOTE
from feldblick.server.routes.photos import load_photo

router = APIRouter(prefix="/api/v1", tags=["Baumkronen"])


class CrownSummary(BaseModel):
    photo_id: str
    label: dict[str, str]
    count_id: str | None
    job_id: str | None
    model: str | None
    model_revision: str | None
    georeferenced: bool
    crs: str | None
    ground_resolution_m: float | None
    resolution_source: str | None
    area_ha: float | None
    automatic: dict[str, Any] | None
    corrected: dict[str, Any] | None
    per_hectare: dict[str, Any] | None
    histogram: list[dict[str, Any]] | None
    assumptions: list[dict[str, str]]
    calibrated: bool | None
    calibration_note: dict[str, str] | None
    params: dict[str, Any] | None


@router.get("/photos/{photo_id}/crowns", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def crown_summary(
    photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> CrownSummary:
    """Zahl der Kronen mit Intervall, Kronen je Hektar und Verteilung der Kronenflächen."""
    photo = await load_photo(db, principal, photo_id)
    row = await crowns.current_count(db, photo.id)
    geo = crowns.georeference(photo)
    resolution = crowns.resolution_of(photo)
    base: dict[str, Any] = {
        "photo_id": str(photo.id),
        "label": crowns.GROUP_LABEL,
        "count_id": None,
        "job_id": None,
        "model": None,
        "model_revision": None,
        "georeferenced": geo is not None,
        "crs": f"EPSG:{geo.epsg}" if geo else None,
        "ground_resolution_m": round(resolution.metres, 6) if resolution else None,
        "resolution_source": resolution.source if resolution else None,
        "area_ha": None,
        "automatic": None,
        "corrected": None,
        "per_hectare": None,
        "histogram": None,
        "assumptions": crowns.ASSUMPTIONS,
        "calibrated": None,
        "calibration_note": None,
        "params": None,
    }
    if row is None:
        return CrownSummary(**base)
    rows = await crowns.markings(db, photo.id, row.job_id)
    return CrownSummary(
        **base
        | crowns.summarize(photo, row, rows)
        | {
            "count_id": str(row.id),
            "job_id": str(row.job_id) if row.job_id else None,
            "model": row.model,
            "model_revision": row.model_revision,
            "calibrated": row.calibrated,
            "calibration_note": None if row.calibrated else CALIBRATION_NOTE,
            "params": dict(row.params),
        }
    )


@router.get(
    "/photos/{photo_id}/crowns.geojson",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
    response_class=JSONResponse,
)
async def crown_geojson(photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> Any:
    """Kronen als GeoJSON in WGS84, nur für georeferenzierte Bilder."""
    photo = await load_photo(db, principal, photo_id)
    if crowns.georeference(photo) is None:
        raise NoGeoreferenceError()
    row = await crowns.current_count(db, photo.id)
    rows = await crowns.markings(db, photo.id, row.job_id) if row else []
    data = crowns.feature_collection(photo, rows, bool(row and row.calibrated))
    return JSONResponse(
        data,
        media_type="application/geo+json",
        headers={"Content-Disposition": f'attachment; filename="kronen-{photo.id}.geojson"'},
    )


class CrownRequested(BaseModel):
    job_id: str


@router.post(
    "/photos/{photo_id}/crowns",
    status_code=202,
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)],
)
async def request_crowns(
    photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> CrownRequested:
    """Fordert eine Kronenerkennung an, etwa nach Angabe der Bodenauflösung."""
    photo = await load_photo(db, principal, photo_id)
    analysis = pathways.active().analyses.get("crowns")
    job = await queue.enqueue(
        db,
        queue=Queue.GPU,
        kind="crowns",
        params={"pathway": "crowns", "manuell": True},
        priority=analysis.priority if analysis else 120,
        photo_id=photo.id,
        project_id=photo.project_id,
        created_by=principal.account_id,
    )
    await audit.record(
        db,
        actor=principal.account_id,
        action="kronen.anfordern",
        object_type="photo",
        object_id=photo.id,
        after={"job_id": str(job.id)},
    )
    return CrownRequested(job_id=str(job.id))


class ResolutionUpdate(BaseModel):
    ground_resolution_m: float | None = Field(
        default=None, ge=crowns.MIN_RESOLUTION_M, le=crowns.MAX_RESOLUTION_M
    )


class ResolutionInfo(BaseModel):
    photo_id: str
    ground_resolution_m: float | None
    source: str | None


@router.put(
    "/photos/{photo_id}/ground-resolution",
    dependencies=[access(Access.REVIEWER, ApiScope.JOBS)],
)
async def set_ground_resolution(
    photo_id: uuid.UUID, payload: ResolutionUpdate, principal: CurrentPrincipal, db: DbSession
) -> ResolutionInfo:
    """Bodenauflösung in Metern je Pixel für Bilder ohne Georeferenz setzen oder entfernen.

    Kronenflächen und Kronen je Hektar folgen sofort. Die Erkennung selbst rechnet erst
    nach einer neuen Anforderung mit der Auflösung."""
    photo = await load_photo(db, principal, photo_id)
    if crowns.georeference(photo) is not None:
        raise ValidationFailedError(fields=["ground_resolution_m"])
    geo = dict(photo.geo or {})
    before = geo.get("bodenaufloesung_m")
    if payload.ground_resolution_m is None:
        geo.pop("bodenaufloesung_m", None)
    else:
        geo["bodenaufloesung_m"] = payload.ground_resolution_m
    photo.geo = geo
    resolution = crowns.resolution_of(photo)
    rows = await db.scalars(
        select(Detection).where(
            Detection.photo_id == photo.id, Detection.object_set == crowns.CROWN_SET
        )
    )
    for row in rows:
        crowns.apply_shape(row, None, resolution)
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="foto.bodenaufloesung_setzen",
        object_type="photo",
        object_id=photo.id,
        before={"bodenaufloesung_m": before},
        after={"bodenaufloesung_m": payload.ground_resolution_m},
    )
    return ResolutionInfo(
        photo_id=str(photo.id),
        ground_resolution_m=payload.ground_resolution_m,
        source="angabe" if payload.ground_resolution_m is not None else None,
    )
