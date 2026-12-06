"""Betrieb: Warteschlangen je Status, Aufträge mit Wiederholen und Abbrechen, Worker."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from feldblick import audit
from feldblick.db.models import Job, JobStatus, Project, Queue, Worker
from feldblick.errors import NotFoundError
from feldblick.jobs import queue
from feldblick.server.deps import Access, AppSettings, CurrentPrincipal, DbSession, access
from feldblick.server.paging import MAX_OFFSET

router = APIRouter(prefix="/api/v1/operations", tags=["Betrieb"])

# Abgeschlossene Aufträge zählen nur aus diesem Zeitraum, offene immer.
RECENT = timedelta(days=7)
PAGE = 50


class QueueCount(BaseModel):
    queue: str
    status: str
    count: int


class JobRow(BaseModel):
    id: str
    queue: str
    kind: str
    status: str
    attempts: int
    max_attempts: int
    priority: int
    progress: float | None
    project_id: str | None
    project_name: str | None
    photo_id: str | None
    worker_id: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error_class: str | None
    error_message: str | None
    gpu_seconds: float
    cost_eur: float


class WorkerRow(BaseModel):
    id: str
    queues: list[str]
    capabilities: dict[str, Any]
    device: str | None
    code_version: str | None
    first_seen_at: datetime
    last_seen_at: datetime
    online: bool


class QueueOverview(BaseModel):
    counts: list[QueueCount]
    recent_days: int
    jobs: list[JobRow]
    total: int
    workers: list[WorkerRow]
    now: datetime


def _row(job: Job, project_name: str | None) -> JobRow:
    return JobRow(
        id=str(job.id),
        queue=job.queue.value,
        kind=job.kind,
        status=job.status.value,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        priority=job.priority,
        progress=job.progress,
        project_id=str(job.project_id) if job.project_id else None,
        project_name=project_name,
        photo_id=str(job.photo_id) if job.photo_id else None,
        worker_id=job.worker_id,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        error_class=job.error_class,
        error_message=job.error_message,
        gpu_seconds=job.gpu_seconds,
        cost_eur=job.cost_eur,
    )


@router.get("/queues", dependencies=[access(Access.ADMIN)])
async def queues(
    db: DbSession,
    settings: AppSettings,
    queue_name: Queue | None = Query(default=None, alias="queue"),  # noqa: B008
    status: JobStatus | None = None,
    offset: int = Query(default=0, ge=0, le=MAX_OFFSET),
) -> QueueOverview:
    """Zahl der Aufträge je Warteschlange und Status, eine Seite der Aufträge und die Worker."""
    now = await queue.db_now(db)
    since = now - RECENT
    recent = (Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING))) | (Job.created_at >= since)
    counts = [
        QueueCount(queue=q.value, status=s.value, count=int(n))
        for q, s, n in (
            await db.execute(
                select(Job.queue, Job.status, func.count())
                .where(recent)
                .group_by(Job.queue, Job.status)
                .order_by(Job.queue, Job.status)
            )
        ).all()
    ]
    filters: list[Any] = [recent]
    if queue_name is not None:
        filters.append(Job.queue == queue_name)
    if status is not None:
        filters.append(Job.status == status)
    total = int(await db.scalar(select(func.count()).select_from(Job).where(*filters)) or 0)
    rows = (
        await db.execute(
            select(Job, Project.name)
            .outerjoin(Project, Project.id == Job.project_id)
            .where(*filters)
            .order_by(Job.created_at.desc(), Job.id)
            .offset(offset)
            .limit(PAGE)
        )
    ).all()
    heartbeat = timedelta(minutes=settings.gpu_heartbeat_timeout_minutes)
    workers = (
        await db.scalars(
            select(Worker).where(Worker.last_seen_at >= now - RECENT).order_by(Worker.id)
        )
    ).all()
    return QueueOverview(
        counts=counts,
        recent_days=RECENT.days,
        jobs=[_row(job, name) for job, name in rows],
        total=total,
        workers=[
            WorkerRow(
                id=w.id,
                queues=[str(q) for q in w.queues or []],
                capabilities=w.capabilities or {},
                device=w.device,
                code_version=w.code_version,
                first_seen_at=w.first_seen_at,
                last_seen_at=w.last_seen_at,
                online=now - w.last_seen_at <= heartbeat,
            )
            for w in workers
        ],
        now=now,
    )


async def _job(db: DbSession, job_id: uuid.UUID) -> tuple[Job, str | None]:
    row = (
        await db.execute(
            select(Job, Project.name)
            .outerjoin(Project, Project.id == Job.project_id)
            .where(Job.id == job_id)
        )
    ).first()
    if row is None:
        raise NotFoundError()
    return row[0], row[1]


@router.post("/jobs/{job_id}/retry", dependencies=[access(Access.ADMIN)])
async def retry_job(job_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> JobRow:
    """Stellt einen gescheiterten oder abgebrochenen Auftrag neu ein."""
    job, _ = await _job(db, job_id)
    before = {"status": job.status.value, "attempts": job.attempts, "error": job.error_class}
    job = await queue.retry(db, job.id)
    await audit.record(
        db,
        actor=principal.account_id,
        action=audit.JOB_RETRY,
        object_type="job",
        object_id=job.id,
        before=before,
        after={"status": job.status.value},
    )
    return _row(*await _job(db, job.id))


@router.post("/jobs/{job_id}/cancel", dependencies=[access(Access.ADMIN)])
async def cancel_job(job_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> JobRow:
    """Bricht einen wartenden oder laufenden Auftrag ab."""
    job, _ = await _job(db, job_id)
    before = {"status": job.status.value}
    job = await queue.cancel(db, job.id)
    await audit.record(
        db,
        actor=principal.account_id,
        action=audit.JOB_CANCEL,
        object_type="job",
        object_id=job.id,
        before=before,
        after={"status": job.status.value},
    )
    return _row(*await _job(db, job.id))
