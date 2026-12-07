"""Schwärzung, Verallgemeinerung von Koordinaten, Fehlerbild und Audit."""

from __future__ import annotations

import io
import json
import logging
import os
import subprocess
import sys
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.config import Settings, parse_settings
from feldblick.db import session as db_session
from feldblick.db.models import AuditEvent, Role, SamplingDesign, Survey, SurveyMethod
from feldblick.errors import ERROR_CLASSES, AppError, FileTypeError, GpuBudgetError
from feldblick.logs import (
    REDACTED,
    configure_logging,
    generalize_coordinate,
    redact,
    redact_text,
)
from feldblick.server.app import create_app, install_spa
from feldblick.server.static import SpaFiles

from .hilfen import BASIS, freier_port, konto, projekt, sitzung

KOEDER_PASSWORT = "Koeder-Passwort-9f3a7c"
KOEDER_SCHLUESSEL = "fbk_koederschluessel4711abcdef"
KOEDER_TOKEN = "fbw_koedertoken0815"
KOEDER_BREITE = "52.512345"
KOEDER_LAENGE = "13.401234"
KOEDER_ZUGANG = "koederzugangFreigabe0815abcd"


def test_schwaerzung_in_verschachtelten_objekten() -> None:
    daten = {
        "password": KOEDER_PASSWORT,
        "fehler": {"headers": {"Authorization": f"Bearer {KOEDER_SCHLUESSEL}"}},
        "liste": [{"x-api-key": KOEDER_SCHLUESSEL}, f"token {KOEDER_TOKEN}"],
        "url": f"https://nutzer:{KOEDER_PASSWORT}@example.org/pfad?api_key={KOEDER_SCHLUESSEL}",
        "gce_credentials": {"private_key": "-----BEGIN KEY-----"},
        "prompt_tokens": 12,
        "lat": 52.512345,
        "lon": 13.401234,
    }
    text = json.dumps(redact(daten), ensure_ascii=False)
    for geheim in (KOEDER_PASSWORT, KOEDER_SCHLUESSEL, KOEDER_TOKEN, "BEGIN KEY"):
        assert geheim not in text
    assert REDACTED in text
    assert '"prompt_tokens": 12' in text
    assert KOEDER_BREITE not in text
    assert KOEDER_LAENGE not in text
    assert '"lat": 52.525' in text


def test_koordinaten_in_texten_werden_verallgemeinert() -> None:
    assert generalize_coordinate(52.512345) == pytest.approx(52.525)
    assert generalize_coordinate(13.401234) == pytest.approx(13.425)
    assert generalize_coordinate(-0.01) == pytest.approx(-0.025)
    text = redact_text(f"/api?lat={KOEDER_BREITE}&lon={KOEDER_LAENGE} POINT(13.401234 52.512345)")
    assert KOEDER_BREITE not in text
    assert KOEDER_LAENGE not in text
    assert "lat=52.525" in text
    assert "13.425 52.525" in text


def test_fehlerklassen_und_meldungen() -> None:
    for klasse in AppError.__subclasses__():
        assert klasse.error_class in ERROR_CLASSES
    nutzlast = FileTypeError("intern: datei.exe").payload("abc")
    assert nutzlast["error"]["message"]["de"].startswith("Dieser Dateityp")
    assert nutzlast["error"]["message"]["en"].startswith("This file type")
    assert "datei.exe" not in json.dumps(nutzlast)
    assert GpuBudgetError.error_class == "gpu_anbieter"


@pytest.fixture
def einstellungen(database_url: str) -> Settings:
    return parse_settings(
        {
            "APP_URL": "http://testserver",
            "DATABASE_URL": database_url,
            "SESSION_SECRET": "s" * 40,
            "DATA_DIR": "/tmp/feldblick-test",
            "LLM_BASE_URL": "http://127.0.0.1:9/v1",
            "LLM_MODEL": "simulator",
            "LLM_CONTEXT_TOKENS": "8192",
            "REQUEST_LIMIT_PER_MINUTE": "0",
        }
    )


@pytest.fixture
async def client_mit_protokoll(
    einstellungen: Settings, db: None
) -> AsyncIterator[tuple[httpx.AsyncClient, io.StringIO]]:
    stream = io.StringIO()
    configure_logging("DEBUG", stream)
    app = create_app(einstellungen, manage_database=False)

    @app.post("/api/v1/test-fehler")
    async def fehler(nutzlast: dict[str, str]) -> None:
        raise RuntimeError(f"Absturz mit {nutzlast}")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, stream
    logging.getLogger().handlers.clear()


