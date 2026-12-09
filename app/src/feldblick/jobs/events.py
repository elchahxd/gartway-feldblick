"""Zustand der Aufträge für die Oberfläche und Server-Sent Events.

Phasen: `wartend` (mit Position), `gpu_startet` (mit erwarteter Bereitschaft),
`laeuft` (mit Fortschritt), `fertig`, `fehler` und `abgebrochen`.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import time
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.db.models import GpuSession, GpuState, Job, JobStatus, Queue
from feldblick.jobs import queue

POLL_SECONDS = 1.0
KEEPALIVE_SECONDS = 15.0
ACTIVE_GPU = (GpuState.STARTING, GpuState.READY, GpuState.STOPPING)

PHASES = {
    JobStatus.QUEUED: "wartend",
    JobStatus.RUNNING: "laeuft",
    JobStatus.SUCCEEDED: "fertig",
    JobStatus.FAILED: "fehler",
    JobStatus.CANCELLED: "abgebrochen",
}


async def gpu_state(db: AsyncSession, settings: Settings | None = None) -> dict[str, Any] | None:
    """Laufende GPU-Sitzung mit erwarteter Bereitschaft aus den letzten Kaltstarts.

    Ohne laufende Sitzung steht unter `hint` ein verständlicher Hinweis, warum
    GPU-Aufträge warten, etwa wegen des Budgets oder eines fehlgeschlagenen Starts.
    Ohne GPU-Anbieter bedient ein ständig laufender Worker die Warteschlange GPU, oft
    auf der CPU. Der Zustand heißt dann `ungesteuert`, auch wenn zurzeit kein Worker
    verbunden ist, und die Oberfläche spricht von der Warteschlange statt von der GPU."""
    active = await db.scalar(
        select(GpuSession)
        .where(GpuSession.state.in_(ACTIVE_GPU))
        .order_by(GpuSession.requested_at.desc())
        .limit(1)
    )
    if active is None:
        if settings is None:
            return None
        from feldblick.gpu.controller import waiting_hint

        hint = await waiting_hint(db, settings, await queue.db_now(db))
        if hint is None and settings.gpu_provider != "none":
            return None
        state = "ungesteuert" if settings.gpu_provider == "none" else "aus"
        return {"state": state, "requested_at": None, "expected_ready_at": None, "hint": hint}
    expected: datetime | None = None
    if active.state is GpuState.STARTING:
        rows = (
            await db.execute(
                select(GpuSession.requested_at, GpuSession.ready_at)
                .where(GpuSession.ready_at.is_not(None))
                .order_by(GpuSession.requested_at.desc())
                .limit(10)
            )
        ).all()
        starts = [(ready - asked).total_seconds() for asked, ready in rows if ready is not None]
        if starts:
            expected = active.requested_at + timedelta(seconds=statistics.median(starts))
    return {
        "state": active.state.value,
        "requested_at": active.requested_at.isoformat(),
        "expected_ready_at": expected.isoformat() if expected else None,
        "hint": None,
    }


async def describe(db: AsyncSession, job: Job, gpu: dict[str, Any] | None) -> dict[str, Any]:
    now = await queue.db_now(db)
    phase = PHASES[job.status]
    if (
        job.status is JobStatus.QUEUED
        and job.queue is Queue.GPU
        and gpu is not None
        and gpu["state"] == GpuState.STARTING.value
    ):
        phase = "gpu_startet"
    measured = queue.metrics(job, now)
    return {
        "job_id": str(job.id),
        "kind": job.kind,
        "queue": job.queue.value,
        "status": job.status.value,
        "phase": phase,
        "position": await queue.position(db, job),
        "progress": job.progress,
        "attempts": job.attempts,
        "photo_id": str(job.photo_id) if job.photo_id else None,
        "gpu": gpu if job.queue is Queue.GPU and job.status is JobStatus.QUEUED else None,
        "error_class": job.error_class,
        "wait_seconds": measured.wait_seconds,
        "run_seconds": measured.run_seconds,
        "gpu_seconds": measured.gpu_seconds,
    }


def _signature(event: dict[str, Any]) -> tuple[Any, ...]:
    gpu = event["gpu"] or {}
    return (
        event["phase"],
        event["position"],
        event["progress"],
        event["attempts"],
        gpu.get("expected_ready_at"),
        (gpu.get("hint") or {}).get("code"),
    )


def format_event(event_id: int, name: str, data: dict[str, Any]) -> str:
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"id: {event_id}\nevent: {name}\ndata: {body}\n\n"


async def stream(
    condition: Callable[[datetime], ColumnElement[bool]],
    *,
    until_finished: bool,
    max_seconds: float,
    settings: Settings | None = None,
) -> AsyncIterator[str]:
    """Sendet Ereignisse, sobald sich ein Auftrag ändert.

    `condition` wählt die beobachteten Aufträge und erhält den Beginn des Streams.
    Mit `until_finished` endet der Stream, sobald alle Aufträge abgeschlossen sind."""
    started = time.monotonic()
    last_sent = started
    seen: dict[str, tuple[Any, ...]] = {}
    counter = 0
    yield "retry: 3000\n\n"
    async with db_session.session_scope() as db:
        opened = await queue.db_now(db)
    while True:
        async with db_session.session_scope() as db:
            jobs = (
                await db.scalars(select(Job).where(condition(opened)).order_by(Job.created_at))
            ).all()
            gpu = await gpu_state(db, settings) if any(j.queue is Queue.GPU for j in jobs) else None
            events = [await describe(db, job, gpu) for job in jobs]
        for event in events:
            signature = _signature(event)
            if seen.get(event["job_id"]) != signature:
                seen[event["job_id"]] = signature
                counter += 1
                last_sent = time.monotonic()
                yield format_event(counter, "auftrag", event)
        finished = all(e["status"] in {s.value for s in queue.TERMINAL} for e in events)
        if until_finished and finished:
            return
        if time.monotonic() - started >= max_seconds:
            return
        if time.monotonic() - last_sent >= KEEPALIVE_SECONDS:
            last_sent = time.monotonic()
            yield ": wach\n\n"
        await asyncio.sleep(POLL_SECONDS)
