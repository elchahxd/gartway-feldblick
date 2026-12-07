"""Überwachung: Regeln mit gestellter Uhr, Benachrichtigung über einen aufzeichnenden
SMTP-Server und einen Webhook, Kennzahlen im Format von Prometheus."""

from __future__ import annotations

import asyncio
import email
import email.policy
import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import Message as Mail
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from feldblick import audit, external, webhooks
from feldblick.config import Settings, override_settings
from feldblick.db import session as db_session
from feldblick.db.models import (
    Account,
    AlertState,
    AuditEvent,
    GpuSession,
    GpuState,
    Job,
    JobStatus,
    Queue,
    Role,
    Worker,
)
from feldblick.monitoring import alerts, channels
from feldblick.monitoring.alerts import Alert, Message

from .hilfen import baue_app, client_fuer, einstellungen, konto, schluessel, sitzung

JETZT = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


@dataclass
class Postfach:
    """Ein SMTP-Server, der jede angenommene Nachricht aufzeichnet."""

    nachrichten: list[Mail] = field(default_factory=list)
    server: asyncio.Server | None = None

    async def sitzung(self, lesen: asyncio.StreamReader, schreiben: asyncio.StreamWriter) -> None:
        async def antwort(zeile: str) -> None:
            schreiben.write(zeile.encode() + b"\r\n")
            await schreiben.drain()

        await antwort("220 postfach.test")
        while line := await lesen.readline():
            befehl = line.decode().strip().upper()
            if befehl.startswith(("EHLO", "HELO")):
                await antwort("250 postfach.test")
            elif befehl.startswith(("MAIL", "RCPT", "RSET", "NOOP")):
                await antwort("250 OK")
            elif befehl == "DATA":
                await antwort("354 Ende mit Punkt")
                daten = b""
                while (teil := await lesen.readline()) not in (b".\r\n", b""):
                    daten += teil
                nachricht = email.message_from_bytes(daten, policy=email.policy.default)
                self.nachrichten.append(nachricht)
                await antwort("250 angenommen")
            elif befehl == "QUIT":
                await antwort("221 Ende")
                break
            else:
                await antwort("502 unbekannt")
        schreiben.close()

    async def start(self) -> int:
        self.server = await asyncio.start_server(self.sitzung, "127.0.0.1", 0)
        return int(self.server.sockets[0].getsockname()[1])


@pytest.fixture
async def postfach() -> AsyncIterator[Postfach]:
    eingang = Postfach()
    await eingang.start()
    yield eingang
    assert eingang.server is not None
    eingang.server.close()


def _settings(tmp_path: Path, **mehr: str) -> Settings:
    return einstellungen(
        DATA_DIR=str(tmp_path), GPU_PRICE_EUR_HOUR="2", GPU_BUDGET_EUR_MONTH="10", **mehr
    )


def _job(
    status: JobStatus, *, kind: str = "species", queue: Queue = Queue.CPU, **zeiten: datetime
) -> Job:
    return Job(queue=queue, kind=kind, status=status, params={}, **zeiten)


async def _codes(settings: Settings, jetzt: datetime = JETZT) -> list[str]:
    async with db_session.session_scope() as db:
        return sorted(a.key for a in await alerts.evaluate(db, settings, jetzt))


