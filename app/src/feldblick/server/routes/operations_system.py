"""Betrieb: Systemstatus mit Datenbank, Platte, Version und Commit."""

from __future__ import annotations

import asyncio
import platform
import shutil
import time
from datetime import datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select, text

from feldblick.db.models import Job, JobStatus, Worker
from feldblick.jobs import queue
from feldblick.server.deps import Access, AppSettings, DbSession, access
from feldblick.version import commit, version

router = APIRouter(prefix="/api/v1/operations", tags=["Betrieb"])

STARTED = time.monotonic()
# Unter diesem Anteil freien Speichers warnt der Systemstatus.
DISK_WARNING = 0.1


class DatabaseStatus(BaseModel):
    reachable: bool
    server_version: str | None
    size_bytes: int | None
    revision: str | None
    connections: int | None
    latency_ms: float | None


class DiskStatus(BaseModel):
    path: str
    total_bytes: int
    free_bytes: int
    used_share: float
    warning: bool


class SystemStatus(BaseModel):
    version: str
    commit: str | None
    python: str
    uptime_seconds: float
    now: datetime
    database: DatabaseStatus
    disk: DiskStatus | None
    workers_online: int
    jobs_open: int
    jobs_failed_day: int


@router.get("/system", dependencies=[access(Access.ADMIN)])
async def system(db: DbSession, settings: AppSettings) -> SystemStatus:
    """Zustand von Datenbank, Platte und Anwendung. Der Pfad der Daten steht nur hier."""
    start = time.perf_counter()
    now = await queue.db_now(db)
    latency = (time.perf_counter() - start) * 1000
    server_version = await db.scalar(text("SHOW server_version"))
    size = await db.scalar(text("SELECT pg_database_size(current_database())"))
    revision = await db.scalar(text("SELECT version_num FROM alembic_version LIMIT 1"))
    connections = await db.scalar(
        text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")
    )
    disk: DiskStatus | None = None
    try:
        usage = await asyncio.to_thread(shutil.disk_usage, settings.data_dir)
        # Was der Anwendung nicht mehr frei steht, zählt als belegt, auch Reserven des Systems.
        used_share = 1 - usage.free / usage.total if usage.total else 0.0
        disk = DiskStatus(
            path=str(settings.data_dir),
            total_bytes=usage.total,
            free_bytes=usage.free,
            used_share=round(used_share, 4),
            warning=usage.free < DISK_WARNING * usage.total,
        )
    except OSError:
        disk = None
    heartbeat = now - timedelta(minutes=settings.gpu_heartbeat_timeout_minutes)
    workers = await db.scalar(
        select(func.count()).select_from(Worker).where(Worker.last_seen_at >= heartbeat)
    )
    open_jobs = await db.scalar(
        select(func.count())
        .select_from(Job)
        .where(Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)))
    )
    failed = await db.scalar(
        select(func.count())
        .select_from(Job)
        .where(Job.status == JobStatus.FAILED, Job.finished_at >= now - timedelta(days=1))
    )
    return SystemStatus(
        version=version(),
        commit=commit(),
        python=platform.python_version(),
        uptime_seconds=round(time.monotonic() - STARTED, 1),
        now=now,
        database=DatabaseStatus(
            reachable=True,
            server_version=str(server_version) if server_version else None,
            size_bytes=int(size) if size is not None else None,
            revision=str(revision) if revision else None,
            connections=int(connections) if connections is not None else None,
            latency_ms=round(latency, 1),
        ),
        disk=disk,
        workers_online=int(workers or 0),
        jobs_open=int(open_jobs or 0),
        jobs_failed_day=int(failed or 0),
    )
