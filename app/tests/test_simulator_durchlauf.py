"""Der Simulator arbeitet über das Worker-Protokoll gegen die Anwendung."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select, text

from analyse_simulator.scenarios import SimulatedCrashError
from analyse_simulator.worker import Simulator
from feldblick.db import session as db_session
from feldblick.db.models import Job, JobStatus
from feldblick.jobs import queue
from feldblick_protokoll.loop import run

from .worker_hilfen import Anlage, foto_hochladen, zustand


@pytest.mark.db
async def test_simulator_bearbeitet_hochgeladenes_foto(anlage: Anlage, tmp_path: Path) -> None:
    await foto_hochladen(anlage)
    worker = anlage.worker("sim-1")
    simulator = Simulator("sim-1", tmp_path)
    bearbeitet = await run(worker, simulator.analyse, tmp_path, wait_seconds=0, max_jobs=1)
    assert bearbeitet == 1
    async with db_session.session_scope() as db:
        job = await db.scalar(select(Job).where(Job.kind == "capture_kind"))
    assert job is not None
    assert job.status is JobStatus.SUCCEEDED
    assert job.model_versions == {"feldblick-simulator": "sim-1"}
    assert set(job.result["payload"]["scores"]) == {
        "CLOSEUP",
        "TOPDOWN",
        "OBLIQUE",
        "LANDSCAPE",
        "AERIAL",
    }


@pytest.mark.db
async def test_absturz_fuehrt_ueber_den_lease_zur_neuvergabe(
    anlage: Anlage, tmp_path: Path
) -> None:
    await foto_hochladen(anlage)
    async with db_session.session_scope() as db:
        await db.execute(text('UPDATE job SET params = \'{"scenario": "abbruch"}\''))
    abstuerzender = Simulator("sim-a", tmp_path)
    with pytest.raises(SimulatedCrashError):
        await run(anlage.worker("sim-a"), abstuerzender.analyse, tmp_path, wait_seconds=0)
    async with db_session.session_scope() as db:
        job = await db.scalar(select(Job))
        assert job is not None
        assert job.status is JobStatus.RUNNING
        await db.execute(
            text("UPDATE job SET lease_until = now() - interval '1 second', params = '{}'")
        )
    zweiter = Simulator("sim-b", tmp_path)
    assert await run(anlage.worker("sim-b"), zweiter.analyse, tmp_path, max_jobs=1) == 1
    fertig = await zustand(job.id)
    assert fertig.status is JobStatus.SUCCEEDED
    assert fertig.attempts == 2
    assert fertig.worker_id == "sim-b"
    assert queue.LEASE_SECONDS == 120
