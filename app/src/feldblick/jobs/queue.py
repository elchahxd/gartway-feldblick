"""Warteschlange in PostgreSQL mit `FOR UPDATE SKIP LOCKED`.

Zustände: QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED. Ein laufender Auftrag hält
einen Lease, den Herzschläge verlängern. Läuft der Lease ab, geht der Auftrag mit
Rückstellung zurück in die Warteschlange oder scheitert nach dem letzten Versuch.
Eine kleinere Zahl bei `priority` kommt früher an die Reihe.

Der Status eines Fotos folgt seinen Aufträgen. Ein neuer Auftrag setzt ein ausgewertetes Foto
zurück auf „in Bearbeitung“, und sobald kein Auftrag zum Foto mehr wartet oder läuft, gilt es
als ausgewertet. Scheitert die Bildzuordnung endgültig, ist das Foto gescheitert.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import Job, JobStatus, Photo, PhotoStatus, Queue
from feldblick.errors import JobStateError, LeaseLostError, NotFoundError

LEASE_SECONDS = 120
HEARTBEAT_SECONDS = 30
BACKOFF_BASE_SECONDS = 30
BACKOFF_MAX_SECONDS = 900
TERMINAL = frozenset({JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED})


def backoff(attempts: int) -> timedelta:
    """Rückstellung nach dem n-ten gescheiterten Versuch: 30 s, 60 s, 120 s bis 15 min."""
    seconds = BACKOFF_BASE_SECONDS * 2 ** max(attempts - 1, 0)
    return timedelta(seconds=min(seconds, BACKOFF_MAX_SECONDS))


async def db_now(db: AsyncSession) -> datetime:
    """Uhrzeit der Datenbank. Alle Fristen der Warteschlange beziehen sich auf sie."""
    value = await db.scalar(select(func.clock_timestamp()))
    assert isinstance(value, datetime)
    return value


async def enqueue(
    db: AsyncSession,
    *,
    queue: Queue,
    kind: str,
    params: dict[str, Any] | None = None,
    priority: int = 100,
    photo_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    parent_id: uuid.UUID | None = None,
    idempotency_key: str | None = None,
    created_by: uuid.UUID | None = None,
    max_attempts: int = 3,
    seed: int = 0,
) -> Job:
    """Legt einen Auftrag an. Mit gleichem `idempotency_key` entsteht kein zweiter."""
    values: dict[str, Any] = {
        "id": uuid.uuid4(),
        "queue": queue,
        "kind": kind,
        "params": params or {},
        "priority": priority,
        "photo_id": photo_id,
        "project_id": project_id,
        "parent_id": parent_id,
        "idempotency_key": idempotency_key,
        "created_by": created_by,
        "max_attempts": max_attempts,
        "seed": seed,
    }
    statement = insert(Job).values(**values)
    if idempotency_key is not None:
        statement = statement.on_conflict_do_nothing(index_elements=["idempotency_key"])
    await db.execute(statement)
    if idempotency_key is not None:
        job = await db.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
    else:
        job = await db.get(Job, values["id"])
    assert job is not None
    if photo_id is not None and job.status not in TERMINAL:
        await db.execute(
            update(Photo)
            .where(Photo.id == photo_id, Photo.status == PhotoStatus.ANALYSED)
            .values(status=PhotoStatus.PROCESSING)
        )
    return job


async def finished(db: AsyncSession, job: Job) -> None:
    """Folgen eines beendeten Auftrags: Status des Fotos und Benachrichtigung über Webhooks."""
    await settle_photo(db, job)
    from feldblick import webhooks

    await webhooks.job_finished(db, job)


async def settle_photo(db: AsyncSession, job: Job) -> None:
    """Schließt den Status des Fotos ab, wenn der Auftrag der letzte offene war."""
    if job.photo_id is None:
        return
    # Enden zwei Aufträge desselben Fotos gleichzeitig, sähe jede Transaktion den anderen noch
    # offen, und das Foto bliebe in Bearbeitung. Die Sperre der Fotozeile reiht sie ein. Die
    # zweite prüft danach mit einem neuen Stand, der den Abschluss der ersten enthält.
    await db.execute(select(Photo.id).where(Photo.id == job.photo_id).with_for_update())
    if job.kind == "capture_kind" and job.status is JobStatus.FAILED:
        await db.execute(
            update(Photo)
            .where(Photo.id == job.photo_id, Photo.status == PhotoStatus.UPLOADED)
            .values(status=PhotoStatus.FAILED)
        )
    still_open = exists().where(
        Job.photo_id == job.photo_id, Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING])
    )
    await db.execute(
        update(Photo)
        .where(Photo.id == job.photo_id, Photo.status == PhotoStatus.PROCESSING, ~still_open)
        .values(status=PhotoStatus.ANALYSED)
    )


async def claim(
    db: AsyncSession,
    *,
    queues: Sequence[Queue],
    kinds: Sequence[str],
    worker_id: str,
    models: Sequence[str] | None = None,
) -> Job | None:
    """Teilt den nächsten passenden Auftrag zu. Gleichzeitige Aufrufe erhalten verschiedene."""
    now = await db_now(db)
    conditions = [
        Job.status == JobStatus.QUEUED,
        Job.queue.in_(list(queues)),
        Job.kind.in_(list(kinds)),
        Job.run_after <= now,
    ]
    if models is not None:
        wanted = Job.params["model"].astext
        conditions.append(or_(wanted.is_(None), wanted.in_(list(models))))
    job = await db.scalar(
        select(Job)
        .where(and_(*conditions))
        .order_by(Job.priority, Job.run_after, Job.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    await start(db, job, worker_id, now)
    return job


async def start(db: AsyncSession, job: Job, worker_id: str, now: datetime | None = None) -> None:
    """Übergibt einen wartenden Auftrag an einen Worker, mit Lease und Herzschlag."""
    now = now or await db_now(db)
    job.status = JobStatus.RUNNING
    job.worker_id = worker_id
    job.attempts += 1
    job.lease_until = now + timedelta(seconds=LEASE_SECONDS)
    job.heartbeat_at = now
    job.started_at = now
    job.progress = None
    job.error_class = None
    job.error_message = None
    await db.flush()


async def lock(db: AsyncSession, job_id: uuid.UUID) -> Job:
    job = await db.get(Job, job_id, with_for_update=True, populate_existing=True)
    if job is None:
        raise NotFoundError()
    return job


def _owned(job: Job, worker_id: str) -> None:
    if job.status is not JobStatus.RUNNING or job.worker_id != worker_id:
        raise LeaseLostError()


async def heartbeat(
    db: AsyncSession, job_id: uuid.UUID, worker_id: str, progress: float | None
) -> bool:
    """Verlängert den Lease. Liefert True, wenn der Auftrag abgebrochen wurde."""
    job = await lock(db, job_id)
    if job.status is JobStatus.CANCELLED and job.worker_id == worker_id:
        return True
    _owned(job, worker_id)
    now = await db_now(db)
    job.lease_until = now + timedelta(seconds=LEASE_SECONDS)
    job.heartbeat_at = now
    if progress is not None:
        job.progress = progress
    await db.flush()
    return False


async def record_failure(
    db: AsyncSession,
    job: Job,
    *,
    error_class: str,
    message: str,
    retryable: bool,
    delay: bool = True,
) -> None:
    """Hält einen gescheiterten Versuch fest.

    Solange Versuche bleiben, geht der Auftrag mit Rückstellung zurück in die Warteschlange."""
    now = await db_now(db)
    job.error_class = error_class[:40]
    job.error_message = message[:500]
    job.lease_until = None
    job.progress = None
    if retryable and job.attempts < job.max_attempts:
        job.status = JobStatus.QUEUED
        job.worker_id = None
        job.run_after = now + backoff(job.attempts) if delay else now
    else:
        job.status = JobStatus.FAILED
        job.finished_at = now
    await db.flush()
    if job.status is JobStatus.FAILED:
        await finished(db, job)


async def fail(
    db: AsyncSession,
    job_id: uuid.UUID,
    worker_id: str,
    *,
    error_class: str,
    message: str,
    retryable: bool,
) -> Job:
    job = await lock(db, job_id)
    if job.status is JobStatus.CANCELLED:
        return job
    _owned(job, worker_id)
    await record_failure(db, job, error_class=error_class, message=message, retryable=retryable)
    return job


async def postpone(
    db: AsyncSession, job_id: uuid.UUID, worker_id: str, *, seconds: float, reason: str
) -> Job:
    """Stellt einen Auftrag zurück, ohne dass der Versuch zählt.

    Für Aufgaben, die gerade nicht laufen dürfen, etwa bei abgeschaltetem Dienst."""
    job = await lock(db, job_id)
    if job.status is JobStatus.CANCELLED:
        return job
    _owned(job, worker_id)
    job.status = JobStatus.QUEUED
    job.worker_id = None
    job.lease_until = None
    job.progress = None
    job.attempts = max(job.attempts - 1, 0)
    job.run_after = await db_now(db) + timedelta(seconds=seconds)
    job.error_class = "externer_dienst"
    job.error_message = reason[:500]
    await db.flush()
    return job


async def cancel(db: AsyncSession, job_id: uuid.UUID) -> Job:
    """Bricht einen wartenden oder laufenden Auftrag ab. Der Worker erfährt es beim Herzschlag."""
    job = await lock(db, job_id)
    if job.status in TERMINAL:
        if job.status is JobStatus.CANCELLED:
            return job
        raise JobStateError()
    job.status = JobStatus.CANCELLED
    job.finished_at = await db_now(db)
    job.lease_until = None
    await db.flush()
    await finished(db, job)
    return job


async def retry(db: AsyncSession, job_id: uuid.UUID) -> Job:
    """Stellt einen gescheiterten oder abgebrochenen Auftrag mit frischen Versuchen neu ein."""
    job = await lock(db, job_id)
    if job.status not in (JobStatus.FAILED, JobStatus.CANCELLED):
        raise JobStateError()
    job.status = JobStatus.QUEUED
    job.attempts = 0
    job.run_after = await db_now(db)
    job.lease_until = None
    job.heartbeat_at = None
    job.worker_id = None
    job.progress = None
    job.started_at = None
    job.finished_at = None
    job.error_class = None
    job.error_message = None
    await db.flush()
    if job.photo_id is not None:
        # Ein Foto, dessen Aufnahmeart scheiterte, beginnt wieder beim Hochladen.
        if job.kind == "capture_kind":
            await db.execute(
                update(Photo)
                .where(Photo.id == job.photo_id, Photo.status == PhotoStatus.FAILED)
                .values(status=PhotoStatus.UPLOADED)
            )
        await db.execute(
            update(Photo)
            .where(Photo.id == job.photo_id, Photo.status == PhotoStatus.ANALYSED)
            .values(status=PhotoStatus.PROCESSING)
        )
    return job


async def reap_expired(db: AsyncSession) -> int:
    """Gibt Aufträge mit abgelaufenem Lease sofort wieder frei. Liefert die Zahl der Aufträge.

    Ein abgelaufener Lease deutet auf einen ausgefallenen Worker, nicht auf einen
    fehlerhaften Auftrag. Er zählt als Versuch, aber ohne Rückstellung."""
    now = await db_now(db)
    expired = (
        await db.scalars(
            select(Job)
            .where(Job.status == JobStatus.RUNNING, Job.lease_until < now)
            .with_for_update(skip_locked=True)
        )
    ).all()
    for job in expired:
        await record_failure(
            db,
            job,
            error_class="zeitueberschreitung",
            message="Der Worker hat sich nicht rechtzeitig gemeldet, etwa nach einem Neustart",
            retryable=True,
            delay=False,
        )
    return len(expired)


async def position(db: AsyncSession, job: Job) -> int | None:
    """Platz in der Warteschlange, 1 ist der nächste Auftrag."""
    if job.status is not JobStatus.QUEUED:
        return None
    ahead = await db.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.status == JobStatus.QUEUED,
            Job.queue == job.queue,
            Job.id != job.id,
            or_(
                Job.priority < job.priority,
                and_(Job.priority == job.priority, Job.run_after < job.run_after),
                and_(
                    Job.priority == job.priority,
                    Job.run_after == job.run_after,
                    Job.created_at < job.created_at,
                ),
            ),
        )
    )
    return int(ahead or 0) + 1


@dataclass(frozen=True)
class JobMetrics:
    wait_seconds: float | None
    run_seconds: float | None
    gpu_seconds: float


def metrics(job: Job, now: datetime) -> JobMetrics:
    """Wartezeit bis zum Start des letzten Versuchs, Laufzeit und GPU-Sekunden."""
    wait = (job.started_at - job.created_at).total_seconds() if job.started_at else None
    if wait is None and job.status is JobStatus.QUEUED:
        wait = (now - job.created_at).total_seconds()
    run = None
    if job.started_at is not None:
        end = job.finished_at if job.status in TERMINAL and job.finished_at else now
        run = max((end - job.started_at).total_seconds(), 0.0)
    return JobMetrics(
        wait_seconds=round(wait, 3) if wait is not None else None,
        run_seconds=round(run, 3) if run is not None else None,
        gpu_seconds=job.gpu_seconds,
    )