@pytest.mark.db
async def test_koeder_laufen_durch_fehlschlagende_anfragen(
    client_mit_protokoll: tuple[httpx.AsyncClient, io.StringIO],
) -> None:
    client, stream = client_mit_protokoll
    antwort = await client.post(
        "/api/v1/test-fehler",
        json={"password": KOEDER_PASSWORT, "ort": f"{KOEDER_BREITE},{KOEDER_LAENGE}"},
        headers={"Authorization": f"Bearer {KOEDER_SCHLUESSEL}"},
    )
    assert antwort.status_code == 500
    assert KOEDER_PASSWORT not in antwort.text
    await client.get(
        f"/api/v1/fehlt/{KOEDER_BREITE},{KOEDER_LAENGE}?api_key={KOEDER_SCHLUESSEL}"
        f"&lat={KOEDER_BREITE}&lon={KOEDER_LAENGE}",
        headers={"X-Api-Key": KOEDER_SCHLUESSEL, "Cookie": f"feldblick_sitzung={KOEDER_TOKEN}"},
    )
    await client.post("/api/v1/test-fehler", content=b"{kaputt " + KOEDER_PASSWORT.encode())
    logging.getLogger("feldblick.test").warning(
        "anmeldung fehlgeschlagen",
        extra={"password": KOEDER_PASSWORT, "url": f"https://x?token={KOEDER_TOKEN}"},
    )
    protokoll = stream.getvalue()
    assert "http_request" in protokoll
    assert "unexpected_error" in protokoll
    for geheim in (KOEDER_PASSWORT, KOEDER_SCHLUESSEL, KOEDER_TOKEN):
        assert geheim not in protokoll
    assert KOEDER_BREITE not in protokoll
    assert KOEDER_LAENGE not in protokoll
    assert "52.525" in protokoll


@pytest.mark.db
async def test_zugang_einer_freigabe_erscheint_nie_im_protokoll(
    einstellungen: Settings, db: None, tmp_path: Path
) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>Feldblick</title>")
    app = create_app(einstellungen, manage_database=False)
    install_spa(app, SpaFiles(directory=dist, html=True))
    leitung = await konto("leitung@example.org", [Role.CONTRIBUTOR, Role.MANAGER])
    eigenes = await projekt("Freigabe", [leitung])
    kopf = await sitzung(app, leitung)
    async with db_session.session_scope() as db:
        survey = Survey(
            project_id=eigenes.id,
            name="Saum",
            method=SurveyMethod.QUADRAT,
            sampling_design=SamplingDesign.SYSTEMATIC,
        )
        db.add(survey)
        await db.flush()
        erhebung = survey.id
    stream = io.StringIO()
    configure_logging("DEBUG", stream)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="https://test") as client:
            angelegt = await client.post(f"/api/v1/surveys/{erhebung}/shares", headers=kopf)
            assert angelegt.status_code == 201, angelegt.text
            zugang = angelegt.json()["path"].rsplit("/", 1)[1]
            status = {}
            for methode, pfad in [
                ("GET", f"/oeffentlich/{zugang}"),
                ("GET", f"/oeffentlich/{KOEDER_ZUGANG}"),
                ("GET", f"/oeffentlich/{zugang}/?zugang={KOEDER_ZUGANG}"),
                ("POST", f"/oeffentlich/{KOEDER_ZUGANG}"),
                ("GET", f"/api/v1/public/{zugang}"),
                ("GET", f"/api/v1/public/{KOEDER_ZUGANG}"),
                ("GET", f"/api/v1/public/{KOEDER_ZUGANG}/photos/{uuid.uuid4()}/image"),
                ("GET", f"/api/v1/public/{KOEDER_ZUGANG}/gibt-es-nicht"),
            ]:
                antwort = await client.request(methode, pfad)
                status[(methode, pfad.split("?")[0].replace(zugang, "Z"))] = antwort.status_code
    finally:
        logging.getLogger().handlers.clear()
    assert status[("GET", "/oeffentlich/Z")] == 200
    assert status[("GET", "/api/v1/public/Z")] == 200
    assert status[("GET", f"/api/v1/public/{KOEDER_ZUGANG}")] == 404
    assert status[("POST", f"/oeffentlich/{KOEDER_ZUGANG}")] >= 400
    protokoll = stream.getvalue()
    pfade = [json.loads(z)["path"] for z in protokoll.splitlines() if '"http_request"' in z]
    assert len(pfade) == 9
    assert zugang not in protokoll
    assert KOEDER_ZUGANG not in protokoll
    assert "/oeffentlich/{zugang}" in pfade
    assert "/api/v1/public/{token}" in pfade


