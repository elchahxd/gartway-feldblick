"""Schwärzung, Verallgemeinerung von Koordinaten, Fehlerbild und Audit."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.config import Settings, parse_settings
from feldblick.db.models import AuditEvent
from feldblick.errors import ERROR_CLASSES, AppError, FileTypeError, GpuBudgetError
from feldblick.logs import (
    REDACTED,
    configure_logging,
    generalize_coordinate,
    redact,
    redact_text,
)
from feldblick.server.app import create_app

KOEDER_PASSWORT = "Koeder-Passwort-9f3a7c"
KOEDER_SCHLUESSEL = "fbk_koederschluessel4711abcdef"
KOEDER_TOKEN = "fbw_koedertoken0815"
KOEDER_BREITE = "52.512345"
KOEDER_LAENGE = "13.401234"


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