@pytest.mark.db
async def test_fehlschlaege_in_kurzer_zeit(db: None, tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    async with db_session.session_scope() as session:
        for i in range(4):
            session.add(_job(JobStatus.FAILED, finished_at=JETZT - timedelta(minutes=i)))
        session.add(_job(JobStatus.FAILED, finished_at=JETZT - timedelta(minutes=40)))
    assert "fehlschlaege" not in await _codes(settings)
    async with db_session.session_scope() as session:
        session.add(_job(JobStatus.FAILED, finished_at=JETZT - timedelta(minutes=14)))
    assert "fehlschlaege" in await _codes(settings)
    # Eine Viertelstunde später liegen die Fehlschläge außerhalb des Fensters.
    assert "fehlschlaege" not in await _codes(settings, JETZT + timedelta(minutes=16))


@pytest.mark.db
async def test_gpu_budget_bei_80_und_100_prozent(db: None, tmp_path: Path) -> None:
    settings = _settings(tmp_path)

    async def sitzung(kosten: float) -> None:
        # Das Budget rechnet aus Laufzeit und Stundenpreis, die Dauer passt zu den Kosten.
        ende = JETZT - timedelta(minutes=30)
        async with db_session.session_scope() as session:
            session.add(
                GpuSession(
                    provider="simulator",
                    instance="sim",
                    state=GpuState.STOPPED,
                    reason="test",
                    requested_at=ende - timedelta(hours=kosten / 2.0),
                    stopped_at=ende,
                    price_eur_hour=2.0,
                    cost_eur=kosten,
                )
            )

    await sitzung(7.0)
    assert not [c for c in await _codes(settings) if c.startswith("gpu_budget")]
    await sitzung(1.5)
    assert "gpu_budget_80" in await _codes(settings)
    await sitzung(2.0)
    codes = await _codes(settings)
    assert "gpu_budget_100" in codes
    assert "gpu_budget_80" not in codes


@pytest.mark.db
async def test_gpu_instanz_ohne_herzschlag(db: None, tmp_path: Path) -> None:
    settings = _settings(tmp_path, GPU_HEARTBEAT_TIMEOUT_MINUTES="15")
    async with db_session.session_scope() as session:
        session.add(
            GpuSession(
                provider="simulator",
                instance="gpu-1",
                state=GpuState.READY,
                reason="test",
                requested_at=JETZT - timedelta(minutes=40),
                ready_at=JETZT - timedelta(minutes=35),
                last_heartbeat_at=JETZT - timedelta(minutes=10),
                price_eur_hour=0.0,
            )
        )
    assert not [c for c in await _codes(settings) if c.startswith("gpu_herzschlag")]
    later = JETZT + timedelta(minutes=6)
    assert [c for c in await _codes(settings, later) if c.startswith("gpu_herzschlag")]


@pytest.mark.db
async def test_platte_ueber_85_prozent(
    db: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    monkeypatch.setattr(alerts, "disk_share", lambda _pfad: 0.84)
    assert "platte" not in await _codes(settings)
    monkeypatch.setattr(alerts, "disk_share", lambda _pfad: 0.9)
    assert "platte" in await _codes(settings)


@pytest.mark.db
async def test_ausgefallener_dienst_und_fehlender_worker(db: None, tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    async with db_session.session_scope() as session:
        for i in range(3):
            fertig = JETZT - timedelta(minutes=10 + i)
            session.add(
                _job(JobStatus.FAILED, kind="taxon_info", queue=Queue.APP, finished_at=fertig)
            )
        session.add(_job(JobStatus.SUCCEEDED, kind="summary", queue=Queue.APP, finished_at=JETZT))
        for i in range(2):
            fertig = JETZT - timedelta(minutes=5 + i)
            session.add(_job(JobStatus.FAILED, kind="summary", queue=Queue.APP, finished_at=fertig))
        session.add(_job(JobStatus.QUEUED, created_at=JETZT - timedelta(minutes=20)))
    codes = await _codes(settings)
    assert "dienst:taxon_info" in codes
    # Ein Erfolg nach zwei Fehlschlägen: der Dienst gilt nicht als ausgefallen.
    assert "dienst:summary" not in codes
    assert "dienst:analyse-worker" in codes
    async with db_session.session_scope() as session:
        session.add(Worker(id="cpu-1", queues=["CPU"], last_seen_at=JETZT - timedelta(minutes=1)))
    assert "dienst:analyse-worker" not in await _codes(settings)


@pytest.mark.db
async def test_sicherung_aelter_als_26_stunden(db: None, tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    person = await konto("betrieb@example.org", [Role.ADMIN])
    async with db_session.session_scope() as session:
        gespeichert = await session.get(Account, person.id)
        assert gespeichert is not None
        gespeichert.created_at = JETZT - timedelta(hours=10)
    # Eine neue Instanz hat einen Tag Zeit für die erste Sicherung.
    assert "sicherung" not in await _codes(settings)
    assert "sicherung" in await _codes(settings, JETZT + timedelta(hours=17))
    async with db_session.session_scope() as session:
        await audit.record(
            session,
            actor=None,
            actor_label="Sicherung",
            action=alerts.BACKUP_ACTION,
            object_type="sicherung",
            after={"ort": "sicherung/2026-12-03"},
        )
        zeitpunkt = await alerts.last_backup(session)
    assert zeitpunkt is not None
    assert "sicherung" not in await _codes(settings, zeitpunkt + timedelta(hours=25))
    assert "sicherung" in await _codes(settings, zeitpunkt + timedelta(hours=27))


def _stoerung(schluessel: str = "platte") -> Alert:
    return Alert(schluessel, schluessel, "warnung", "Die Platte ist voll.", "The disk is full.")


@pytest.mark.db
async def test_jede_stoerung_einmal_mit_erinnerung_und_behoben(db: None) -> None:
    async def abgleich(aktuell: list[Alert], jetzt: datetime) -> list[tuple[str, str]]:
        async with db_session.session_scope() as session:
            return [(m.alert.key, m.kind) for m in await alerts.reconcile(session, aktuell, jetzt)]

    assert await abgleich([_stoerung()], JETZT) == [("platte", "neu")]
    assert await abgleich([_stoerung()], JETZT + timedelta(minutes=1)) == []
    assert await abgleich([_stoerung()], JETZT + timedelta(hours=24)) == [("platte", "erinnerung")]
    assert await abgleich([], JETZT + timedelta(hours=25)) == [("platte", "behoben")]
    assert await abgleich([], JETZT + timedelta(hours=26)) == []
    assert await abgleich([_stoerung()], JETZT + timedelta(hours=27)) == [("platte", "neu")]
    async with db_session.session_scope() as session:
        zustand = await session.get(AlertState, "platte")
        assert zustand is not None
        assert zustand.active
        assert zustand.first_at == JETZT + timedelta(hours=27)


def _betreff(post: Mail) -> str:
    return " ".join(str(post["Subject"]).split())


@pytest.mark.db
async def test_meldung_per_smtp_und_webhook(
    db: None, tmp_path: Path, postfach: Postfach, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert postfach.server is not None
    port = postfach.server.sockets[0].getsockname()[1]
    settings = _settings(
        tmp_path,
        ALERT_EMAILS="betrieb@example.org,bereitschaft@example.org",
        SMTP_HOST="127.0.0.1",
        SMTP_PORT=str(port),
        SMTP_SECURITY="keine",
        SMTP_FROM="feldblick@example.org",
        ALERT_WEBHOOK_URL="https://alarm.example.org/feldblick",
    )
    empfangen: list[httpx.Request] = []

    def ziel(anfrage: httpx.Request) -> httpx.Response:
        empfangen.append(anfrage)
        return httpx.Response(204)

    monkeypatch.setattr(external, "TRANSPORT", httpx.MockTransport(ziel))
    monkeypatch.setattr(alerts, "disk_share", lambda _pfad: 0.97)
    monkeypatch.setattr(alerts, "_last_tick", 0.0)
    await alerts.alert_tick(settings)

    (post,) = postfach.nachrichten
    assert post["To"] == "betrieb@example.org, bereitschaft@example.org"
    # Lange Betreffzeilen faltet der Mailserver je nach Python-Fassung, Leerraum zählt nicht.
    assert _betreff(post).startswith("Feldblick: Störung, Das Datenverzeichnis ist zu 97 Prozent")
    text = post.get_body().get_content()
    assert "Regel platte" in text
    assert "/betrieb/system" in text
    (anfrage,) = empfangen
    assert str(anfrage.url) == "https://alarm.example.org/feldblick"
    assert webhooks.verify(
        channels.secret(settings), anfrage.headers[webhooks.SIGNATURE_HEADER], anfrage.content
    )
    assert b'"ereignis": "stoerung.neu"' in anfrage.content

    # Behoben wird einmal gemeldet, der Takt ruht dazwischen eine Minute.
    monkeypatch.setattr(alerts, "disk_share", lambda _pfad: 0.5)
    await alerts.alert_tick(settings)
    assert len(postfach.nachrichten) == 1
    monkeypatch.setattr(alerts, "_last_tick", 0.0)
    await alerts.alert_tick(settings)
    assert _betreff(postfach.nachrichten[-1]) == (
        "Feldblick: Behoben: Das Datenverzeichnis ist zu 97 Prozent belegt."
    )
    assert len(empfangen) == 2


@pytest.mark.db
async def test_fehler_beim_versand_haelt_den_takt_nicht_an(db: None, tmp_path: Path) -> None:
    settings = _settings(
        tmp_path, ALERT_EMAILS="betrieb@example.org", SMTP_HOST="127.0.0.1", SMTP_PORT="9"
    )
    nachricht = Message(_stoerung(), "neu")
    assert await channels.send_mail(settings, nachricht) is False
    assert await channels.send_webhook(settings, nachricht) is False


@pytest.mark.db
async def test_kennzahlen_fuer_prometheus_und_stoerungen(
    db: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    app = baue_app(settings)
    admin = await konto("admin-metriken@example.org", [Role.CONTRIBUTOR, Role.ADMIN])
    # /metrics rechnet mit der echten Uhr und einem Fenster von 24 Stunden.
    jetzt = datetime.now(UTC) - timedelta(minutes=1)
    erfassung = await konto("erfassung-metriken@example.org", [Role.CONTRIBUTOR])
    async with db_session.session_scope() as session:
        session.add(_job(JobStatus.QUEUED, created_at=jetzt))
        session.add(
            _job(
                JobStatus.SUCCEEDED,
                kind="species",
                started_at=jetzt - timedelta(seconds=3),
                finished_at=jetzt,
            )
        )
        session.add(_job(JobStatus.FAILED, kind="taxon_info", queue=Queue.APP, finished_at=jetzt))
    monkeypatch.setattr(alerts, "disk_share", lambda _pfad: 0.9)
    async with db_session.session_scope() as session:
        await alerts.reconcile(session, await alerts.evaluate(session, settings, jetzt), jetzt)
    async with client_fuer(app) as client:
        assert (await client.get("/metrics")).status_code == 401
        kopf = await sitzung(app, erfassung)
        assert (await client.get("/metrics", headers=kopf)).status_code == 403
        geheimnis = (await schluessel(admin, [], ["lesen"]))["X-Api-Key"]
        # Prometheus schickt den Schlüssel als Bearer-Token.
        antwort = await client.get("/metrics", headers={"Authorization": f"Bearer {geheimnis}"})
        assert antwort.status_code == 200, antwort.text
        assert antwort.headers["content-type"].startswith("text/plain")
        text = antwort.text
        assert 'feldblick_auftraege{warteschlange="CPU",status="QUEUED"} 1' in text
        assert 'feldblick_auftrag_dauer_sekunden_count{art="species"} 1' in text
        assert 'feldblick_dienst_fehler{dienst="GBIF, GloBI and EoL",art="taxon_info"} 1' in text
        assert "feldblick_gpu_budget_euro 10" in text
        assert 'feldblick_stoerungen_aktiv{regel="platte"} 1' in text
        assert "# TYPE feldblick_auftrag_dauer_sekunden summary" in text

        kopf_admin = await sitzung(app, admin)
        liste = await client.get("/api/v1/operations/alerts", headers=kopf_admin)
        assert liste.status_code == 200
        daten = liste.json()
        assert daten["email"] is False
        platte = next(a for a in daten["alerts"] if a["key"] == "platte")
        assert platte["active"] is True
        assert platte["text_de"] == "Das Datenverzeichnis ist zu 90 Prozent belegt."


@pytest.fixture
def kommandozeile(database_url: str, db: None) -> Iterator[None]:
    alt = dict(os.environ)
    os.environ.update(
        {
            "APP_URL": "http://localhost:8000",
            "DATABASE_URL": database_url,
            "SESSION_SECRET": "s" * 40,
            "DATA_DIR": "/tmp/feldblick-test",
            "LLM_BASE_URL": "http://127.0.0.1:9/v1",
            "LLM_MODEL": "simulator",
            "LLM_CONTEXT_TOKENS": "8192",
        }
    )
    override_settings(None)
    yield
    os.environ.clear()
    os.environ.update(alt)
    override_settings(None)


@pytest.mark.db
async def test_sicherung_vermerken_ueber_die_kommandozeile(
    kommandozeile: None, database_url: str
) -> None:
    from typer.testing import CliRunner

    from feldblick.cli import app

    ergebnis = await asyncio.to_thread(
        CliRunner().invoke,
        app,
        ["sicherung", "vermerken", "--ort", "sicherung/2026-12-03", "--groesse", "1024"],
    )
    assert ergebnis.exit_code == 0, ergebnis.output
    db_session.configure(database_url)
    async with db_session.factory()() as session:
        zeitpunkt = await alerts.last_backup(session)
        eintrag = await session.scalar(
            select(AuditEvent).where(AuditEvent.action == alerts.BACKUP_ACTION)
        )
    assert zeitpunkt is not None
    assert eintrag is not None
    assert eintrag.after == {"ort": "sicherung/2026-12-03", "bytes": 1024}