def test_schwaerzung_erkennt_zugaenge_in_pfaden_und_abfragen() -> None:
    for text in (
        f"https://feldblick.example.org/oeffentlich/{KOEDER_ZUGANG}",
        f"GET /oeffentlich/{KOEDER_ZUGANG}?ansicht=karte",
        f"/api/v1/public/{KOEDER_ZUGANG}/photos/1/image",
        f"https://feldblick.example.org/start?zugang={KOEDER_ZUGANG}",
        f"/api/intern/v1/worker/input/1/bild.jpg?expires=1&sig={KOEDER_ZUGANG}",
    ):
        assert KOEDER_ZUGANG not in redact_text(text), text
    assert redact_text(f"/oeffentlich/{KOEDER_ZUGANG}") == "/oeffentlich/{zugang}"


def test_zahlen_von_tokens_bleiben_lesbar() -> None:
    gereinigt = redact(
        {
            "tokens": 812,
            "max_new_tokens": 256,
            "prompt_tokens": 1000,
            "token": "fbw_koeder",
            "api_token": "fbk_koeder",
            "tokens_text": "geheim",
        }
    )
    assert gereinigt["tokens"] == 812
    assert gereinigt["max_new_tokens"] == 256
    assert gereinigt["prompt_tokens"] == 1000
    assert gereinigt["token"] == REDACTED
    assert gereinigt["api_token"] == REDACTED
    assert gereinigt["tokens_text"] == REDACTED


@pytest.mark.db
def test_start_schreibt_protokollzeilen_mit_kennung_der_anfrage(
    database_url: str, tmp_path: Path
) -> None:
    port = freier_port()
    umgebung = {k: os.environ[k] for k in ("PATH", "PYTHONPATH") if k in os.environ}
    umgebung |= BASIS | {"HOME": str(tmp_path)}
    umgebung |= {
        "APP_URL": f"http://127.0.0.1:{port}",
        "DATABASE_URL": database_url,
        "DATA_DIR": str(tmp_path / "daten"),
        "LOG_LEVEL": "INFO",
    }
    ausgabe = tmp_path / "ausgabe.txt"
    with ausgabe.open("wb") as datei:
        server = subprocess.Popen(  # noqa: S603
            [
                sys.executable,
                "-c",
                "from feldblick.cli import main; main()",
                "start",
                "--port",
                str(port),
                "--warten",
                "10",
            ],
            cwd=tmp_path,
            env=umgebung,
            stdout=datei,
            stderr=subprocess.STDOUT,
        )
        try:
            antworten = []
            with httpx.Client(base_url=f"http://127.0.0.1:{port}") as client:
                for _ in range(600):
                    try:
                        antworten.append(client.get("/health/live"))
                        break
                    except httpx.TransportError:
                        if server.poll() is not None:
                            break
                        time.sleep(0.1)
                antworten.append(client.get(f"/api/v1/public/{KOEDER_ZUGANG}"))
                antworten.append(client.get(f"/oeffentlich/{KOEDER_ZUGANG}"))
        finally:
            server.terminate()
            server.wait(30)
    text = ausgabe.read_text()
    assert antworten[0].status_code == 200, text
    zeilen = [json.loads(z) for z in text.splitlines() if z.startswith("{")]
    anfragen = [z for z in zeilen if z["event"] == "http_request"]
    kennungen = {z.get("request_id") for z in anfragen}
    for antwort in antworten:
        assert antwort.headers["x-request-id"] in kennungen
    pfade = {z["path"] for z in anfragen}
    assert "/api/v1/public/{token}" in pfade
    assert "/oeffentlich/{zugang}" in pfade
    assert KOEDER_ZUGANG not in text


@pytest.mark.db
async def test_audit_mit_vorher_und_nachher(session: AsyncSession) -> None:
    await audit.record(
        session,
        actor=None,
        actor_label="System",
        action=audit.SETTINGS_UPDATE,
        object_type="instance_settings",
        object_id="1",
        before={"instance_name": "Feldblick"},
        after={"instance_name": "Wiesenblick", "password_hash": "$argon2id$x", "token": "t"},
    )
    await session.commit()
    eintrag = (await session.scalars(select(AuditEvent))).one()
    assert eintrag.after is not None
    assert eintrag.after["instance_name"] == "Wiesenblick"
    assert "password_hash" not in eintrag.after
    assert eintrag.after["token"] == REDACTED
    assert eintrag.before == {"instance_name": "Feldblick"}
