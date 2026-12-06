"""Arbeitsschleife eines Analyse-Workers.

Die Schleife holt Aufträge, lädt die Eingaben, meldet Herzschläge, ruft die
Analyse auf und liefert Ergebnis oder Fehler. Meldet die Anwendung einen Abbruch,
wird die Analyse beendet und nichts geliefert.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
import time
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Literal

import httpx

from feldblick_protokoll.client import ProtocolError, WorkerClient
from feldblick_protokoll.messages import ClaimedJob, ErrorClass, Failure, ResultEnvelope

log = logging.getLogger("feldblick.worker")

Outcome = Literal["geliefert", "abgebrochen", "verworfen", "fehler"]


class AnalysisError(Exception):
    """Erwarteter Fehler einer Analyse mit Fehlerklasse für die Anwendung."""

    def __init__(
        self, message: str, error_class: ErrorClass = "intern", *, retryable: bool = True
    ) -> None:
        super().__init__(message)
        self.error_class: ErrorClass = error_class
        self.retryable = retryable


class JobCancelledError(Exception):
    """Die Anwendung hat den Auftrag abgebrochen."""


class JobControl:
    """Fortschritt melden und Abbruch erkennen."""

    def __init__(self) -> None:
        self.cancelled = asyncio.Event()
        self.progress: float | None = None

    def report(self, progress: float) -> None:
        self.progress = min(max(progress, 0.0), 1.0)

    def raise_if_cancelled(self) -> None:
        if self.cancelled.is_set():
            raise JobCancelledError()


AnalysisOutput = tuple[ResultEnvelope, Mapping[str, Path | bytes]]
Analysis = Callable[[ClaimedJob, dict[str, Path], JobControl], Awaitable[AnalysisOutput]]


async def _call(
    analyse: Analysis, job: ClaimedJob, inputs: dict[str, Path], control: JobControl
) -> AnalysisOutput:
    return await analyse(job, inputs, control)


async def _heartbeats(client: WorkerClient, job: ClaimedJob, control: JobControl) -> None:
    while not control.cancelled.is_set():
        await asyncio.sleep(job.heartbeat_seconds)
        try:
            reply = await client.heartbeat(job.job_id, control.progress)
        except ProtocolError as exc:
            if exc.status in (404, 409):
                control.cancelled.set()
                return
            continue
        except httpx.HTTPError:
            continue
        if reply.cancel:
            control.cancelled.set()
            return


async def process(
    client: WorkerClient, job: ClaimedJob, analyse: Analysis, workdir: Path
) -> Outcome:
    """Bearbeitet einen abgeholten Auftrag vollständig."""
    folder = workdir / job.job_id
    folder.mkdir(parents=True, exist_ok=True)
    control = JobControl()
    beat = asyncio.create_task(_heartbeats(client, job, control))
    try:
        inputs = {item.name: await client.download(item, folder) for item in job.inputs}
        work = asyncio.create_task(_call(analyse, job, inputs, control))
        stop = asyncio.create_task(control.cancelled.wait())
        await asyncio.wait({work, stop}, return_when=asyncio.FIRST_COMPLETED)
        stop.cancel()
        if not work.done():
            work.cancel()
            with contextlib.suppress(BaseException):
                await work
            return "abgebrochen"
        envelope, files = work.result()
        await client.submit(job.job_id, envelope, files)
        return "geliefert"
    except JobCancelledError:
        return "abgebrochen"
    except ProtocolError as exc:
        log.warning("ergebnis_verworfen", extra={"code": exc.code, "status": exc.status})
        return "verworfen"
    except AnalysisError as exc:
        await _report(client, job, exc.error_class, str(exc), exc.retryable)
        return "fehler"
    except Exception as exc:
        await _report(client, job, "intern", type(exc).__name__, True)
        return "fehler"
    finally:
        beat.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await beat
        shutil.rmtree(folder, ignore_errors=True)


async def _report(
    client: WorkerClient, job: ClaimedJob, error_class: ErrorClass, message: str, retryable: bool
) -> None:
    failure = Failure(
        worker_id=client.worker_id,
        error_class=error_class,
        message=message[:500],
        retryable=retryable,
    )
    with contextlib.suppress(ProtocolError, httpx.HTTPError):
        await client.fail(job.job_id, failure)


async def run(
    client: WorkerClient,
    analyse: Analysis,
    workdir: Path,
    *,
    stop: asyncio.Event | None = None,
    wait_seconds: float = 20,
    idle_exit_seconds: float | None = None,
    max_jobs: int | None = None,
) -> int:
    """Holt Aufträge, bis `stop` gesetzt ist, `max_jobs` erreicht ist oder Leerlauf eintritt.

    Bei Leerlauf meldet der Worker sich bei der Anwendung ab. Liefert die Zahl der
    bearbeiteten Aufträge."""
    stop = stop or asyncio.Event()
    count = 0
    idle_since = time.monotonic()
    pause = 1.0
    while not stop.is_set():
        try:
            job = await client.claim(wait_seconds)
        except (ProtocolError, httpx.HTTPError) as exc:
            if isinstance(exc, ProtocolError) and exc.status in (401, 403):
                raise
            await asyncio.sleep(pause)
            pause = min(pause * 2, 60)
            continue
        pause = 1.0
        if job is None:
            idle = time.monotonic() - idle_since
            if idle_exit_seconds is not None and idle >= idle_exit_seconds:
                with contextlib.suppress(ProtocolError, httpx.HTTPError):
                    await client.report_idle(idle)
                break
            if wait_seconds == 0:
                await asyncio.sleep(0.2)
            continue
        await process(client, job, analyse, workdir)
        count += 1
        idle_since = time.monotonic()
        if max_jobs is not None and count >= max_jobs:
            break
    return count
