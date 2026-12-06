"""Schnittstelle für Programme: Idempotenz, ETags, Seiten, OpenAPI, Referenz und Webhooks."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select

from feldblick import external, retention, webhooks
from feldblick import worker as app_worker
from feldblick.config import ConfigurationError, hash_token
from feldblick.db import session as db_session
from feldblick.db.models import (
    IdempotencyRecord,
    Job,
    JobStatus,
    Queue,
    Role,
    Survey,
    Webhook,
    WebhookDelivery,
)
from feldblick.jobs import queue
from feldblick.server import idempotency
from feldblick.server.conditional import matches
from feldblick.server.static import web_dist

from .bilder import jpeg_mit_exif
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, schluessel, sitzung
from .worker_hilfen import TOKEN, Anlage, auftraege

ZIEL = "https://hooks.example.org/feldblick"


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings = einstellungen(
        DATA_DIR=str(tmp_path / "daten"),
        WORKER_TOKENS=hash_token(TOKEN),
        WEBHOOK_HOSTS="hooks.example.org,localhost",
    )
    app = baue_app(settings)
    person = await konto("programm@example.org", [Role.CONTRIBUTOR, Role.MANAGER])
    eigenes = await projekt("Schnittstelle", [person])
    kopf = await sitzung(app, person)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings, kopf, eigenes.id, transport)


class Empfaenger(httpx.AsyncBaseTransport):
    """Nimmt Webhooks an und antwortet nacheinander mit den angegebenen Status."""

    def __init__(self, *status: int) -> None:
        self.status = list(status) or [204]
        self.anfragen: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await request.aread()
        self.anfragen.append(request)
        code = self.status.pop(0) if len(self.status) > 1 else self.status[0]
        return httpx.Response(code, request=request)


@pytest.fixture
def empfaenger() -> Iterator[Empfaenger]:
    vorher = external.TRANSPORT
    ziel = Empfaenger()
    external.TRANSPORT = ziel
    yield ziel
    external.TRANSPORT = vorher


async def _anzahl(model: Any) -> int:
    async with db_session.session_scope() as db:
        return int(await db.scalar(select(func.count()).select_from(model)) or 0)


async def _app_aufgaben(anlage: Anlage) -> int:
    anzahl = 0
    while await app_worker.run_one(anlage.settings, "app-test"):
        anzahl += 1
    return anzahl


# --- Idempotenz -----------------------------------------------------------------


@pytest.mark.db
async def test_wiederholung_mit_schluessel_liefert_dieselbe_antwort(anlage: Anlage) -> None:
    pfad = f"/api/v1/projects/{anlage.projekt_id}/surveys"
    kopf = anlage.kopf | {"Idempotency-Key": "erhebung-1"}
    async with client_fuer(anlage.app) as client:
        erste = await client.post(pfad, json={"name": "Wiese Nord"}, headers=kopf)
        zweite = await client.post(pfad, json={"name": "Wiese Nord"}, headers=kopf)
        anders = await client.post(pfad, json={"name": "Wiese Süd"}, headers=kopf)
        fremder_pfad = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/webhooks", json={"url": ZIEL}, headers=kopf
        )
        ohne = await client.post(pfad, json={"name": "Wiese Nord"}, headers=anlage.kopf)
    assert erste.status_code == 201, erste.text
    assert "idempotent-replayed" not in erste.headers
    assert zweite.status_code == 201
    assert zweite.headers["idempotent-replayed"] == "true"
    assert zweite.json() == erste.json()
    assert anders.status_code == 422
    assert anders.json()["error"]["code"] == "idempotenz_konflikt"
    assert fremder_pfad.status_code == 422
    assert ohne.status_code == 201
    assert await _anzahl(Survey) == 2


@pytest.mark.db
async def test_idempotenz_je_absender_und_bei_laufender_bearbeitung(anlage: Anlage) -> None:
    andere = await konto("andere@example.org", [Role.CONTRIBUTOR, Role.MANAGER])
    andere_kopf = await sitzung(anlage.app, andere)
    pfad = f"/api/v1/projects/{anlage.projekt_id}/surveys"
    async with client_fuer(anlage.app) as client:
        eigene = await client.post(
            pfad, json={"name": "A"}, headers=anlage.kopf | {"Idempotency-Key": "k"}
        )
        fremd = await client.post(
            pfad, json={"name": "A"}, headers=andere_kopf | {"Idempotency-Key": "k"}
        )
    assert eigene.status_code == 201
    assert fremd.status_code == 403
    assert "idempotent-replayed" not in fremd.headers
    async with db_session.session_scope() as db:
        eintraege = (await db.scalars(select(IdempotencyRecord))).all()
        assert len(eintraege) == 1
        assert eintraege[0].owner_hash not in anlage.kopf["Cookie"]
        eintraege[0].state = "laeuft"
        eintraege[0].status_code = None
    async with client_fuer(anlage.app) as client:
        laufend = await client.post(
            pfad, json={"name": "A"}, headers=anlage.kopf | {"Idempotency-Key": "k"}
        )
        ungueltig = await client.post(
            pfad, json={"name": "A"}, headers=anlage.kopf | {"Idempotency-Key": "mit leerzeichen"}
        )
    assert laufend.status_code == 409
    assert laufend.json()["error"]["code"] == "idempotenz_laeuft"
    assert laufend.headers["retry-after"] == "1"
    assert ungueltig.status_code == 422
    assert ungueltig.json()["error"]["fields"] == ["Idempotency-Key"]


@pytest.mark.db
async def test_idempotenz_beim_hochladen_vergleicht_nur_methode_und_pfad(anlage: Anlage) -> None:
    pfad = f"/api/v1/projects/{anlage.projekt_id}/photos"
    kopf = anlage.kopf | {"Idempotency-Key": "upload-7"}
    async with client_fuer(anlage.app) as client:
        erste = await client.post(
            pfad, files=[("files", ("wiese.jpg", jpeg_mit_exif()))], headers=kopf
        )
        zweite = await client.post(
            pfad, files=[("files", ("wiese.jpg", jpeg_mit_exif()))], headers=kopf
        )
        liste = await client.get(pfad, headers=anlage.kopf)
    assert erste.status_code == 201, erste.text
    assert zweite.status_code == 201
    assert zweite.headers["idempotent-replayed"] == "true"
    assert zweite.json() == erste.json()
    assert liste.headers["x-total-count"] == "1"


@pytest.mark.db
async def test_antworten_ab_500_werden_nicht_gespeichert(db: None) -> None:
    aufrufe: list[int] = []

    async def anwendung(scope: Any, receive: Any, send: Any) -> None:
        await receive()
        aufrufe.append(1)
        status = 503 if len(aufrufe) == 1 else 201
        await send({"type": "http.response.start", "status": status, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    mitte = idempotency.IdempotencyMiddleware(anwendung)
    transport = httpx.ASGITransport(app=mitte)
    kopf = {"X-Api-Key": "fbk_test", "Idempotency-Key": "neu"}
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as client:
        erste = await client.post("/api/v1/x", content=b"a", headers=kopf)
        zweite = await client.post("/api/v1/x", content=b"a", headers=kopf)
        dritte = await client.post("/api/v1/x", content=b"a", headers=kopf)
    assert [erste.status_code, zweite.status_code, dritte.status_code] == [503, 201, 201]
    assert dritte.headers["idempotent-replayed"] == "true"
    assert len(aufrufe) == 2


# --- Bedingte Abfragen und Seiten -----------------------------------------------------


@pytest.mark.db
async def test_etag_und_304(anlage: Anlage) -> None:
    pfad = f"/api/v1/projects/{anlage.projekt_id}/surveys"
    async with client_fuer(anlage.app) as client:
        erste = await client.get(pfad, headers=anlage.kopf)
        tag = erste.headers["etag"]
        gleich = await client.get(pfad, headers=anlage.kopf | {"If-None-Match": tag})
        liste = await client.get(pfad, headers=anlage.kopf | {"If-None-Match": f'"x", W/{tag}'})
        await client.post(pfad, json={"name": "Neu"}, headers=anlage.kopf)
        geaendert = await client.get(pfad, headers=anlage.kopf | {"If-None-Match": tag})
        fehler = await client.get("/api/v1/jobs/" + str(uuid.uuid4()), headers=anlage.kopf)
    assert erste.status_code == 200
    assert tag.startswith('"')
    assert len(tag) == 34
    assert gleich.status_code == 304
    assert gleich.content == b""
    assert gleich.headers["etag"] == tag
    assert "content-type" not in gleich.headers
    assert liste.status_code == 304
    assert geaendert.status_code == 200
    assert geaendert.headers["etag"] != tag
    assert fehler.status_code == 404
    assert "etag" not in fehler.headers


def test_if_none_match_regeln() -> None:
    assert matches(b"*", b'"a"')
    assert matches(b'"b", "a"', b'"a"')
    assert matches(b'W/"a"', b'"a"')
    assert not matches(b'"b"', b'"a"')


@pytest.mark.db
async def test_seiten_mit_gesamtzahl_und_naechstem_verweis(anlage: Anlage) -> None:
    await auftraege(anlage, 5)
    await auftraege(anlage, 2, kind="species")
    pfad = f"/api/v1/projects/{anlage.projekt_id}/jobs"
    async with client_fuer(anlage.app) as client:
        erste = await client.get(pfad, params={"limit": 3}, headers=anlage.kopf)
        weiter = erste.headers["link"].split(">", 1)[0].lstrip("<")
        zweite = await client.get(weiter, headers=anlage.kopf)
        letzte = await client.get(pfad, params={"limit": 3, "offset": 6}, headers=anlage.kopf)
        art = await client.get(pfad, params={"kind": "species"}, headers=anlage.kopf)
    assert erste.headers["x-total-count"] == "7"
    assert len(erste.json()) == 3
    assert weiter.startswith(pfad)
    assert "offset=3" in weiter
    assert "limit=3" in weiter
    assert {j["job_id"] for j in zweite.json()}.isdisjoint({j["job_id"] for j in erste.json()})
    assert "link" not in letzte.headers
    assert len(letzte.json()) == 1
    assert art.headers["x-total-count"] == "2"


@pytest.mark.db
async def test_fotos_lassen_sich_filtern(anlage: Anlage) -> None:
    pfad = f"/api/v1/projects/{anlage.projekt_id}/photos"
    async with client_fuer(anlage.app) as client:
        await client.post(
            pfad, files=[("files", ("wiese.jpg", jpeg_mit_exif()))], headers=anlage.kopf
        )
        alle = await client.get(pfad, headers=anlage.kopf)
        spaeter = await client.get(
            pfad, params={"since": "2999-01-01T00:00:00Z"}, headers=anlage.kopf
        )
        status = await client.get(pfad, params={"status": "FAILED"}, headers=anlage.kopf)
        falsch = await client.get(pfad, params={"status": "UNBEKANNT"}, headers=anlage.kopf)
    assert alle.headers["x-total-count"] == "1"
    assert spaeter.json() == []
    assert spaeter.headers["x-total-count"] == "0"
    assert status.headers["x-total-count"] == "0"
    assert falsch.status_code == 422


@pytest.mark.db
async def test_grenzfaelle_aus_den_vertragstests(anlage: Anlage) -> None:
    pfad = f"/api/v1/projects/{anlage.projekt_id}"
    async with client_fuer(anlage.app) as client:
        zahl = await client.get(f"{pfad}/photos", params={"since": "0.5"}, headers=anlage.kopf)
        gross = await client.get(f"{pfad}/jobs", params={"offset": 2**63}, headers=anlage.kopf)
        wahr = await client.patch(pfad, json={"prior_enabled": 0}, headers=anlage.kopf)
        methode = await client.request("OPTIONS", "/api/v1/projects", headers=anlage.kopf)
        nul = await client.get(f"{pfad}/jobs", params={"kind": "a\x00"}, headers=anlage.kopf)
        erzeugen = await client.delete(
            f"/api/v1/surveys/{uuid.uuid4()}/plots/generate", headers=anlage.kopf
        )
    assert zahl.status_code == 422
    assert gross.status_code == 422
    assert wahr.status_code == 422
    assert methode.status_code == 405
    assert methode.json()["error"]["code"] == "methode_nicht_erlaubt"
    assert methode.headers["allow"] == "GET, POST"
    assert nul.status_code == 422
    assert erzeugen.status_code == 405
    assert erzeugen.headers["allow"] == "POST"


# --- OpenAPI und Referenz -------------------------------------------------------------


def test_openapi_datei_ist_aktuell() -> None:
    """`docs/openapi.json` entsteht mit `make openapi` und entspricht der Anwendung."""
    datei = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"
    assert json.loads(datei.read_text(encoding="utf-8")) == baue_app().openapi(), (
        "docs/openapi.json ist veraltet, make openapi ausführen"
    )


def test_openapi_beschreibt_anmeldung_fehler_und_rechte() -> None:
    schema = baue_app().openapi()
    assert schema["openapi"] == "3.1.0"
    assert schema["info"]["license"]["identifier"] == "Apache-2.0"
    assert set(schema["components"]["securitySchemes"]) == {"schluessel", "traeger", "sitzung"}
    assert "HTTPValidationError" not in schema["components"]["schemas"]
    assert "Fehler" in schema["components"]["schemas"]
    analyse = schema["paths"]["/api/v1/photos/{photo_id}/species"]["post"]
    assert {"schluessel": []} in analyse["security"]
    assert analyse["x-feldblick-recht"] == "auftraege"
    assert analyse["responses"]["422"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/Fehler"
    }
    assert any(p["name"] == "Idempotency-Key" for p in analyse["parameters"])
    liste = schema["paths"]["/api/v1/projects/{project_id}/jobs"]["get"]
    assert "304" in liste["responses"]
    assert liste["x-feldblick-recht"] == "lesen"
    verwaltung = schema["paths"]["/api/v1/admin/accounts"]["get"]
    assert verwaltung["security"] == [{"sitzung": []}]
    assert verwaltung["x-feldblick-rolle"] == "admin"
    anmelden = schema["paths"]["/api/v1/auth/login"]["post"]
    assert anmelden["security"] == []
    namen = {t["name"] for t in schema["tags"]}
    benutzt = {t for item in schema["paths"].values() for op in item.values() for t in op["tags"]}
    assert benutzt <= namen


@pytest.mark.db
async def test_openapi_ist_oeffentlich_und_referenz_hat_eigene_richtlinie(db: None) -> None:
    app = baue_app()
    async with client_fuer(app) as client:
        schema = await client.get("/api/v1/openapi.json")
        seite = await client.get("/api/v1/docs")
        start = await client.get("/")
    assert schema.status_code == 200
    assert "etag" in schema.headers
    if (web_dist() / "referenz.html").is_file():
        assert seite.status_code == 200
        assert "rapi-doc" in seite.text
    else:
        assert seite.status_code == 404
    richtlinie = seite.headers["content-security-policy"]
    assert "style-src 'self' 'unsafe-inline'" in richtlinie
    assert "script-src 'self'" in richtlinie
    assert "unsafe-inline" not in start.headers["content-security-policy"]


# --- Webhooks --------------------------------------------------------------------


def test_signatur_und_pruefung() -> None:
    settings = einstellungen()
    kennung = uuid.uuid4()
    geheimnis = webhooks.secret(settings, kennung)
    assert geheimnis.startswith("whsec_")
    assert geheimnis == webhooks.secret(settings, kennung)
    assert geheimnis != webhooks.secret(settings, uuid.uuid4())
    kopf = webhooks.signature(geheimnis, 1_700_000_000, b'{"a":1}')
    assert kopf.startswith("t=1700000000,v1=")
    assert webhooks.verify(geheimnis, kopf, b'{"a":1}', now=1_700_000_100)
    assert not webhooks.verify(geheimnis, kopf, b'{"a":2}', now=1_700_000_100)
    assert not webhooks.verify(geheimnis, kopf, b'{"a":1}', now=1_700_000_301)
    assert not webhooks.verify("whsec_anders", kopf, b'{"a":1}', now=1_700_000_100)
    assert not webhooks.verify(geheimnis, "v1=abc", b'{"a":1}', now=1_700_000_100)


@pytest.mark.parametrize(
    ("adresse", "gilt"),
    [
        ("https://hooks.example.org/x", True),
        ("https://HOOKS.example.org/x?y=1", True),
        ("http://localhost:9000/x", True),
        ("http://hooks.example.org/x", False),
        ("https://andere.example.org/x", False),
        ("https://user:pw@hooks.example.org/x", False),
        ("https://hooks.example.org/x#teil", False),
        ("ftp://hooks.example.org/x", False),
        ("https://hooks.example.org.boese.test/x", False),
    ],
)
def test_ziele_nur_auf_freigegebenen_hosts(adresse: str, gilt: bool) -> None:
    settings = einstellungen(WEBHOOK_HOSTS="hooks.example.org,localhost")
    if gilt:
        assert webhooks.check_url(settings, adresse) == adresse
    else:
        with pytest.raises(webhooks.ValidationFailedError):
            webhooks.check_url(settings, adresse)


def test_webhook_hosts_werden_geprueft() -> None:
    settings = einstellungen(WEBHOOK_HOSTS="Hooks.Example.org, localhost,hooks.example.org")
    assert settings.webhook_hosts == ["hooks.example.org", "localhost"]
    with pytest.raises(ConfigurationError):
        einstellungen(WEBHOOK_HOSTS="https://hooks.example.org/")
    assert external.service_bases(settings)["webhooks"] == [
        "https://hooks.example.org/",
        "https://localhost/",
    ]


async def _webhook(app: FastAPI, kopf: dict[str, str], projekt_id: uuid.UUID) -> dict[str, Any]:
    async with client_fuer(app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{projekt_id}/webhooks",
            json={"url": ZIEL, "events": ["job.succeeded", "job.cancelled"]},
            headers=kopf,
        )
    assert antwort.status_code == 201, antwort.text
    return dict(antwort.json())


@pytest.mark.db
async def test_webhook_meldet_abgebrochenen_auftrag_mit_signatur(
    anlage: Anlage, empfaenger: Empfaenger
) -> None:
    hook = await _webhook(anlage.app, anlage.kopf, anlage.projekt_id)
    assert hook["events"] == ["job.cancelled", "job.succeeded"]
    (auftrag,) = await auftraege(anlage, 1)
    async with client_fuer(anlage.app) as client:
        abbruch = await client.post(f"/api/v1/jobs/{auftrag}/cancel", headers=anlage.kopf)
        liste = await client.get(
            f"/api/v1/projects/{anlage.projekt_id}/webhooks", headers=anlage.kopf
        )
    assert abbruch.status_code == 200
    assert "secret" not in liste.json()[0]
    assert await _app_aufgaben(anlage) == 1
    (anfrage,) = empfaenger.anfragen
    assert str(anfrage.url) == ZIEL
    assert anfrage.headers["feldblick-event"] == "job.cancelled"
    assert webhooks.verify(hook["secret"], anfrage.headers["feldblick-signature"], anfrage.content)
    inhalt = json.loads(anfrage.content)
    assert inhalt["job"]["id"] == str(auftrag)
    assert inhalt["job"]["status"] == "CANCELLED"
    assert inhalt["links"]["job"] == f"/api/v1/jobs/{auftrag}"
    assert "lat" not in anfrage.content.decode()
    assert "lon" not in anfrage.content.decode()
    async with client_fuer(anlage.app) as client:
        zustellungen = await client.get(
            f"/api/v1/webhooks/{hook['id']}/deliveries", headers=anlage.kopf
        )
    (zustellung,) = zustellungen.json()
    assert zustellung["status_code"] == 204
    assert zustellung["attempts"] == 1
    assert zustellung["delivered_at"] is not None
    assert anfrage.headers["feldblick-delivery"] == zustellung["id"]


@pytest.mark.db
async def test_webhook_wiederholt_nach_fehler(anlage: Anlage, empfaenger: Empfaenger) -> None:
    empfaenger.status = [500, 200]
    hook = await _webhook(anlage.app, anlage.kopf, anlage.projekt_id)
    async with client_fuer(anlage.app) as client:
        ping = await client.post(f"/api/v1/webhooks/{hook['id']}/ping", headers=anlage.kopf)
    assert ping.status_code == 202
    assert ping.json()["event"] == "ping"
    assert await _app_aufgaben(anlage) == 1
    async with db_session.session_scope() as db:
        zustellung = await db.get(WebhookDelivery, uuid.UUID(ping.json()["id"]))
        assert zustellung is not None
        assert (zustellung.attempts, zustellung.status_code) == (1, 500)
        assert zustellung.error == "status_500"
        job = await db.scalar(select(Job).where(Job.kind == webhooks.KIND))
        assert job is not None
        assert job.status is JobStatus.QUEUED
        assert job.attempts == 1
        job.run_after = await queue.db_now(db) - timedelta(seconds=1)
    assert await _app_aufgaben(anlage) == 1
    async with db_session.session_scope() as db:
        zustellung = await db.get(WebhookDelivery, uuid.UUID(ping.json()["id"]))
        assert zustellung is not None
        assert (zustellung.attempts, zustellung.status_code, zustellung.error) == (2, 200, None)
        assert zustellung.delivered_at is not None
    assert len(empfaenger.anfragen) == 2


@pytest.mark.db
async def test_abgeschalteter_dienst_stellt_nicht_zu(
    db: None, tmp_path: Path, empfaenger: Empfaenger
) -> None:
    settings = einstellungen(
        DATA_DIR=str(tmp_path),
        WEBHOOK_HOSTS="hooks.example.org",
        EXTERNAL_SERVICES="gbif",
    )
    app = baue_app(settings)
    person = await konto("aus@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Aus", [person])
    kopf = await sitzung(app, person)
    hook = await _webhook(app, kopf, eigenes.id)
    async with client_fuer(app) as client:
        await client.post(f"/api/v1/webhooks/{hook['id']}/ping", headers=kopf)
    assert await app_worker.run_one(settings, "app-test")
    assert empfaenger.anfragen == []
    async with db_session.session_scope() as db:
        job = await db.scalar(select(Job).where(Job.kind == webhooks.KIND))
        assert job is not None
        assert job.status is JobStatus.QUEUED


@pytest.mark.db
async def test_webhook_rechte_und_ziel(anlage: Anlage) -> None:
    fremd = await konto("fremd@example.org", [Role.CONTRIBUTOR])
    await projekt("Fremd", [fremd])
    mitglied = await konto("mitglied@example.org", [Role.CONTRIBUTOR])
    async with db_session.session_scope() as db:
        from feldblick.db.models import ProjectMember

        db.add(ProjectMember(project_id=anlage.projekt_id, account_id=mitglied.id))
    hook = await _webhook(anlage.app, anlage.kopf, anlage.projekt_id)
    mitglied_kopf = await sitzung(anlage.app, mitglied)
    fremd_kopf = await sitzung(anlage.app, fremd)
    lesend = await schluessel(mitglied, [anlage.projekt_id], ["lesen"])
    async with client_fuer(anlage.app) as client:
        falsches_ziel = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/webhooks",
            json={"url": "https://anderswo.example.org/"},
            headers=anlage.kopf,
        )
        fremdes = await client.delete(f"/api/v1/webhooks/{hook['id']}", headers=fremd_kopf)
        anderes_mitglied = await client.delete(
            f"/api/v1/webhooks/{hook['id']}", headers=mitglied_kopf
        )
        nur_lesen = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/webhooks", json={"url": ZIEL}, headers=lesend
        )
        sichtbar = await client.get(
            f"/api/v1/projects/{anlage.projekt_id}/webhooks", headers=mitglied_kopf
        )
        entfernt = await client.delete(f"/api/v1/webhooks/{hook['id']}", headers=anlage.kopf)
    assert falsches_ziel.status_code == 422
    assert falsches_ziel.json()["error"]["fields"] == ["url"]
    assert fremdes.status_code == 403
    assert anderes_mitglied.status_code == 403
    assert nur_lesen.status_code == 403
    assert sichtbar.json() == []
    assert entfernt.status_code == 204
    assert await _anzahl(Webhook) == 0


@pytest.mark.db
async def test_zustellungen_nur_fuer_passende_ereignisse(anlage: Anlage) -> None:
    await _webhook(anlage.app, anlage.kopf, anlage.projekt_id)
    async with db_session.session_scope() as db:
        job = await queue.enqueue(
            db, queue=Queue.CPU, kind="capture_kind", project_id=anlage.projekt_id
        )
        job.status = JobStatus.FAILED
        await webhooks.job_finished(db, job)
        job.status = JobStatus.SUCCEEDED
        await webhooks.job_finished(db, job)
        eigener = await queue.enqueue(
            db, queue=Queue.APP, kind=webhooks.KIND, project_id=anlage.projekt_id
        )
        eigener.status = JobStatus.SUCCEEDED
        await webhooks.job_finished(db, eigener)
    assert await _anzahl(WebhookDelivery) == 1


@pytest.mark.db
async def test_loeschfristen_fuer_schluessel_und_zustellungen(anlage: Anlage) -> None:
    hook = await _webhook(anlage.app, anlage.kopf, anlage.projekt_id)
    async with client_fuer(anlage.app) as client:
        await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/surveys",
            json={"name": "A"},
            headers=anlage.kopf | {"Idempotency-Key": "alt"},
        )
        await client.post(f"/api/v1/webhooks/{hook['id']}/ping", headers=anlage.kopf)
    async with db_session.session_scope() as db:
        jetzt = await queue.db_now(db)
        ergebnis = await retention.run(db, anlage.settings, jetzt + timedelta(days=400))
    assert ergebnis.idempotency_keys == 1
    assert ergebnis.webhook_deliveries == 1
    assert await _anzahl(IdempotencyRecord) == 0
