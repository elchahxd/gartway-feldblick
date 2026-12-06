"""Exporte je Erhebung oder Projekt: anfordern, auflisten, Status und Herunterladen."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.analysis import species
from feldblick.db.models import Job, JobStatus, Project, Queue
from feldblick.errors import ExportNotReadyError, NotFoundError, ValidationFailedError
from feldblick.export import run
from feldblick.jobs import queue
from feldblick.server.deps import (
    Access,
    ApiScope,
    AppSettings,
    CurrentPrincipal,
    DbSession,
    access,
    require_project,
)
from feldblick.server.routes.composition import load_survey

router = APIRouter(prefix="/api/v1", tags=["Export"])

MEDIA_TYPE = "application/zip"


class ExportRequest(BaseModel):
    # Optional, damit der Projektzugang vor der Eingabe geprüft wird.
    format: Literal["csv", "geojson", "dwca"] | None = None
    confirmed_only: bool = False
    generalize: bool = False
    include_photos: bool = True
    language: Literal["de", "en"] = "de"


class ExportView(BaseModel):
    id: str
    status: str
    format: str
    scope: str
    scope_id: str
    options: dict[str, Any]
    created_at: datetime
    finished_at: datetime | None
    expires_at: datetime | None
    sha256: str | None
    bytes: int | None
    counts: dict[str, int]
    hints: list[str]
    generalized: bool | None
    file_name: str
    error: str | None


def _file_name(job: Job) -> str:
    params = job.params
    scope = "erhebung" if params.get("scope") == "survey" else "projekt"
    stamp = job.created_at.strftime("%Y%m%d-%H%M")
    return f"feldblick-{scope}-{params.get('format')}-{stamp}.zip"


def export_view(job: Job, days: int) -> ExportView:
    result = job.result or {}
    finished = job.status is JobStatus.SUCCEEDED
    return ExportView(
        id=str(job.id),
        status=job.status.value,
        format=str(job.params.get("format")),
        scope=str(job.params.get("scope")),
        scope_id=str(job.params.get("scope_id")),
        options={k: v for k, v in job.params.items() if k not in {"scope", "scope_id"}},
        created_at=job.created_at,
        finished_at=job.finished_at,
        expires_at=job.finished_at + timedelta(days=days) if finished and job.finished_at else None,
        sha256=result.get("sha256"),
        bytes=result.get("bytes"),
        counts=result.get("anzahl", {}),
        hints=result.get("hinweise", []),
        generalized=result.get("verallgemeinert"),
        file_name=_file_name(job),
        error=job.error_message,
    )


async def _days(db: AsyncSession) -> int:
    return (await species.instance_settings(db)).retention.exports_days


async def _request(
    db: AsyncSession,
    principal: Any,
    scope: Literal["survey", "project"],
    scope_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: ExportRequest | None,
) -> ExportView:
    if payload is None or payload.format is None:
        raise ValidationFailedError(fields=["format"])
    params = {"scope": scope, "scope_id": str(scope_id), **payload.model_dump()}
    job = await queue.enqueue(
        db,
        queue=Queue.APP,
        kind=run.KIND,
        params=params,
        project_id=project_id,
        priority=160,
        created_by=principal.account_id,
    )
    await audit.record(
        db,
        actor=principal.account_id,
        action=audit.EXPORT_REQUEST,
        object_type=run.KIND,
        object_id=job.id,
        after=params,
    )
    await db.refresh(job)
    return export_view(job, await _days(db))


@router.post(
    "/surveys/{survey_id}/exports",
    status_code=202,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def request_survey_export(
    survey_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    payload: ExportRequest | None = None,
) -> ExportView:
    """Stößt einen Export der Erhebung als CSV, GeoJSON oder Darwin Core Archive an."""
    survey = await load_survey(db, principal, survey_id)
    return await _request(db, principal, "survey", survey.id, survey.project_id, payload)


@router.post(
    "/projects/{project_id}/exports",
    status_code=202,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def request_project_export(
    project_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    payload: ExportRequest | None = None,
) -> ExportView:
    """Stößt einen Export des ganzen Projekts an."""
    await require_project(db, principal, project_id)
    if await db.get(Project, project_id) is None:
        raise NotFoundError()
    return await _request(db, principal, "project", project_id, project_id, payload)


@router.get("/projects/{project_id}/exports", dependencies=[access(Access.MANAGER, ApiScope.READ)])
async def list_exports(
    project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> list[ExportView]:
    """Exporte des Projekts, neueste zuerst."""
    await require_project(db, principal, project_id)
    rows = await db.scalars(
        select(Job)
        .where(Job.project_id == project_id, Job.kind == run.KIND)
        .order_by(Job.created_at.desc())
        .limit(200)
    )
    days = await _days(db)
    return [export_view(j, days) for j in rows]


async def _export(db: AsyncSession, principal: Any, export_id: uuid.UUID) -> Job:
    job = await db.get(Job, export_id)
    if job is None or job.kind != run.KIND or job.project_id is None:
        raise NotFoundError()
    await require_project(db, principal, job.project_id)
    return job


@router.get("/exports/{export_id}", dependencies=[access(Access.MANAGER, ApiScope.READ)])
async def export_status(
    export_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> ExportView:
    """Status, Prüfsumme und Zeilenzahlen eines Exports."""
    job = await _export(db, principal, export_id)
    return export_view(job, await _days(db))


@router.get(
    "/exports/{export_id}/file",
    response_class=FileResponse,
    dependencies=[access(Access.MANAGER, ApiScope.READ)],
)
async def export_file(
    export_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> FileResponse:
    """Das ZIP-Archiv. Die Prüfsumme steht im Kopf `ETag` und im Status."""
    job = await _export(db, principal, export_id)
    if job.status is not JobStatus.SUCCEEDED:
        raise ExportNotReadyError()
    path = run.archive_path(settings, job.id)
    if not path.exists():
        raise NotFoundError()
    digest = str((job.result or {}).get("sha256", ""))
    await audit.record(
        db,
        actor=principal.account_id,
        action=audit.EXPORT_DOWNLOAD,
        object_type=run.KIND,
        object_id=job.id,
        after={"sha256": digest},
    )
    return FileResponse(
        path,
        media_type=MEDIA_TYPE,
        filename=_file_name(job),
        headers={"ETag": f'"{digest}"', "Cache-Control": "private, no-store"},
    )
