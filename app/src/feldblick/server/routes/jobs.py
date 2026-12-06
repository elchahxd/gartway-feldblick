"""Aufträge lesen, abbrechen und ihren Verlauf als Server-Sent Events verfolgen."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from feldblick import audit
from feldblick.auth.sessions import Principal
from feldblick.config import Settings
from feldblick.db.models import Job, JobStatus, Role
from feldblick.errors import NotFoundError
from feldblick.jobs import events, queue
from feldblick.server.deps import (
    Access,
    ApiScope,
    AppSettings,
    CurrentPrincipal,
    DbSession,
    access,
    require_project,
)
from feldblick.server.paging import MAX_OFFSET, page_headers, total

router = APIRouter(prefix="/api/v1", tags=["Aufträge"])

SSE_HEADERS = {"cache-control": "no-store", "x-accel-buffering": "no"}


class JobInfo(BaseModel):
    job_id: str
    kind: str
    queue: str
    status: str
    phase: str
    position: int | None
    progress: float | None
    attempts: int
    photo_id: str | None
    gpu: dict[str, Any] | None
    error_class: str | None
    wait_seconds: float | None
    run_seconds: float | None
    gpu_seconds: float
    max_attempts: int
    project_id: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    cost_eur: float
    error_message: str | None
    model_versions: dict[str, Any]
    code_version: str | None


async def job_info(db: AsyncSession, job: Job, settings: Settings | None = None) -> JobInfo:
    gpu = await events.gpu_state(db, settings)
    described = await events.describe(db, job, gpu)
    return JobInfo(
        **described,
        max_attempts=job.max_attempts,
        project_id=str(job.project_id) if job.project_id else None,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        cost_eur=job.cost_eur,
        error_message=job.error_message,
        model_versions=dict(job.model_versions),
        code_version=job.code_version,
    )


async def load_job(db: AsyncSession, principal: Principal, job_id: uuid.UUID) -> Job:
    """Auftrag mit Prüfung des Projekts. Aufträge ohne Projekt sieht die Projektleitung."""
    job = await db.get(Job, job_id)
    if job is None:
        raise NotFoundError()
    if job.project_id is not None:
        await require_project(db, principal, job.project_id)
    elif not principal.has(Role.MANAGER):
        raise NotFoundError()
    return job


@router.get("/jobs/{job_id}", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def get_job(
    job_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> JobInfo:
    """Zustand, Position, Fortschritt und Kennzahlen eines Auftrags."""
    return await job_info(db, await load_job(db, principal, job_id), settings)


@router.post("/jobs/{job_id}/cancel", dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)])
async def cancel_job(job_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> JobInfo:
    """Bricht einen wartenden oder laufenden Auftrag ab."""
    job = await load_job(db, principal, job_id)
    before = job.status.value
    job = await queue.cancel(db, job.id)
    await audit.record(
        db,
        actor=principal.account_id,
        action="auftrag.abbrechen",
        object_type="job",
        object_id=job.id,
        before={"status": before},
        after={"status": job.status.value},
    )
    return await job_info(db, job)


@router.get("/projects/{project_id}/jobs", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def list_jobs(
    project_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    request: Request,
    response: Response,
    status: JobStatus | None = None,
    photo_id: uuid.UUID | None = None,
    kind: str | None = Query(default=None, max_length=40),
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> list[JobInfo]:
    """Aufträge des Projekts, neueste zuerst, seitenweise mit Gesamtzahl."""
    await require_project(db, principal, project_id)
    query = select(Job).where(Job.project_id == project_id)
    if status is not None:
        query = query.where(Job.status == status)
    if photo_id is not None:
        query = query.where(Job.photo_id == photo_id)
    if kind is not None:
        query = query.where(Job.kind == kind)
    page_headers(request, response, await total(db, query), limit, offset)
    query = query.order_by(Job.created_at.desc(), Job.id).limit(limit).offset(offset)
    return [await job_info(db, job, settings) for job in await db.scalars(query)]


@router.get(
    "/jobs/{job_id}/events",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
    response_class=StreamingResponse,
)
async def job_events(
    job_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    max_seconds: Annotated[float, Query(gt=0, le=3600)] = 600,
) -> StreamingResponse:
    """Server-Sent Events eines Auftrags bis zu seinem Abschluss."""
    job = await load_job(db, principal, job_id)
    target = job.id

    def condition(_opened: datetime) -> ColumnElement[bool]:
        return Job.id == target

    generator = events.stream(
        condition, until_finished=True, max_seconds=max_seconds, settings=settings
    )
    return StreamingResponse(generator, media_type="text/event-stream", headers=SSE_HEADERS)


@router.get(
    "/projects/{project_id}/events",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
    response_class=StreamingResponse,
)
async def project_events(
    project_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    max_seconds: Annotated[float, Query(gt=0, le=3600)] = 300,
) -> StreamingResponse:
    """Server-Sent Events aller offenen und kürzlich geänderten Aufträge eines Projekts."""
    await require_project(db, principal, project_id)

    def condition(opened: datetime) -> ColumnElement[bool]:
        return (Job.project_id == project_id) & or_(
            Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]), Job.updated_at >= opened
        )

    generator = events.stream(
        condition, until_finished=False, max_seconds=max_seconds, settings=settings
    )
    return StreamingResponse(generator, media_type="text/event-stream", headers=SSE_HEADERS)
