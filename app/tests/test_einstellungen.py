"""Fachliche Einstellungen: Startwerte, Änderung mit Audit und Prüfung der Eingaben."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select

from feldblick import instance_store
from feldblick.db import session as db_session
from feldblick.db.models import AuditEvent, Role

from .hilfen import baue_app, client_fuer, konto, sitzung


@pytest.mark.db
async def test_startwerte_einmal_aus_der_datei(db: None, tmp_path: Path) -> None:
    datei = tmp_path / "instanz.yaml"
    datei.write_text("instance_name: Auenlabor\nreview:\n  four_eyes: true\n", encoding="utf-8")
    async with db_session.session_scope() as session:
        assert await instance_store.seed(session, datei) is True
    datei.write_text("instance_name: Anders\n", encoding="utf-8")
    async with db_session.session_scope() as session:
        assert await instance_store.seed(session, datei) is False
        aktuell = await instance_store.current(session)
    assert aktuell.instance_name == "Auenlabor"
    assert aktuell.review.four_eyes is True
    assert aktuell.review.max_set_size == 3


def test_zusammenfuehren_und_unterschied() -> None:
    alt = {"a": 1, "review": {"x": 1, "y": 2}}
    neu = instance_store.merge(alt, {"review": {"y": 3}})
    assert neu == {"a": 1, "review": {"x": 1, "y": 3}}
    assert instance_store.difference(alt, neu) == {"review": {"y": 3}}


@pytest.mark.db
async def test_aendern_nur_fuer_administration_mit_audit(db: None) -> None:
    app = baue_app()
    verwaltung = await sitzung(app, await konto("verwaltung@example.org", [Role.ADMIN]))
    fach = await sitzung(app, await konto("fach@example.org", [Role.REVIEWER]))
    async with client_fuer(app) as client:
        assert (await client.get("/api/v1/admin/settings", headers=fach)).status_code == 403
        antwort = await client.patch(
            "/api/v1/admin/settings",
            headers=verwaltung,
            json={"review": {"four_eyes": True}, "banner_text": "Testbetrieb"},
        )
        assert antwort.status_code == 200, antwort.text
        assert antwort.json()["review"]["four_eyes"] is True
        assert antwort.json()["review"]["random_sample_rate"] == 0.05
        ungueltig = await client.patch(
            "/api/v1/admin/settings", headers=verwaltung, json={"review": {"max_set_size": 0}}
        )
        assert ungueltig.status_code == 422
        assert ungueltig.json()["error"]["fields"] == ["review.max_set_size"]
        logo = await client.patch(
            "/api/v1/admin/settings", headers=verwaltung, json={"logo_svg": "<svg/>"}
        )
        assert logo.status_code == 422
        stand = (await client.get("/api/v1/admin/settings", headers=verwaltung)).json()
        aussehen = (await client.get("/api/v1/interface/instance")).json()
    assert stand["banner_text"] == "Testbetrieb"
    assert aussehen["banner_text"] == "Testbetrieb"
    async with db_session.session_scope() as session:
        eintraege = list(
            await session.scalars(
                select(AuditEvent).where(AuditEvent.action == "einstellungen.aendern")
            )
        )
    assert len(eintraege) == 1
    assert eintraege[0].after == {"review": {"four_eyes": True}, "banner_text": "Testbetrieb"}
    assert eintraege[0].before == {"review": {"four_eyes": False}, "banner_text": None}
