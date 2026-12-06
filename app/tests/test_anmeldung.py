"""Anmeldung, Sitzungen, CSRF, Begrenzung und API-Schlüssel."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from feldblick.auth.sessions import COOKIE_NAME, digest
from feldblick.config import utcnow
from feldblick.db import session as db_session
from feldblick.db.models import ApiKey, AuditEvent, Role, Session

from .hilfen import PASSWORT, baue_app, client_fuer, konto, projekt, schluessel


async def _anmelden(client, email: str, passwort: str = PASSWORT, cookie: str | None = None):  # type: ignore[no-untyped-def]
    kopf = {"Cookie": f"{COOKIE_NAME}={cookie}"} if cookie else {}
    return await client.post(
        "/api/v1/auth/login", json={"email": email, "password": passwort}, headers=kopf
    )


@pytest.mark.db
async def test_cookie_attribute_und_neue_sitzungskennung(db: None) -> None:
    await konto("person@example.org", [Role.CONTRIBUTOR])
    app = baue_app()
    async with client_fuer(app) as client:
        erste = await _anmelden(client, "Person@Example.org")
        assert erste.status_code == 200
        kopf = erste.headers["set-cookie"]
        assert f"{COOKIE_NAME}=" in kopf
        for attribut in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
            assert attribut.lower() in kopf.lower()
        alt = erste.cookies[COOKIE_NAME]
        zweite = await _anmelden(client, "person@example.org", cookie=alt)
        neu = zweite.cookies[COOKIE_NAME]
        assert neu != alt
    async with db_session.session_scope() as session:
        ids = set(await session.scalars(select(Session.id_hash)))
    assert digest(alt) not in ids
    assert digest(neu) in ids
    assert alt not in ids and neu not in ids  # noqa: PT018 – nur Hashes gespeichert


@pytest.mark.db
async def test_falsches_passwort_und_begrenzung(db: None) -> None:
    await konto("ziel@example.org", [Role.CONTRIBUTOR])
    async with client_fuer(baue_app()) as client:
        for _ in range(5):
            antwort = await _anmelden(client, "ziel@example.org", "falsches-passwort-123")
            assert antwort.status_code == 401
            assert antwort.json()["error"]["code"] == "anmeldung_fehlgeschlagen"
        gesperrt = await _anmelden(client, "ziel@example.org")
        assert gesperrt.status_code == 429
        unbekannt = await _anmelden(client, "niemand@example.org", "irgendwas-langes")
        assert unbekannt.status_code == 401


@pytest.mark.db
async def test_csrf_und_herkunft(db: None) -> None:
    account = await konto("csrf@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("P", [account])
    app = baue_app()
    async with client_fuer(app) as client:
        antwort = await _anmelden(client, "csrf@example.org")
        token = antwort.json()["csrf_token"]
        cookie = {"Cookie": f"{COOKIE_NAME}={antwort.cookies[COOKIE_NAME]}"}
        daten = {"name": "k", "project_ids": [str(eigenes.id)], "scopes": ["lesen"]}
        ohne = await client.post("/api/v1/api-keys", json=daten, headers=cookie)
        assert ohne.status_code == 403
        assert ohne.json()["error"]["code"] == "csrf"
        falsch = await client.post(
            "/api/v1/api-keys", json=daten, headers=cookie | {"X-CSRF-Token": "falsch"}
        )
        assert falsch.status_code == 403
        fremde_herkunft = await client.post(
            "/api/v1/api-keys",
            json=daten,
            headers=cookie | {"X-CSRF-Token": token, "Origin": "https://angreifer.example"},
        )
        assert fremde_herkunft.status_code == 403
        richtig = await client.post(
            "/api/v1/api-keys", json=daten, headers=cookie | {"X-CSRF-Token": token}
        )
        assert richtig.status_code == 201
        geheim = richtig.json()["secret"]
        assert geheim.startswith("fbk_")
        liste = await client.get("/api/v1/api-keys", headers=cookie)
        assert geheim not in liste.text
        abmelden = await client.post(
            "/api/v1/auth/logout", headers=cookie | {"X-CSRF-Token": token}
        )
        assert abmelden.status_code == 204
        danach = await client.get("/api/v1/me", headers=cookie)
        assert danach.status_code == 401
    async with db_session.session_scope() as session:
        gespeichert = (await session.scalars(select(ApiKey))).one()
        assert gespeichert.key_hash != geheim
        assert geheim[:10] == gespeichert.prefix
        aktionen = list(await session.scalars(select(AuditEvent.action)))
        assert "schluessel.anlegen" in aktionen


@pytest.mark.db
async def test_leerlauf_beendet_sitzung(db: None) -> None:
    await konto("leerlauf@example.org", [Role.CONTRIBUTOR])
    async with client_fuer(baue_app()) as client:
        antwort = await _anmelden(client, "leerlauf@example.org")
        cookie = {"Cookie": f"{COOKIE_NAME}={antwort.cookies[COOKIE_NAME]}"}
        assert (await client.get("/api/v1/me", headers=cookie)).status_code == 200
        async with db_session.session_scope() as session:
            await session.execute(
                update(Session).values(last_seen_at=utcnow() - timedelta(hours=2))
            )
        assert (await client.get("/api/v1/me", headers=cookie)).status_code == 401


@pytest.mark.db
async def test_schluessel_ablauf_widerruf_und_begrenzung(db: None) -> None:
    account = await konto("api@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("P", [account])
    async with client_fuer(baue_app()) as client:
        kopf = await schluessel(account, [eigenes.id], ["lesen"], per_minute=3)
        for _ in range(3):
            assert (await client.get("/api/v1/me", headers=kopf)).status_code == 200
        begrenzt = await client.get("/api/v1/me", headers=kopf)
        assert begrenzt.status_code == 429
        assert int(begrenzt.headers["retry-after"]) >= 1

        abgelaufen = await schluessel(account, [eigenes.id], ["lesen"])
        async with db_session.session_scope() as session:
            await session.execute(
                update(ApiKey)
                .where(ApiKey.prefix == abgelaufen["X-Api-Key"][:10])
                .values(expires_at=utcnow() - timedelta(seconds=1))
            )
        assert (await client.get("/api/v1/me", headers=abgelaufen)).status_code == 401

        widerrufen = await schluessel(account, [eigenes.id], ["lesen"])
        async with db_session.session_scope() as session:
            await session.execute(
                update(ApiKey)
                .where(ApiKey.prefix == widerrufen["X-Api-Key"][:10])
                .values(revoked_at=utcnow())
            )
        assert (await client.get("/api/v1/me", headers=widerrufen)).status_code == 401
        falsch = {"X-Api-Key": "fbk_gibtesnicht"}
        assert (await client.get("/api/v1/me", headers=falsch)).status_code == 401
        bearer = await schluessel(account, [eigenes.id], ["lesen"])
        antwort = await client.get(
            "/api/v1/me", headers={"Authorization": f"Bearer {bearer['X-Api-Key']}"}
        )
        assert antwort.status_code == 200
        assert antwort.json()["via"] == "api_key"
        assert antwort.json()["csrf_token"] is None
