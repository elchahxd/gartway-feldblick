"""Gemeinsamer Client, GBIF, GloBI und EoL gegen die Dienst-Attrappen mit Aufzeichnungen."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select

from dienst_attrappen import Dienste
from feldblick import __version__, external
from feldblick import worker as app_worker
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import AuditEvent, Evidence, ExternalCache, Role, Taxon, TaxonSource
from feldblick.external import eol, globi, transport
from feldblick.external import gbif as gbif_api
from feldblick.taxa import info

from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage


@pytest.fixture
def dienste(monkeypatch: pytest.MonkeyPatch) -> Iterator[Dienste]:
    monkeypatch.setattr(transport, "BACKOFF_SECONDS", 0.0)
    monkeypatch.setattr(transport, "HOST_LIMITS", {})
    monkeypatch.setattr(transport, "DEFAULT_LIMIT", transport.HostLimit(4, 0.0))
    attrappe = Dienste()
    vorher = external.TRANSPORT
    external.TRANSPORT = attrappe.transport()
    yield attrappe
    external.TRANSPORT = vorher


# --- Client ----------------------------------------------------------------------


def test_grenzen_der_dienste() -> None:
    assert transport.limit_for("api.gbif.org") == transport.HostLimit(4, 0.05)
    assert transport.limit_for("eol.org").interval_seconds == 0.5
    assert transport.limit_for("unbekannt.example") == transport.DEFAULT_LIMIT


async def test_user_agent_und_zeitgrenzen(dienste: Dienste) -> None:
    async with external.client() as http:
        await http.get("https://eol.org/api/pages/1.0/482128.json")
        assert http.timeout.connect == 10.0
        assert http.timeout.read == 30.0
        assert http.follow_redirects is False
    (anfrage,) = dienste.anfragen
    assert anfrage.headers["user-agent"] == external.USER_AGENT


def test_user_agent_nennt_den_kontakt_des_betreibers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BETREIBER_KONTAKT", raising=False)
    assert external.user_agent() == f"Feldblick/{__version__} ({external.PROJEKT})"
    assert "gartway.de" not in external.user_agent()
    monkeypatch.setenv("BETREIBER_KONTAKT", " betrieb@example.org\n")
    assert (
        external.user_agent()
        == f"Feldblick/{__version__} (betrieb@example.org; {external.PROJEKT})"
    )


async def test_begrenzung_je_host(dienste: Dienste, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(
        transport.HOST_LIMITS, "eol.org", transport.HostLimit(concurrent=2, interval_seconds=0.0)
    )
    monkeypatch.setitem(
        transport.HOST_LIMITS,
        "api.gbif.org",
        transport.HostLimit(concurrent=1, interval_seconds=0.05),
    )
    dienste.verzoegerung = 0.02
    async with external.client() as http:
        await asyncio.gather(
            *(http.get("https://eol.org/api/pages/1.0/482128.json") for _ in range(6))
        )
        start = asyncio.get_running_loop().time()
        await asyncio.gather(
            *(http.get("https://api.gbif.org/v1/species/3117424") for _ in range(3))
        )
        dauer = asyncio.get_running_loop().time() - start
    assert dienste.hoechstens["eol.org"] == 2
    assert dienste.hoechstens["api.gbif.org"] == 1
    # Drei Anfragen mit 50 ms Mindestabstand brauchen mindestens 100 ms.
    assert dauer >= 0.1


async def test_wiederholung_bei_vorubergehenden_fehlern(dienste: Dienste) -> None:
    dienste.fehler_vorab["eol.org"] = 2
    async with external.client() as http:
        antwort = await http.get("https://eol.org/api/pages/1.0/482128.json")
    assert antwort.status_code == 200
    assert dienste.hosts().count("eol.org") == 3

    dienste.anfragen.clear()
    dienste.fehler_vorab["eol.org"] = 5
    async with external.client() as http:
        antwort = await http.get("https://eol.org/api/pages/1.0/482128.json")
    assert antwort.status_code == 503
    assert len(dienste.anfragen) == transport.MAX_ATTEMPTS

    dienste.anfragen.clear()
    dienste.aus.add("eol.org")
    async with external.client() as http:
        with pytest.raises(httpx.ConnectError):
            await http.get("https://eol.org/api/pages/1.0/482128.json")
    assert len(dienste.anfragen) == transport.MAX_ATTEMPTS

    dienste.anfragen.clear()
    dienste.status["api.gbif.org"] = 404
    async with external.client() as http:
        antwort = await http.get("https://api.gbif.org/v1/species/1")
    assert antwort.status_code == 404
    assert len(dienste.anfragen) == 1


def test_pause_beachtet_retry_after() -> None:
    antwort = httpx.Response(429, headers={"retry-after": "3"})
    assert transport._pause(1, antwort) >= 3.0
    lang = httpx.Response(429, headers={"retry-after": "600"})
    assert transport._pause(1, lang) == transport.MAX_PAUSE_SECONDS


# --- Auswertung der Antworten -----------------------------------------------------


def _aufzeichnung(pfad: str) -> Any:
    import json

    from dienst_attrappen import DATEN

    return json.loads((DATEN / pfad).read_text("utf-8"))


def test_gbif_namen_und_klassifikation() -> None:
    namen = gbif_api.names_by_language(_aufzeichnung("gbif/volksnamen-3117424.json"))
    assert namen["de"][0] == "Gänseblümchen"
    assert "Ausdauerndes Gänseblümchen" in namen["de"]
    assert len(namen["de"]) <= 5
    assert "English daisy" in namen["en"]
    klassen = gbif_api.classification(_aufzeichnung("gbif/match-bellis-perennis.json"))
    assert klassen["family"] == "Asteraceae"
    assert klassen["class"] == "Magnoliopsida"


def test_globi_nach_partnertaxon_zusammengefasst() -> None:
    inhalt = _aufzeichnung("globi/bellis-perennis-pollinatedBy.json")
    zusammen = globi.summarize(inhalt, "pollinatedBy")
    assert zusammen["bezeichnung"] == {"de": "bestäubt von", "en": "pollinated by"}
    assert zusammen["nachweise"] == len(inhalt["data"])
    anzahl = [p["nachweise"] for p in zusammen["partner"]]
    assert anzahl == sorted(anzahl, reverse=True)
    assert sum(anzahl) <= zusammen["nachweise"]
    mit_studie = [p for p in zusammen["partner"] if p["studien"]]
    assert mit_studie, "Die Aufzeichnung enthält Quellenangaben der Studien"
    assert all(len(p["studien"]) <= globi.MAX_STUDIES for p in zusammen["partner"])


def test_eol_seite_nur_mit_zugelassenen_lizenzen() -> None:
    seite = eol.summarize_page(_aufzeichnung("eol/seite-482128.json"))
    assert seite["wissenschaftlicher_name"].startswith("Arnica montana")
    assert seite["texte"] == []
    assert seite["texte_ausgeschlossen"] > 0
    erlaubt = eol.summarize_page(
        {
            "dataObjects": [
                {
                    "dataType": "http://purl.org/dc/dcmitype/Text",
                    "license": "http://creativecommons.org/licenses/by/4.0/",
                    "language": "de",
                    "title": "Kurzbeschreibung",
                    "description": "<p>Eine <b>Testbeschreibung</b> &amp; mehr.</p>",
                }
            ]
        }
    )
    assert erlaubt["texte"][0]["text"] == "Eine Testbeschreibung & mehr."
    assert erlaubt["texte"][0]["lizenz"] == "CC BY 4.0"
    suche = _aufzeichnung("eol/suche-arnica-montana.json")
    assert eol.page_id(suche, "Arnica montana") == 482128


# --- Aufgabe mit Datenbank ---------------------------------------------------------


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings)
    person = await konto("taxa@example.org", [Role.CONTRIBUTOR, Role.REVIEWER])
    eigenes = await projekt("Taxa", [person])
    kopf = await sitzung(app, person)
    return Anlage(app, settings, kopf, eigenes.id, httpx.ASGITransport(app=app))


async def _taxon(name: str, gbif_key: int | None = None) -> int:
    async with db_session.session_scope() as db:
        taxon = Taxon(scientific_name=name, canonical_name=name, rank="SPECIES", gbif_key=gbif_key)
        db.add(taxon)
        await db.flush()
        return taxon.id


async def _app_aufgaben(anlage: Anlage) -> int:
    anzahl = 0
    while await app_worker.run_one(anlage.settings, "app-test"):
        anzahl += 1
    return anzahl


async def _info(anlage: Anlage, taxon_id: int) -> dict[str, Any]:
    async with client_fuer(anlage.app) as client:
        antwort = await client.get(f"/api/v1/taxa/{taxon_id}/info", headers=anlage.kopf)
    assert antwort.status_code == 200, antwort.text
    return dict(antwort.json())


async def _anfordern(anlage: Anlage, taxon_id: int) -> None:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(f"/api/v1/taxa/{taxon_id}/info", headers=anlage.kopf)
    assert antwort.status_code == 202, antwort.text


@pytest.mark.db
async def test_taxoninformationen_aus_drei_diensten(anlage: Anlage, dienste: Dienste) -> None:
    taxon_id = await _taxon("Arnica montana")
    await _anfordern(anlage, taxon_id)
    assert (await _info(anlage, taxon_id))["open_job"]["status"] == "QUEUED"
    assert await _app_aufgaben(anlage) == 1
    daten = await _info(anlage, taxon_id)
    assert daten["open_job"] is None

    gbif = daten["sources"]["gbif"]
    assert gbif["status"] == "ok"
    assert gbif["summary"]["abgleich"]["art"] == "EXACT"
    assert gbif["summary"]["schluessel"] == 5405976
    assert gbif["summary"]["gefaehrdung"] == {
        "code": "LC",
        "kategorie": "LEAST_CONCERN",
        "angabe": "laut IUCN Red List, über GBIF",
    }
    assert gbif["summary"]["artseite"] == "https://www.gbif.org/species/5405976"
    belege = {b["title"]: b for b in gbif["evidence"]}
    assert set(belege) == {
        "Namensabgleich Arnica montana",
        "Artseite Arnica montana",
        "Volksnamen Arnica montana",
        "Gefährdungskategorie Arnica montana",
    }
    artseite = belege["Artseite Arnica montana"]
    assert artseite["license"] == "CC BY 4.0"
    assert artseite["citation"].startswith("GBIF.org (")
    assert "https://api.gbif.org/v1/species/5405976" in artseite["citation"]
    assert "10.15468/39omei" in artseite["citation"]
    assert len(artseite["sha256"]) == 64
    assert "10.15468/0qnb58" in belege["Gefährdungskategorie Arnica montana"]["citation"]

    interaktionen = daten["sources"]["globi"]
    assert interaktionen["status"] == "ok"
    arten = [g["art"] for g in interaktionen["summary"]["interaktionen"]]
    assert arten == ["pollinatedBy", "visitedBy", "eatenBy", "hasParasite"]
    assert len(interaktionen["evidence"]) == 4
    assert "10.1016/j.ecoinf.2014.08.005" in interaktionen["evidence"][0]["citation"]

    seite = daten["sources"]["eol"]
    assert seite["status"] == "ok"
    assert seite["summary"]["seite"] == 482128
    assert seite["summary"]["adresse"] == "https://eol.org/pages/482128"
    assert seite["evidence"][0]["license"] == "nur Verweis"

    async with client_fuer(anlage.app) as client:
        beleg = await client.get(f"/api/v1/evidence/{artseite['id']}", headers=anlage.kopf)
    assert beleg.status_code == 200, beleg.text
    assert beleg.json()["content"]["abfrage"] == "https://api.gbif.org/v1/species/5405976"
    assert beleg.json()["project_id"] is None

    taxon = daten["taxon"]
    assert taxon["gbif_key"] == 5405976
    assert taxon["iucn_category"] == "LC"
    assert taxon["name_de"]
    hosts = set(dienste.hosts())
    assert hosts == {"api.gbif.org", "api.globalbioticinteractions.org", "eol.org"}
    for anfrage in dienste.anfragen:
        assert "lat" not in anfrage.url.params
        assert "geoDistance" not in anfrage.url.params

    # Ein zweiter Lauf kommt vollständig aus dem Zwischenspeicher.
    vorher = len(dienste.anfragen)
    await _anfordern(anlage, taxon_id)
    await _app_aufgaben(anlage)
    assert len(dienste.anfragen) == vorher
    async with db_session.session_scope() as db:
        assert await db.scalar(select(func.count()).select_from(TaxonSource)) == 3
        belege_gesamt = await db.scalar(select(func.count()).select_from(Evidence))
        assert belege_gesamt == 4 + 4 + 1


@pytest.mark.db
async def test_offline_abgeschaltet_und_ausfall(
    anlage: Anlage, dienste: Dienste, tmp_path: Path
) -> None:
    taxon_id = await _taxon("Bellis perennis", gbif_key=3117424)
    async with db_session.session_scope() as db:
        taxon = await db.get(Taxon, taxon_id)
        assert taxon is not None
        nur_gbif = einstellungen(DATA_DIR=str(tmp_path), EXTERNAL_SERVICES="gbif")
        async with external.client() as http:
            stand = await info.collect(db, nur_gbif, http, taxon, 30)
    assert stand == {"gbif": "ok", "globi": "abgeschaltet", "eol": "abgeschaltet"}
    assert set(dienste.hosts()) == {"api.gbif.org"}
    assert not any("match" in a.url.path for a in dienste.anfragen), "Schlüssel war bekannt"

    # Offline kommt GBIF aus dem Zwischenspeicher, die übrigen Dienste fehlen dort.
    dienste.anfragen.clear()
    async with db_session.session_scope() as db:
        taxon = await db.get(Taxon, taxon_id)
        assert taxon is not None
        offline = einstellungen(DATA_DIR=str(tmp_path), OFFLINE_MODE="true")
        async with external.client() as http:
            stand = await info.collect(db, offline, http, taxon, 30)
    assert stand == {"gbif": "ok", "globi": "abgeschaltet", "eol": "abgeschaltet"}
    assert dienste.anfragen == []

    # Fällt GloBI aus, bleiben GBIF und EoL nutzbar.
    dienste.aus.add("api.globalbioticinteractions.org")
    async with db_session.session_scope() as db:
        taxon = await db.get(Taxon, taxon_id)
        assert taxon is not None
        async with external.client() as http:
            stand = await info.collect(db, anlage.settings, http, taxon, 30)
        zeile = await db.scalar(
            select(TaxonSource).where(
                TaxonSource.taxon_id == taxon_id, TaxonSource.service == "globi"
            )
        )
        assert zeile is not None
        assert zeile.evidence_ids == []
    assert stand == {"gbif": "ok", "globi": "nicht_erreichbar", "eol": "ok"}
    globi_anfragen = dienste.hosts().count("api.globalbioticinteractions.org")
    assert globi_anfragen == len(globi.INTERACTIONS) * transport.MAX_ATTEMPTS

    unbekannt = await _taxon("Planta inventa")
    async with db_session.session_scope() as db:
        taxon = await db.get(Taxon, unbekannt)
        assert taxon is not None
        async with external.client() as http:
            stand = await info.collect(db, anlage.settings, http, taxon, 30)
        assert taxon.gbif_key is None
    assert stand["gbif"] == "kein_treffer"
    assert stand["eol"] == "kein_treffer"


@pytest.mark.db
async def test_systemstatus_der_dienste(anlage: Anlage, dienste: Dienste) -> None:
    admin = await konto("admin@example.org", [Role.ADMIN])
    kopf = await sitzung(anlage.app, admin)
    taxon_id = await _taxon("Bellis perennis", gbif_key=3117424)
    await _anfordern(anlage, taxon_id)
    await _app_aufgaben(anlage)
    async with client_fuer(anlage.app) as client:
        antwort = await client.get("/api/v1/operations/services", headers=kopf)
        verboten = await client.get("/api/v1/operations/services", headers=anlage.kopf)
    assert antwort.status_code == 200, antwort.text
    assert verboten.status_code == 403
    assert antwort.json()["offline"] is False
    dienste_liste = {d["name"]: d for d in antwort.json()["services"]}
    assert set(dienste_liste) == {
        "gbif",
        "globi",
        "eol",
        "worldcover",
        "basemap",
        "basemap_world",
        "bfn",
        "webhooks",
    }
    assert dienste_liste["webhooks"]["hosts"] == []
    # Die zweite Grundkarte ist ein eigener Dienst und ohne Freigabe aus.
    welt = dienste_liste["basemap_world"]
    assert welt["configured"] is False
    assert welt["enabled"] is False
    assert welt["switched_off"] is False
    assert welt["purpose"]["de"]
    assert welt["sends"]["de"] == "Kartenausschnitt der Ansicht"
    assert [h["host"] for h in welt["hosts"]] == ["sgx.geodatenzentrum.de"]
    gbif = dienste_liste["gbif"]
    assert gbif["enabled"] is True
    assert gbif["configured"] is True
    assert gbif["switched_off"] is False
    assert gbif["probe"] is None
    assert gbif["purpose"]["de"]
    assert gbif["sends"]["de"] == "Mitte einer Rasterzelle oder wissenschaftliche Namen"
    assert gbif["hosts"][0]["host"] == "api.gbif.org"
    assert gbif["cache_entries"] == 3
    assert gbif["last_retrieved_at"] is not None
    assert dienste_liste["bfn"]["cache_entries"] == 0
    async with db_session.session_scope() as db:
        gesamt = await db.scalar(select(func.count()).select_from(ExternalCache))
    assert gesamt == sum(d["cache_entries"] for d in dienste_liste.values())


@pytest.mark.db
async def test_schalter_zur_laufzeit_und_offline(anlage: Anlage, dienste: Dienste) -> None:
    admin = await konto("admin@example.org", [Role.ADMIN])
    kopf = await sitzung(anlage.app, admin)
    taxon_id = await _taxon("Bellis perennis", gbif_key=3117424)
    async with client_fuer(anlage.app) as client:
        aus = await client.put(
            "/api/v1/operations/services/gbif", json={"enabled": False}, headers=kopf
        )
        assert aus.status_code == 200, aus.text
        gbif = next(d for d in aus.json()["services"] if d["name"] == "gbif")
        assert gbif["switched_off"] is True
        assert gbif["enabled"] is False
        instanz = (await client.get("/api/v1/interface/instance")).json()
        # Neben dem abgeschalteten Dienst steht die zweite Grundkarte, die nicht freigegeben ist.
        assert instanz["services_off"] == ["gbif", "basemap_world"]
        assert instanz["offline"] is False
        unbekannt = await client.put(
            "/api/v1/operations/services/fremd", json={"enabled": False}, headers=kopf
        )
        assert unbekannt.status_code == 404
        verboten = await client.put(
            "/api/v1/operations/services/gbif", json={"enabled": True}, headers=anlage.kopf
        )
        assert verboten.status_code == 403
    async with db_session.session_scope() as db:
        taxon = await db.get(Taxon, taxon_id)
        assert taxon is not None
        async with external.client() as http:
            stand = await info.collect(db, anlage.settings, http, taxon, 30)
    assert stand["gbif"] == "abgeschaltet"
    assert "api.gbif.org" not in dienste.hosts()

    # Offline gilt für alle Dienste, auch für die Grundkarte im Browser.
    dienste.anfragen.clear()
    async with client_fuer(anlage.app) as client:
        zu = await client.put(
            "/api/v1/operations/services/gbif", json={"enabled": True}, headers=kopf
        )
        assert zu.status_code == 200
        offline = await client.put(
            "/api/v1/operations/offline", json={"offline": True}, headers=kopf
        )
        assert offline.json()["offline"] is True
        assert not any(d["enabled"] for d in offline.json()["services"])
        instanz = (await client.get("/api/v1/interface/instance")).json()
        assert instanz["offline"] is True
        assert instanz["basemap"]["enabled"] is False
        assert set(instanz["services_off"]) == {
            "gbif",
            "globi",
            "eol",
            "worldcover",
            "basemap",
            "basemap_world",
            "bfn",
            "webhooks",
        }
        pruefung = await client.post("/api/v1/operations/services/gbif/probe", headers=kopf)
        assert next(d for d in pruefung.json()["services"] if d["name"] == "gbif")["probe"] is None
    async with db_session.session_scope() as db:
        taxon = await db.get(Taxon, taxon_id)
        assert taxon is not None
        async with external.client() as http:
            stand = await info.collect(db, anlage.settings, http, taxon, 30)
    assert dienste.anfragen == []
    async with client_fuer(anlage.app) as client:
        zurueck = await client.put(
            "/api/v1/operations/offline", json={"offline": False}, headers=kopf
        )
        assert zurueck.json()["offline"] is False
        pruefung = await client.post("/api/v1/operations/services/eol/probe", headers=kopf)
    probe = next(d for d in pruefung.json()["services"] if d["name"] == "eol")["probe"]
    assert probe["ok"] is True
    assert probe["host"] == "eol.org"
    assert probe["latency_ms"] >= 0
    (anfrage,) = dienste.anfragen
    assert anfrage.method == "HEAD"
    assert anfrage.url.path == "/"
    async with db_session.session_scope() as db:
        aktionen = (
            await db.scalars(
                select(AuditEvent.action).where(AuditEvent.action == "dienst.schalten")
            )
        ).all()
    assert len(aktionen) == 4
