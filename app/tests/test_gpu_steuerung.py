"""GPU-Steuerung mit dem Simulator-Anbieter und einer gestellten Uhr."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from feldblick.config import Settings, hash_token
from feldblick.db import session as db_session
from feldblick.db.models import GpuSession, GpuState, Job, JobStatus, Queue, Role, Worker
from feldblick.errors import GpuProviderError
from feldblick.gpu import controller
from feldblick.gpu.providers import InstanceState, SimulatorProvider
from feldblick.jobs import queue
from feldblick_protokoll.loop import AnalysisOutput, run

from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage, auftraege, ergebnis, zustand


class Uhr:
    """Gestellte Uhr, die nur auf Anweisung weiterläuft."""

    def __init__(self, start: datetime) -> None:
        self.jetzt = start

    def __call__(self) -> datetime:
        return self.jetzt

    def weiter(self, **dauer: float) -> datetime:
        self.jetzt += timedelta(**dauer)
        return self.jetzt


async def db_jetzt() -> datetime:
    async with db_session.session_scope() as db:
        return await queue.db_now(db)


@pytest.fixture(autouse=True)
def _simulator_leeren(db: None) -> None:
    """Alle Tests dieser Datei brauchen die Datenbank und einen leeren Simulator."""
    SimulatorProvider.reset()


async def _anlage(tmp_path: Path, **werte: str) -> Anlage:
    grundwerte = {
        "DATA_DIR": str(tmp_path / "daten"),
        "WORKER_TOKENS": hash_token(TOKEN),
        "GPU_PROVIDER": "simulator",
        "GPU_SIMULATOR_START_SECONDS": "30",
        "GPU_PRICE_EUR_HOUR": "1.2",
        "GPU_BUDGET_EUR_MONTH": "30",
        "GPU_IDLE_MINUTES": "10",
    }
    settings = einstellungen(**(grundwerte | werte))
    app = baue_app(settings)
    person = await konto(f"gpu-{uuid.uuid4().hex[:8]}@example.org", list(Role))
    eigenes = await projekt("GPU", [person])
    kopf = await sitzung(app, person)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings, kopf, eigenes.id, transport)


async def takt(settings: Settings, anbieter: Any, uhr: Uhr) -> str:
    async with db_session.session_scope() as db:
        return await controller.tick(db, settings, anbieter, uhr())


async def sitzungen() -> list[GpuSession]:
    async with db_session.session_scope() as db:
        return list((await db.scalars(select(GpuSession).order_by(GpuSession.requested_at))).all())


async def gpu_auftraege(anlage: Anlage, anzahl: int) -> list[uuid.UUID]:
    return await auftraege(anlage, anzahl, queue=Queue.GPU)


@pytest.mark.db
async def test_start_bei_bedarf_abarbeitung_leerlauf_und_kosten(tmp_path: Path) -> None:
    anlage = await _anlage(tmp_path)
    uhr = Uhr(await db_jetzt())
    anbieter = SimulatorProvider(30, clock=uhr)
    assert await takt(anlage.settings, anbieter, uhr) == "kein_bedarf"

    ids = await gpu_auftraege(anlage, 3)
    assert await takt(anlage.settings, anbieter, uhr) == "gestartet"
    assert await takt(anlage.settings, anbieter, uhr) == "startet"
    assert SimulatorProvider.starts == {"sim-gpu": 1}
    async with client_fuer(anlage.app) as client:
        info = (await client.get(f"/api/v1/jobs/{ids[0]}", headers=anlage.kopf)).json()
    assert info["phase"] == "gpu_startet"
    assert info["gpu"]["state"] == "STARTING"

    uhr.weiter(seconds=31)
    assert await takt(anlage.settings, anbieter, uhr) == "bereit"
    (sitzung_,) = await sitzungen()
    assert sitzung_.state is GpuState.READY
    assert sitzung_.ready_at is not None
    assert (sitzung_.ready_at - sitzung_.requested_at).total_seconds() == pytest.approx(31)

    gpu = anlage.worker("gpu-1", queues=("GPU",))
    for sekunden in (10.0, 20.0, 30.0):
        job = await gpu.claim()
        assert job is not None
        await gpu.submit(job.job_id, ergebnis("gpu-1", gpu_seconds=sekunden), {})
        uhr.weiter(seconds=20)
        assert await takt(anlage.settings, anbieter, uhr) in {"arbeitet", "wartet_auf_leerlauf"}
    assert {(await zustand(i)).status for i in ids} == {JobStatus.SUCCEEDED}

    uhr.weiter(minutes=5)
    assert await takt(anlage.settings, anbieter, uhr) == "wartet_auf_leerlauf"
    uhr.weiter(minutes=7)
    assert await takt(anlage.settings, anbieter, uhr) == "leerlauf"
    assert await anbieter.state() is InstanceState.STOPPED
    assert await takt(anlage.settings, anbieter, uhr) == "gestoppt"

    (sitzung_,) = await sitzungen()
    assert sitzung_.state is GpuState.STOPPED
    assert sitzung_.stop_reason == "leerlauf"
    assert sitzung_.stopped_at is not None
    stunden = (sitzung_.stopped_at - sitzung_.requested_at).total_seconds() / 3600
    assert sitzung_.cost_eur == pytest.approx(stunden * 1.2, abs=1e-3)
    kosten = [(await zustand(i)).cost_eur for i in ids]
    assert sum(kosten) == pytest.approx(sitzung_.cost_eur, abs=1e-4)
    assert kosten[1] == pytest.approx(2 * kosten[0], rel=1e-3)
    assert kosten[2] == pytest.approx(3 * kosten[0], rel=1e-3)
    assert await takt(anlage.settings, anbieter, uhr) == "kein_bedarf"
    assert SimulatorProvider.starts == {"sim-gpu": 1}


@pytest.mark.db
async def test_worker_meldet_leerlauf_und_faehrt_herunter(tmp_path: Path) -> None:
    anlage = await _anlage(tmp_path)
    uhr = Uhr(await db_jetzt())
    anbieter = SimulatorProvider(30, clock=uhr)
    (job_id,) = await gpu_auftraege(anlage, 1)
    assert await takt(anlage.settings, anbieter, uhr) == "gestartet"
    uhr.weiter(seconds=40)
    assert await takt(anlage.settings, anbieter, uhr) == "bereit"

    async def analyse(*_args: Any) -> AnalysisOutput:
        return ergebnis("gpu-1", gpu_seconds=5.0), {}

    gpu = anlage.worker("gpu-1", queues=("GPU",))
    bearbeitet = await run(gpu, analyse, tmp_path, wait_seconds=0, idle_exit_seconds=0.3)
    assert bearbeitet == 1
    assert (await zustand(job_id)).status is JobStatus.SUCCEEDED
    async with db_session.session_scope() as db:
        eintrag = await db.get(Worker, "gpu-1")
        assert eintrag is not None
        assert eintrag.idle_reported_at is not None
    uhr.weiter(seconds=5)
    assert await takt(anlage.settings, anbieter, uhr) == "leerlauf_gemeldet"
    assert await takt(anlage.settings, anbieter, uhr) == "gestoppt"

    # Fährt der Worker die Instanz selbst herunter, schließt die Steuerung die Sitzung ab.
    await gpu_auftraege(anlage, 1)
    uhr.weiter(minutes=6)
    assert await takt(anlage.settings, anbieter, uhr) == "gestartet"
    uhr.weiter(seconds=40)
    assert await takt(anlage.settings, anbieter, uhr) == "bereit"
    anbieter.shutdown_from_inside()
    assert await takt(anlage.settings, anbieter, uhr) == "gestoppt"
    gruende = [s.stop_reason for s in await sitzungen()]
    assert gruende == ["leerlauf_gemeldet", "instanz_gestoppt"]


@pytest.mark.db
async def test_budgetsperre_und_cpu_laeuft_weiter(tmp_path: Path) -> None:
    anlage = await _anlage(tmp_path, GPU_PRICE_EUR_HOUR="2.0", GPU_BUDGET_EUR_MONTH="1.0")
    uhr = Uhr(await db_jetzt())
    anbieter = SimulatorProvider(30, clock=uhr)
    async with db_session.session_scope() as db:
        db.add(
            GpuSession(
                provider="simulator",
                instance="sim-gpu",
                state=GpuState.STOPPED,
                reason="bedarf",
                requested_at=controller.month_start(uhr()) + timedelta(minutes=1),
                stopped_at=controller.month_start(uhr()) + timedelta(minutes=28),
                stop_reason="leerlauf",
                price_eur_hour=2.0,
                cost_eur=0.9,
            )
        )
    (gpu_job,) = await gpu_auftraege(anlage, 1)
    (cpu_job,) = await auftraege(anlage, 1)
    assert await takt(anlage.settings, anbieter, uhr) == "budget_gesperrt"
    assert SimulatorProvider.starts == {}

    async with client_fuer(anlage.app) as client:
        info = (await client.get(f"/api/v1/jobs/{gpu_job}", headers=anlage.kopf)).json()
        assert info["phase"] == "wartend"
        assert info["gpu"]["hint"]["code"] == "gpu_budget"
        assert "Monatsbudget" in info["gpu"]["hint"]["de"]
        betrieb = (await client.get("/api/v1/operations/gpu", headers=anlage.kopf)).json()
        assert betrieb["budget"]["level"] == "warnung"
        assert betrieb["budget"]["spent_eur"] == pytest.approx(0.9)
        assert betrieb["hint"]["code"] == "gpu_budget"
        manuell = await client.post("/api/v1/operations/gpu/start", headers=anlage.kopf)
        assert manuell.status_code == 409
        assert manuell.json()["error"]["code"] == "gpu_budget"

    cpu = anlage.worker("cpu-1")
    job = await cpu.claim()
    assert job is not None
    assert job.job_id == str(cpu_job)
    await cpu.submit(job.job_id, ergebnis("cpu-1"), {})
    assert (await zustand(cpu_job)).status is JobStatus.SUCCEEDED
    assert (await zustand(gpu_job)).status is JobStatus.QUEUED


@pytest.mark.db
async def test_budget_waehrend_der_sitzung_erreicht(tmp_path: Path) -> None:
    anlage = await _anlage(tmp_path, GPU_PRICE_EUR_HOUR="6.0", GPU_BUDGET_EUR_MONTH="3.0")
    uhr = Uhr(await db_jetzt())
    anbieter = SimulatorProvider(30, clock=uhr)
    await gpu_auftraege(anlage, 1)
    assert await takt(anlage.settings, anbieter, uhr) == "gestartet"
    uhr.weiter(seconds=40)
    assert await takt(anlage.settings, anbieter, uhr) == "bereit"
    async with db_session.session_scope() as db:
        db.add(Worker(id="gpu-1", queues=["GPU"], last_seen_at=uhr.weiter(minutes=10)))
    async with client_fuer(anlage.app) as client:
        betrieb = (await client.get("/api/v1/operations/gpu", headers=anlage.kopf)).json()
    assert betrieb["active"]["state"] == "READY"
    uhr.weiter(minutes=20)
    async with db_session.session_scope() as db:
        eintrag = await db.get(Worker, "gpu-1")
        assert eintrag is not None
        eintrag.last_seen_at = uhr()
    assert await takt(anlage.settings, anbieter, uhr) == "budget_erreicht"
    assert await takt(anlage.settings, anbieter, uhr) == "gestoppt"
    (sitzung_,) = await sitzungen()
    assert sitzung_.stop_reason == "budget"
    # Gestoppt im ersten Takt nach Erreichen des Budgets, die Überschreitung bleibt klein.
    assert 3.0 <= sitzung_.cost_eur < 3.1


@pytest.mark.db
async def test_sitzung_ueber_den_monatswechsel_zaehlt_in_beiden_monaten(tmp_path: Path) -> None:
    """31. Januar 23:30 bis 1. Februar 00:30 in Berlin zu 2 Euro je Stunde: je 1 Euro."""
    anlage = await _anlage(tmp_path, GPU_PRICE_EUR_HOUR="2.0", GPU_BUDGET_EUR_MONTH="1.3")
    berlin = ZoneInfo("Europe/Berlin")
    beginn = datetime(2026, 1, 31, 23, 30, tzinfo=berlin)
    ende = datetime(2026, 2, 1, 0, 30, tzinfo=berlin)
    async with db_session.session_scope() as db:
        eintrag = GpuSession(
            provider="simulator",
            instance="sim-gpu",
            state=GpuState.READY,
            reason="bedarf",
            requested_at=beginn,
            ready_at=beginn + timedelta(seconds=30),
            # Der Stundenpreis der Sitzung gilt, auch wenn die Einstellung sich ändert.
            price_eur_hour=2.0,
        )
        db.add(eintrag)
    sitzung_id = eintrag.id
    andere = einstellungen(
        DATA_DIR=str(tmp_path / "daten"), GPU_PROVIDER="simulator", GPU_PRICE_EUR_HOUR="5.0"
    )

    async def ausgegeben(jetzt: datetime) -> float:
        async with db_session.session_scope() as db:
            return (await controller.budget(db, andere, jetzt)).spent_eur

    januar = await ausgegeben(datetime(2026, 1, 31, 23, 59, 59, tzinfo=berlin))
    assert januar == pytest.approx(1.0, abs=1e-3)
    assert await ausgegeben(ende) == pytest.approx(1.0)
    assert await ausgegeben(datetime(2026, 2, 1, 0, 15, tzinfo=berlin)) == pytest.approx(0.5)

    # Startfreigabe und Prüfung im Betrieb sehen denselben Februar.
    uhr = Uhr(ende.astimezone(UTC))
    anbieter = SimulatorProvider(30, clock=uhr)
    async with db_session.session_scope() as db:
        assert not (await controller.budget(db, anlage.settings, ende)).allows_start(10)
    sparsam = einstellungen(
        DATA_DIR=str(tmp_path / "daten"),
        GPU_PROVIDER="simulator",
        GPU_PRICE_EUR_HOUR="2.0",
        GPU_BUDGET_EUR_MONTH="0.9",
    )
    assert await takt(sparsam, anbieter, uhr) == "budget_erreicht"

    async with db_session.session_scope() as db:
        gestoppt = await db.get(GpuSession, sitzung_id)
        assert gestoppt is not None
        gestoppt.state = GpuState.STOPPED
        gestoppt.stopped_at = ende
        gestoppt.cost_eur = controller.session_cost(gestoppt, ende)
    assert await ausgegeben(ende) == pytest.approx(1.0)
    assert await ausgegeben(datetime(2026, 2, 20, tzinfo=berlin)) == pytest.approx(1.0)
    assert await ausgegeben(datetime(2026, 3, 1, 0, 30, tzinfo=berlin)) == 0.0

    async with client_fuer(anlage.app) as client:
        kosten = (await client.get("/api/v1/operations/gpu/costs", headers=anlage.kopf)).json()
    monate = {m["month"]: m for m in kosten["months"]}
    assert monate["2026-01"]["cost_eur"] == pytest.approx(1.0)
    assert monate["2026-02"]["cost_eur"] == pytest.approx(1.0)
    assert monate["2026-01"]["hours"] == pytest.approx(0.5)
    assert monate["2026-02"]["hours"] == pytest.approx(0.5)
    assert monate["2026-01"]["sessions"] == monate["2026-02"]["sessions"] == 1


@pytest.mark.db
async def test_haengende_instanz_ohne_start_und_ohne_herzschlag(tmp_path: Path) -> None:
    anlage = await _anlage(tmp_path, GPU_HEARTBEAT_TIMEOUT_MINUTES="15")
    uhr = Uhr(await db_jetzt())

    # Die Instanz wird nie bereit.
    klemmt = SimulatorProvider(100_000, clock=uhr)
    await gpu_auftraege(anlage, 1)
    assert await takt(anlage.settings, klemmt, uhr) == "gestartet"
    uhr.weiter(minutes=14)
    assert await takt(anlage.settings, klemmt, uhr) == "startet"
    uhr.weiter(minutes=2)
    assert await takt(anlage.settings, klemmt, uhr) == "start_zeitueberschreitung"
    assert await takt(anlage.settings, klemmt, uhr) == "gestoppt"

    # Die Instanz läuft, aber kein Worker meldet sich.
    uhr.weiter(minutes=1)
    anbieter = SimulatorProvider(30, clock=uhr)
    assert await takt(anlage.settings, anbieter, uhr) == "gestartet"
    uhr.weiter(seconds=40)
    assert await takt(anlage.settings, anbieter, uhr) == "bereit"
    uhr.weiter(minutes=14)
    assert await takt(anlage.settings, anbieter, uhr) == "arbeitet"
    uhr.weiter(minutes=2)
    assert await takt(anlage.settings, anbieter, uhr) == "kein_herzschlag"
    assert await takt(anlage.settings, anbieter, uhr) == "gestoppt"
    gruende = [s.stop_reason for s in await sitzungen()]
    assert gruende == ["start_zeitueberschreitung", "kein_herzschlag"]


@pytest.mark.db
async def test_hoechstlaufzeit_trotz_bedarf(tmp_path: Path) -> None:
    anlage = await _anlage(tmp_path, GPU_MAX_SESSION_MINUTES="60")
    uhr = Uhr(await db_jetzt())
    anbieter = SimulatorProvider(30, clock=uhr)
    await gpu_auftraege(anlage, 2)
    assert await takt(anlage.settings, anbieter, uhr) == "gestartet"
    uhr.weiter(seconds=40)
    assert await takt(anlage.settings, anbieter, uhr) == "bereit"
    async with db_session.session_scope() as db:
        db.add(Worker(id="gpu-1", queues=["GPU"], last_seen_at=uhr()))
    for _ in range(5):
        uhr.weiter(minutes=10)
        async with db_session.session_scope() as db:
            await db.execute(
                text("UPDATE worker SET last_seen_at = :t WHERE id = 'gpu-1'"), {"t": uhr()}
            )
        assert await takt(anlage.settings, anbieter, uhr) == "arbeitet"
    uhr.weiter(minutes=10)
    assert await takt(anlage.settings, anbieter, uhr) == "hoechstlaufzeit"


@pytest.mark.db
async def test_gleichzeitige_takte_und_starts_ohne_doppelstart(tmp_path: Path) -> None:
    anlage = await _anlage(tmp_path)
    uhr = Uhr(await db_jetzt())
    anbieter = SimulatorProvider(30, clock=uhr)
    await gpu_auftraege(anlage, 10)
    entscheidungen = await asyncio.gather(
        *[takt(anlage.settings, anbieter, uhr) for _ in range(12)]
    )
    assert entscheidungen.count("gestartet") == 1
    assert set(entscheidungen) <= {"gestartet", "gesperrt", "startet"}
    assert SimulatorProvider.starts == {"sim-gpu": 1}

    # Manueller Start neben laufendem Start: der eindeutige Index lässt keinen zweiten zu.
    async def manuell() -> GpuSession | None:
        async with db_session.session_scope() as db:
            return await controller.start_session(
                db, anlage.settings, anbieter, uhr(), reason="manuell"
            )

    assert await asyncio.gather(manuell(), manuell()) == [None, None]
    async with db_session.session_scope() as db:
        aktiv = await db.scalar(
            select(func.count())
            .select_from(GpuSession)
            .where(GpuSession.state.in_(controller.ACTIVE))
        )
    assert aktiv == 1
    with pytest.raises(IntegrityError):
        async with db_session.session_scope() as db:
            db.add(
                GpuSession(
                    provider="simulator",
                    instance="sim-gpu",
                    state=GpuState.READY,
                    reason="test",
                    requested_at=uhr(),
                    price_eur_hour=0,
                )
            )
    assert SimulatorProvider.starts == {"sim-gpu": 1}


class Ausfall(SimulatorProvider):
    """Anbieter, dessen Start mit einem Fehler der Schnittstelle scheitert."""

    fehler = True

    async def start(self) -> None:
        if self.fehler:
            raise GpuProviderError("simulator_kapazitaet")
        await super().start()


@pytest.mark.db
async def test_fehlgeschlagener_start_mit_pause_und_hinweis(tmp_path: Path) -> None:
    anlage = await _anlage(tmp_path)
    uhr = Uhr(await db_jetzt())
    anbieter = Ausfall(30, clock=uhr)
    (job_id,) = await gpu_auftraege(anlage, 1)
    assert await takt(anlage.settings, anbieter, uhr) == "start_fehlgeschlagen"
    (sitzung_,) = await sitzungen()
    assert sitzung_.state is GpuState.FAILED
    assert sitzung_.stop_reason == "start_fehlgeschlagen:simulator_kapazitaet"
    uhr.weiter(minutes=2)
    assert await takt(anlage.settings, anbieter, uhr) == "pause_nach_fehler"
    async with client_fuer(anlage.app) as client:
        info = (await client.get(f"/api/v1/jobs/{job_id}", headers=anlage.kopf)).json()
    assert info["gpu"]["hint"]["code"] == "gpu_fehler"
    anbieter.fehler = False
    uhr.weiter(minutes=4)
    assert await takt(anlage.settings, anbieter, uhr) == "gestartet"


@pytest.mark.db
async def test_betrieb_manuell_starten_und_stoppen(tmp_path: Path) -> None:
    anlage = await _anlage(tmp_path, GPU_SIMULATOR_START_SECONDS="0")
    async with client_fuer(anlage.app) as client:
        leer = (await client.get("/api/v1/operations/gpu", headers=anlage.kopf)).json()
        assert leer["provider"] == "simulator"
        assert leer["active"] is None
        assert leer["budget"]["level"] == "ok"
        gestartet = await client.post("/api/v1/operations/gpu/start", headers=anlage.kopf)
        assert gestartet.status_code == 200
        assert gestartet.json()["active"]["state"] == "STARTING"
        assert gestartet.json()["active"]["reason"] == "manuell"
        gestoppt = await client.post("/api/v1/operations/gpu/stop", headers=anlage.kopf)
        assert gestoppt.json()["active"]["state"] == "STOPPING"
        assert gestoppt.json()["active"]["stop_reason"] == "manuell"
    async with db_session.session_scope() as db:
        aktionen = (
            await db.scalars(
                text("SELECT action FROM audit_event WHERE action LIKE 'gpu.%' ORDER BY id")
            )
        ).all()
    assert list(aktionen) == ["gpu.starten", "gpu.stoppen"]

    ohne = baue_app(einstellungen(DATA_DIR=str(tmp_path / "ohne")))
    kopf = await sitzung(ohne, await konto("betrieb@example.org", list(Role)))
    async with client_fuer(ohne) as client:
        antwort = await client.post("/api/v1/operations/gpu/start", headers=kopf)
        assert antwort.status_code == 409
        assert antwort.json()["error"]["code"] == "gpu_dauerbetrieb"
        zustand_ = (await client.get("/api/v1/operations/gpu", headers=kopf)).json()
        assert zustand_["controlled"] is False


@pytest.mark.db
async def test_ohne_steuerung_hinweis_ohne_gpu_worker(tmp_path: Path) -> None:
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings)
    person = await konto("dauer@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Dauerbetrieb", [person])
    kopf = await sitzung(app, person)
    anlage = Anlage(
        app, settings, kopf, eigenes.id, httpx.ASGITransport(app=app, raise_app_exceptions=False)
    )
    job_id, zweiter = await gpu_auftraege(anlage, 2)
    async with client_fuer(app) as client:
        info = (await client.get(f"/api/v1/jobs/{job_id}", headers=kopf)).json()
        assert info["gpu"]["hint"]["code"] == "gpu_kein_worker"
        # Ohne Anbieter gibt es keine GPU, die aus sein könnte. Der Auftrag wartet auf einen Worker.
        assert info["gpu"]["state"] == "ungesteuert"
        assert "GPU" not in info["gpu"]["hint"]["de"] + info["gpu"]["hint"]["en"]
        gpu = anlage.worker("gpu-dauer", queues=("GPU",))
        assert await gpu.claim() is not None
        info = (await client.get(f"/api/v1/jobs/{job_id}", headers=kopf)).json()
        assert info["gpu"] is None
        info = (await client.get(f"/api/v1/jobs/{zweiter}", headers=kopf)).json()
        assert info["gpu"] == {
            "state": "ungesteuert",
            "requested_at": None,
            "expected_ready_at": None,
            "hint": None,
        }
    async with db_session.session_scope() as db:
        assert await controller.tick(db, settings, controller_none()) == "dauerbetrieb"


def controller_none() -> Any:
    from feldblick.gpu.providers import NoProvider

    return NoProvider()


CPU_GERAET = "cpu AMD EPYC 7B13 (4 Threads, 16 GB)"
GPU_GERAET = "Tesla T4 (fp16)"


async def _anzeigen(anlage: Anlage) -> tuple[dict[str, Any], dict[str, Any], int]:
    """Anzeige im Kopf, Ansicht Betrieb und die Zelle GPU wartend der Warteschlangen."""
    async with client_fuer(anlage.app) as client:
        kopfzeile = (await client.get("/api/v1/interface/gpu", headers=anlage.kopf)).json()
        betrieb = (await client.get("/api/v1/operations/gpu", headers=anlage.kopf)).json()
        schlangen = (await client.get("/api/v1/operations/queues", headers=anlage.kopf)).json()
    zelle = sum(
        z["count"] for z in schlangen["counts"] if z["queue"] == "GPU" and z["status"] == "QUEUED"
    )
    return kopfzeile, betrieb, zelle


@pytest.mark.db
@pytest.mark.parametrize("wartend", [0, 27])
@pytest.mark.parametrize(
    ("anbieter", "worker", "betriebsart"),
    [
        ("none", [("analyse", ("CPU", "GPU"), CPU_GERAET)], "cpu"),
        (
            "none",
            [("analyse", ("CPU",), CPU_GERAET), ("analyse-gpu", ("GPU",), GPU_GERAET)],
            "dauerhaft",
        ),
        ("simulator", [], "bedarf"),
    ],
    ids=["ohne_gpu", "dauerhafte_gpu", "gpu_nach_bedarf"],
)
async def test_anzeige_nennt_die_betriebsart_und_dieselbe_zahl_wie_der_betrieb(
    tmp_path: Path,
    anbieter: str,
    worker: list[tuple[str, tuple[str, ...], str]],
    betriebsart: str,
    wartend: int,
) -> None:
    anlage = await _anlage(tmp_path, GPU_PROVIDER=anbieter)
    verbunden = [
        anlage.worker(kennung, queues=queues, device=geraet) for kennung, queues, geraet in worker
    ]
    for einer in verbunden:
        assert await einer.claim() is None
    rechnet = 0
    if wartend:
        await gpu_auftraege(anlage, wartend + len(verbunden[-1:]))
        for einer in verbunden[-1:]:
            assert await einer.claim() is not None
            rechnet = 1
    if anbieter == "simulator" and wartend:
        uhr = Uhr(await db_jetzt())
        assert await takt(anlage.settings, SimulatorProvider(30, clock=uhr), uhr) == "gestartet"

    kopfzeile, betrieb, zelle = await _anzeigen(anlage)

    assert kopfzeile["mode"] == betriebsart
    assert betrieb["mode"] == betriebsart
    assert kopfzeile["queued"] == wartend
    assert kopfzeile["running"] == rechnet
    assert betrieb["queue"]["gpu_queued"] == wartend
    assert betrieb["queue"]["gpu_running"] == rechnet
    assert zelle == wartend
    if anbieter == "none":
        assert kopfzeile["state"] == ("arbeitet" if rechnet else "ungesteuert")
        assert kopfzeile["hint"] is None
        assert betrieb["controlled"] is False
        assert [w["device"] for w in betrieb["workers"]] == [worker[-1][2]]
    else:
        assert kopfzeile["state"] == ("startet" if wartend else "aus")
        assert (kopfzeile["expected_ready_at"] is not None) == bool(wartend)
        assert betrieb["controlled"] is True


@pytest.mark.db
async def test_anzeige_ohne_verbundenen_worker(tmp_path: Path) -> None:
    anlage = await _anlage(tmp_path, GPU_PROVIDER="none", GPU_HEARTBEAT_TIMEOUT_MINUTES="15")
    await gpu_auftraege(anlage, 3)
    kopfzeile, betrieb, zelle = await _anzeigen(anlage)
    assert (kopfzeile["mode"], betrieb["mode"]) == ("kein_worker", "kein_worker")
    assert kopfzeile["state"] == "ungesteuert"
    assert kopfzeile["hint"]["code"] == "gpu_kein_worker"
    assert (kopfzeile["queued"], betrieb["queue"]["gpu_queued"], zelle) == (3, 3, 3)

    # Ein Worker, der nur die CPU-Warteschlange bedient, ändert daran nichts.
    assert await anlage.worker("analyse", queues=("CPU",), device=CPU_GERAET).claim() is None
    assert (await _anzeigen(anlage))[0]["mode"] == "kein_worker"

    # Ein Worker rechnet und verstummt dann. Sein Auftrag gilt nicht mehr als Arbeit der Analyse.
    still = anlage.worker("analyse-alt", queues=("CPU", "GPU"), device=CPU_GERAET)
    assert await still.claim() is not None
    assert (await _anzeigen(anlage))[0]["mode"] == "cpu"
    async with db_session.session_scope() as db:
        await db.execute(
            text("UPDATE worker SET last_seen_at = now() - interval '16 minutes' WHERE id = :id"),
            {"id": "analyse-alt"},
        )
    kopfzeile, betrieb, _ = await _anzeigen(anlage)
    assert (kopfzeile["mode"], betrieb["mode"]) == ("kein_worker", "kein_worker")
    assert kopfzeile["state"] == "ungesteuert"
    assert kopfzeile["running"] == 1
    assert betrieb["workers"] == []


@pytest.mark.parametrize(
    ("geraet", "erwartet"),
    [
        ("cpu", True),
        (CPU_GERAET, True),
        ("CPU Apple M3", True),
        (GPU_GERAET, False),
        ("NVIDIA L4 (fp16)", False),
        ("", False),
        (None, False),
    ],
)
def test_geraet_eines_workers_gilt_nur_mit_cpu_angabe_als_cpu(
    geraet: str | None, erwartet: bool
) -> None:
    assert controller.is_cpu_device(geraet) is erwartet


@pytest.mark.db
async def test_takt_im_app_worker(tmp_path: Path) -> None:
    from feldblick import worker
    from feldblick.gpu.ticker import GpuTicker

    assert "gpu" in worker.TICKS
    anlage = await _anlage(tmp_path, GPU_SIMULATOR_START_SECONDS="0")
    await gpu_auftraege(anlage, 1)
    ticker = GpuTicker()
    await ticker(anlage.settings)
    await ticker(anlage.settings)
    assert SimulatorProvider.starts == {"sim-gpu": 1}
    async with db_session.session_scope() as db:
        assert await db.scalar(select(func.count()).select_from(Job)) == 1
    (sitzung_,) = await sitzungen()
    assert sitzung_.state is GpuState.STARTING
