"""Strukturanalyse lesen, anfordern und ihre Projektion für eine Erhebung teilen."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.analysis import pathways
from feldblick.analysis.structure import (
    COLOR_NOTE,
    DIVERSITY_LABEL,
    PREVIEW_NOTE,
    latest_projection,
    share_projection,
)
from feldblick.db.models import (
    Photo,
    Queue,
    StructureCluster,
    StructureProjection,
    StructureResult,
)
from feldblick.errors import ConflictError, NotFoundError
from feldblick.jobs import queue
from feldblick.jobs.results import result_dir
from feldblick.server.deps import (
    Access,
    ApiScope,
    AppSettings,
    CurrentPrincipal,
    DbSession,
    access,
)
from feldblick.server.routes.photos import load_photo

router = APIRouter(prefix="/api/v1", tags=["Strukturanalyse"])

Role = Literal["pca", "varimax", "clusters", "projection", "details"]
ImageRole = Literal["pca", "varimax", "clusters"]
_TILE = re.compile(r"^(\d{1,2})_(\d{1,2})$")
CACHE = {"cache-control": "private, max-age=86400"}


SUGGESTION_NOTE = {
    "de": "Artvorschläge je Cluster stammen aus der automatischen Artbestimmung eines "
    "repräsentativen Ausschnitts, der Wert gehört zum ersten Kandidaten dieser Bestimmung. "
    "Vorschläge benennen den Cluster nicht und können seinem Namen widersprechen.",
    "en": "Species suggestions per cluster come from automatic identification of a "
    "representative crop, the value belongs to the first candidate of that identification. "
    "Suggestions do not name the cluster and may contradict its name.",
}


class ClusterInfo(BaseModel):
    index: int
    color: str
    area_fraction: float
    label: str | None
    label_taxon_id: int | None
    suggestions: list[Any]


class StructureInfo(BaseModel):
    id: str
    photo_id: str
    job_id: str | None
    encoder: str
    encoder_revision: str
    library: str | None
    quality: str
    quality_note: dict[str, str] | None
    method: str | None
    patch_fraction: float | None
    flips: bool | None
    working_size: list[int] | None
    projection_id: str | None
    diversity_index: float | None
    diversity_label: dict[str, str]
    color_note: dict[str, str]
    clusters: list[ClusterInfo]
    shared_clusters: bool
    suggestion_note: dict[str, str]
    files: dict[str, str]
    pyramids: dict[str, str]
    device: str
    runtime_seconds: float
    seed: int
    code_version: str
    automatic: bool
    current: bool
    created_at: datetime


def structure_info(row: StructureResult, clusters: list[StructureCluster]) -> StructureInfo:
    base = f"/api/v1/structure/{row.id}"
    roles = [r for r in ("pca", "varimax", "clusters", "projection", "details") if r in row.files]
    return StructureInfo(
        id=str(row.id),
        photo_id=str(row.photo_id),
        job_id=str(row.job_id) if row.job_id else None,
        encoder=row.encoder,
        encoder_revision=row.encoder_revision,
        library=row.params.get("bibliothek"),
        quality=row.quality,
        quality_note=PREVIEW_NOTE if row.quality == "vorschau" else None,
        method=row.params.get("methode"),
        patch_fraction=row.params.get("ausschnitt"),
        flips=row.params.get("spiegelungen"),
        working_size=row.params.get("arbeitsgroesse"),
        projection_id=str(row.projection_id) if row.projection_id else None,
        diversity_index=row.diversity_index,
        diversity_label=DIVERSITY_LABEL,
        color_note=COLOR_NOTE,
        shared_clusters=bool(row.params.get("shared_clusters", False)),
        suggestion_note=SUGGESTION_NOTE,
        clusters=[
            ClusterInfo(
                index=c.index,
                color=c.color,
                area_fraction=c.area_fraction,
                label=c.label,
                label_taxon_id=c.label_taxon_id,
                suggestions=list(c.suggestions),
            )
            for c in sorted(clusters, key=lambda c: c.index)
        ],
        files={role: f"{base}/files/{role}" for role in roles},
        pyramids={role: f"{base}/pyramid/{role}" for role in row.files.get("kacheln", {})},
        device=row.device,
        runtime_seconds=row.runtime_seconds,
        seed=row.seed,
        code_version=row.code_version,
        automatic=True,
        current=row.current,
        created_at=row.created_at,
    )


async def _clusters(db: AsyncSession, result_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Any]]:
    found: dict[uuid.UUID, list[Any]] = {i: [] for i in result_ids}
    if result_ids:
        rows = await db.scalars(
            select(StructureCluster).where(StructureCluster.result_id.in_(result_ids))
        )
        for cluster in rows:
            found[cluster.result_id].append(cluster)
    return found


async def load_result(
    db: AsyncSession, principal: Any, result_id: uuid.UUID
) -> tuple[StructureResult, Photo]:
    result = await db.get(StructureResult, result_id)
    if result is None:
        raise NotFoundError()
    photo = await load_photo(db, principal, result.photo_id)
    return result, photo


@router.get(
    "/photos/{photo_id}/structure", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def list_structure(
    photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, all: bool = False
) -> list[StructureInfo]:
    """Aktuelle Strukturanalyse eines Fotos, mit `all` auch frühere."""
    await load_photo(db, principal, photo_id)
    query = select(StructureResult).where(StructureResult.photo_id == photo_id)
    if not all:
        query = query.where(StructureResult.current)
    rows = list(await db.scalars(query.order_by(StructureResult.created_at.desc())))
    clusters = await _clusters(db, [r.id for r in rows])
    return [structure_info(r, clusters[r.id]) for r in rows]


def _file(settings: AppSettings, result: StructureResult, role: str) -> tuple[Path, str]:
    entry = result.files.get(role)
    if not isinstance(entry, dict) or result.job_id is None:
        raise NotFoundError()
    path = result_dir(settings.data_dir, result.job_id) / str(entry["datei"])
    if path.parent != result_dir(settings.data_dir, result.job_id) or not path.exists():
        raise NotFoundError()
    return path, str(entry["media_type"])


@router.get(
    "/structure/{result_id}/files/{role}",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
    response_class=FileResponse,
)
async def structure_file(
    result_id: uuid.UUID,
    role: Role,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
) -> FileResponse:
    """Merkmalskarte (PCA, Varimax), Clusterkarte, Projektion oder Angaben zum Lauf."""
    result, _ = await load_result(db, principal, result_id)
    path, media_type = _file(settings, result, role)
    return FileResponse(path, media_type=media_type, headers=CACHE)


def _pyramid_dir(settings: AppSettings, result: StructureResult, role: str) -> Path:
    if role not in result.files.get("kacheln", {}) or result.job_id is None:
        raise NotFoundError()
    return result_dir(settings.data_dir, result.job_id) / "kacheln" / role


@router.get(
    "/structure/{result_id}/pyramid/{role}",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
)
async def structure_pyramid(
    result_id: uuid.UUID,
    role: ImageRole,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
) -> JSONResponse:
    """Beschreibung der Kachelpyramide einer Karte für den Bildbetrachter."""
    result, _ = await load_result(db, principal, result_id)
    path = _pyramid_dir(settings, result, role) / "pyramide.json"
    if not path.exists():
        raise NotFoundError()
    return JSONResponse(content=json.loads(path.read_text(encoding="utf-8")))


@router.get(
    "/structure/{result_id}/tiles/{role}/{level}/{tile}.webp",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
    response_class=FileResponse,
)
async def structure_tile(
    result_id: uuid.UUID,
    role: ImageRole,
    level: Annotated[int, PathParam(ge=0, le=30)],
    tile: str,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
) -> FileResponse:
    """Kachel einer Merkmalskarte der Strukturanalyse im Format WebP."""
    if _TILE.match(tile) is None:
        raise NotFoundError()
    result, _ = await load_result(db, principal, result_id)
    path = _pyramid_dir(settings, result, role) / str(level) / f"{tile}.webp"
    if not path.exists():
        raise NotFoundError()
    return FileResponse(path, media_type="image/webp", headers=CACHE)


PATCH_FRACTIONS = (0.05, 0.1)


class StructureRequest(BaseModel):
    patch_fraction: float = Field(default=0.1, gt=0, le=1)
    flips: bool = True
    method: Literal["kmeans", "gmm"] = "kmeans"
    clusters: Literal["auto"] | Annotated[int, Field(ge=2, le=12)] = "auto"
    quality: Literal["voll", "vorschau"] = "voll"
    use_survey_projection: bool = True

    @field_validator("patch_fraction")
    @classmethod
    def _fraction(cls, value: float) -> float:
        if value not in PATCH_FRACTIONS:
            raise ValueError("5 oder 10 Prozent der kurzen Bildseite")
        return value


class StructureRequested(BaseModel):
    job_id: str
    queue: str
    projection_id: str | None


async def enqueue_structure(
    db: AsyncSession,
    photo: Photo,
    request: StructureRequest,
    created_by: uuid.UUID | None,
    projection: StructureProjection | None,
) -> Any:
    analysis = pathways.active().analyses.get("structure_plot")
    params: dict[str, Any] = {
        "pathway": "structure_plot",
        "manuell": True,
        "patch_fraction": request.patch_fraction,
        "flips": request.flips and request.quality == "voll",
        "method": request.method,
        "clusters": request.clusters,
        "quality": request.quality,
    }
    if projection is not None:
        params["projection_id"] = str(projection.id)
        params["projection_encoder"] = projection.encoder
        if projection.params.get("cluster_geteilt"):
            params["shared_clusters"] = True
    return await queue.enqueue(
        db,
        queue=Queue.CPU if request.quality == "vorschau" else Queue.GPU,
        kind="structure",
        params=params,
        priority=analysis.priority if analysis else 120,
        photo_id=photo.id,
        project_id=photo.project_id,
        created_by=created_by,
    )


@router.post(
    "/photos/{photo_id}/structure",
    status_code=202,
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)],
)
async def request_structure(
    photo_id: uuid.UUID, payload: StructureRequest, principal: CurrentPrincipal, db: DbSession
) -> StructureRequested:
    """Fordert eine Strukturanalyse mit eigenen Parametern an.

    Die Vorschauqualität läuft auf der CPU, verkleinert und ohne Spiegelungen."""
    photo = await load_photo(db, principal, photo_id)
    projection = (
        await latest_projection(db, photo.survey_id) if payload.use_survey_projection else None
    )
    job = await enqueue_structure(db, photo, payload, principal.account_id, projection)
    await audit.record(
        db,
        actor=principal.account_id,
        action="struktur.anfordern",
        object_type="photo",
        object_id=photo.id,
        after={"job_id": str(job.id), **job.params},
    )
    return StructureRequested(
        job_id=str(job.id),
        queue=job.queue.value,
        projection_id=str(projection.id) if projection else None,
    )


class ProjectionShare(BaseModel):
    apply_to_survey: bool = False
    share_clusters: bool = False


class ProjectionShared(BaseModel):
    projection_id: str
    survey_id: str
    encoder: str
    jobs: list[str]


@router.post(
    "/structure/{result_id}/projection",
    status_code=201,
    dependencies=[access(Access.REVIEWER, ApiScope.JOBS)],
)
async def share_structure_projection(
    result_id: uuid.UUID, payload: ProjectionShare, principal: CurrentPrincipal, db: DbSession
) -> ProjectionShared:
    """Macht die Projektion dieses Ergebnisses zur Projektion der Erhebung.

    Weitere Strukturanalysen der Erhebung nutzen sie, damit Farben vergleichbar
    sind. Mit `apply_to_survey` werden die übrigen Fotos der Erhebung neu analysiert."""
    result, photo = await load_result(db, principal, result_id)
    if photo.survey_id is None:
        raise ConflictError("keine_erhebung")
    if "projection" not in result.files:
        raise ConflictError("keine_projektion")
    projection = await share_projection(
        db, result, photo, principal.account_id, payload.share_clusters
    )
    jobs: list[str] = []
    if payload.apply_to_survey:
        others = await db.scalars(
            select(Photo).where(Photo.survey_id == photo.survey_id, Photo.id != photo.id)
        )
        request = StructureRequest(
            patch_fraction=0.05 if result.params.get("ausschnitt") == 0.05 else 0.1,
            flips=bool(result.params.get("spiegelungen", True)),
            method=result.params.get("methode") or "kmeans",
            quality="vorschau" if result.quality == "vorschau" else "voll",
        )
        for other in others:
            job = await enqueue_structure(db, other, request, principal.account_id, projection)
            jobs.append(str(job.id))
    await audit.record(
        db,
        actor=principal.account_id,
        action="struktur.projektion_teilen",
        object_type="survey",
        object_id=photo.survey_id,
        after={
            "projection_id": str(projection.id),
            "ergebnis": str(result.id),
            "auftraege": len(jobs),
            "cluster_geteilt": payload.share_clusters,
        },
    )
    return ProjectionShared(
        projection_id=str(projection.id),
        survey_id=str(photo.survey_id),
        encoder=projection.encoder,
        jobs=jobs,
    )
