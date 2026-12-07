"""App-Worker für leichte Aufgaben direkt an der Datenbank.

Er bearbeitet die Warteschlange `APP` (Export, Import, Validierung, Kontext und
Zusammenfassung), gibt Aufträge mit abgelaufenem Lease frei und ruft regelmäßige
Aufgaben wie die GPU-Steuerung auf. Start mit `python -m feldblick.worker`.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import socket
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.db.models import Job, JobStatus, Queue
from feldblick.errors import AppError, LeaseLostError
from feldblick.jobs import queue
from feldblick.logs import get_logger

log = get_logger("feldblick.worker")

AppTask = Callable[[AsyncSession, Settings, Job], Awaitable[dict[str, Any]]]
Tick = Callable[[Settings], Awaitable[None]]

APP_TASKS: dict[str, AppTask] = {}
TICKS: dict[str, Tick] = {}
IDLE_SECONDS = 1.0


def app_task(kind: str) -> Callable[[AppTask], AppTask]:
    """Trägt eine Aufgabe der Warteschlange APP ein."""

    def register(task: AppTask) -> AppTask:
        APP_TASKS[kind] = task
        return task

    return register


def default_worker_id() -> str:
    return f"app:{socket.gethostname()}:{os.getpid()}"


class _CancelledError(Exception):
    """Der Auftrag wurde während der Bearbeitung abgebrochen. Änderungen werden verworfen."""


class Deferred(Exception):  # noqa: N818
    """Die Aufgabe darf gerade nicht laufen und kommt später ohne gezählten Versuch wieder."""

    def __init__(self, seconds: float, reason: str) -> None:
        super().__init__(reason)
        self.seconds = seconds
        self.reason = reason


async def _keep_alive(job_id: Any, worker_id: str, cancelled: asyncio.Event) -> None:
    while True:
        await asyncio.sleep(queue.HEARTBEAT_SECONDS)
        try:
            async with db_session.session_scope() as db:
                if await queue.heartbeat(db, job_id, worker_id, None):
                    cancelled.set()
                    return
        except LeaseLostError:
            cancelled.set()
            return


async def run_one(settings: Settings, worker_id: str | None = None) -> bool:
    """Bearbeitet höchstens einen Auftrag. Liefert True, wenn einer anstand."""
    worker_id = worker_id or default_worker_id()
    if not APP_TASKS:
        return False
    async with db_session.session_scope() as db:
        job = await queue.claim(db, queues=[Queue.APP], kinds=list(APP_TASKS), worker_id=worker_id)
        if job is None:
            return False
        job_id, kind = job.id, job.kind
    cancelled = asyncio.Event()
    beat = asyncio.create_task(_keep_alive(job_id, worker_id, cancelled))
    try:
        async with db_session.session_scope() as db:
            current = await db.get(Job, job_id)
            assert current is not None
            result = await APP_TASKS[kind](db, settings, current)
            locked = await queue.lock(db, job_id)
            if locked.status is not JobStatus.RUNNING or locked.worker_id != worker_id:
                raise _CancelledError()
            locked.status = JobStatus.SUCCEEDED
            locked.finished_at = await queue.db_now(db)
            locked.lease_until = None
            locked.progress = 1.0
            locked.result = result
            await db.flush()
            from feldblick.analysis import chain

            await chain.after_success(db, locked)
    except _CancelledError:
        log.info("auftrag_verworfen", extra={"job_id": str(job_id)})
    except Deferred as exc:
        log.info("auftrag_zurueckgestellt", extra={"job_id": str(job_id), "grund": exc.reason})
        with contextlib.suppress(LeaseLostError):
            async with db_session.session_scope() as db:
                await queue.postpone(db, job_id, worker_id, seconds=exc.seconds, reason=exc.reason)
    except Exception as exc:
        error_class = exc.error_class if isinstance(exc, AppError) else "intern"
        retryable = not isinstance(exc, AppError) or exc.status >= 500
        message = exc.code if isinstance(exc, AppError) else type(exc).__name__
        log.warning("auftrag_fehler", extra={"job_id": str(job_id), "error_class": error_class})
        with contextlib.suppress(LeaseLostError):
            async with db_session.session_scope() as db:
                await queue.fail(
                    db,
                    job_id,
                    worker_id,
                    error_class=error_class,
                    message=message,
                    retryable=retryable,
                )
    finally:
        beat.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await beat
    return True


async def tick(settings: Settings) -> None:
    """Regelmäßige Aufgaben: abgelaufene Leases freigeben und eingetragene Steuerungen."""
    async with db_session.session_scope() as db:
        freed = await queue.reap_expired(db)
    if freed:
        log.info("lease_abgelaufen", extra={"anzahl": freed})
    for name, step in TICKS.items():
        try:
            await step(settings)
        except Exception as exc:
            log.warning("takt_fehler", extra={"takt": name, "fehler": type(exc).__name__})


async def run(settings: Settings, stop: asyncio.Event, worker_id: str | None = None) -> None:
    worker_id = worker_id or default_worker_id()
    log.info("worker_start", extra={"worker_id": worker_id, "aufgaben": sorted(APP_TASKS)})
    while not stop.is_set():
        await tick(settings)
        busy = await run_one(settings, worker_id)
        if not busy:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=IDLE_SECONDS)
    log.info("worker_ende", extra={"worker_id": worker_id})


async def _gpu_tick(settings: Settings) -> None:
    from feldblick.gpu.ticker import ticker

    await ticker(settings)


async def _retention_tick(settings: Settings) -> None:
    from feldblick import retention

    await retention.tick(settings)


async def _validation_tick(settings: Settings) -> None:
    from feldblick.validation.run import validation_tick

    await validation_tick(settings)


async def _alert_tick(settings: Settings) -> None:
    from feldblick.monitoring.alerts import alert_tick

    await alert_tick(settings)


async def _retest_tick(settings: Settings) -> None:
    from feldblick.validation.retest import retest_tick

    await retest_tick(settings)


def _register_ticks() -> None:
    """Die Takte laden ihre Module erst beim Aufruf. So darf jedes dieser Module den Worker
    importieren, ohne dass ein Importkreis entsteht."""
    TICKS.setdefault("gpu", _gpu_tick)
    TICKS.setdefault("aufbewahrung", _retention_tick)
    TICKS.setdefault("validierung", _validation_tick)
    TICKS.setdefault("nachtest", _retest_tick)
    TICKS.setdefault("ueberwachung", _alert_tick)


def _register_tasks() -> None:
    import feldblick.analysis.composition
    import feldblick.analysis.habitat
    import feldblick.analysis.prior
    import feldblick.export.run
    import feldblick.reports.index
    import feldblick.summary.generate
    import feldblick.taxa.info
    import feldblick.validation.run
    import feldblick.webhooks  # noqa: F401


_register_ticks()
_register_tasks()
