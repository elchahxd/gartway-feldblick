"""Grundkarte der Oberfläche: Gebiet, zweite Grundkarte außerhalb davon und Namensnennung."""

from __future__ import annotations

import itertools
import json
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from feldblick.config import (
    BASEMAP_WORLD_URL,
    DEFAULT_SERVICES,
    KNOWN_SERVICES,
    TIMEZONE,
    ConfigurationError,
    parse_settings,
)
from feldblick.db.models import Role
from feldblick.external import SERVICES
from feldblick.geo import basemap, coverage
from feldblick.server.static import content_security_policy

from .hilfen import BASIS, baue_app, client_fuer, einstellungen, konto, sitzung

BKG = "https://sgx.geodatenzentrum.de"
EIGENE_KARTE = "https://karten.example.org/{z}/{x}/{y}.png"

# Mittelpunkte der Demo-Erhebungen und Orte am Rand des Gebiets.
LEIPZIG = (12.37, 51.34)
EINDHOVEN = (5.47, 51.44)
SAN_JOAQUIN = (-119.73, 37.11)


def _enthaelt(geometrie: dict[str, Any], punkt: tuple[float, float]) -> bool:
    """Punkt im Multipolygon nach der Strahlmethode, Löcher zählen als außen."""
    x, y = punkt

    def im_ring(ring: list[list[float]]) -> bool:
        innen = False
        for (x1, y1), (x2, y2) in itertools.pairwise(ring):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                innen = not innen
        return innen

    return any(
        im_ring(polygon[0]) and not any(im_ring(loch) for loch in polygon[1:])
        for polygon in geometrie["coordinates"]
    )


def _fehler(**abweichungen: str) -> str:
    with pytest.raises(ConfigurationError) as fehler:
        parse_settings(BASIS | abweichungen, resolver=lambda _h: [])
    return "\n".join(fehler.value.messages)


# --- Gebiet der Grundkarte -------------------------------------------------------------------


def test_umriss_deutschlands_deckt_das_land_und_nicht_die_nachbarn() -> None:
    gebiet = coverage.germany()
    assert gebiet.region == "deutschland"
    assert gebiet.geometry["type"] == "MultiPolygon"
    punkte = sum(len(ring) for polygon in gebiet.geometry["coordinates"] for ring in polygon)
    assert 1000 < punkte <= coverage.MAX_POINTS
    for ort in (
        LEIPZIG,
        (9.99, 53.55),
        (11.58, 48.14),
        (6.96, 50.94),
        (13.4, 52.52),
        (7.89, 54.18),
    ):
        assert _enthaelt(gebiet.geometry, ort), ort
    for ort in (
        EINDHOVEN,
        SAN_JOAQUIN,
        (4.9, 52.37),
        (16.37, 48.21),
        (8.54, 47.37),
        (14.55, 53.43),
    ):
        assert not _enthaelt(gebiet.geometry, ort), ort
    # Die Quelle des Umrisses steht in der Datei, mit Lizenz.
    datei = json.loads(coverage.GERMANY_FILE.read_text(encoding="utf-8"))
    assert "dl-de/by-2-0" in datei["properties"]["quelle"]
    assert coverage.GERMANY_FILE.stat().st_size < 100_000


def test_gebiet_folgt_der_grundkarte_und_der_einstellung(tmp_path: Path) -> None:
    de = f"{BKG}/gdz_basemapde_vektor/styles/bm_web_col.json"
    # Ohne Angabe gilt der Umriss Deutschlands nur für basemap.de.
    assert coverage.resolve(None, de) == coverage.germany()
    assert coverage.resolve("", de) == coverage.germany()
    assert coverage.resolve(None, "https://karten.example.org/stil.json") is None
    assert coverage.resolve(None, "pmtiles:///daten/karte.pmtiles") is None
    assert coverage.resolve("welt", de) is None
    assert coverage.resolve(" Deutschland ", "https://karten.example.org/stil.json") is not None

    rechteck = coverage.resolve("5.8, 47.2, 15.1, 55.1", de)
    assert rechteck is not None
    assert rechteck.region == "eigene"
    [[ring]] = rechteck.geometry["coordinates"]
    assert ring == [[5.8, 47.2], [15.1, 47.2], [15.1, 55.1], [5.8, 55.1], [5.8, 47.2]]

    datei = tmp_path / "gebiet.geojson"
    ring = [[4.0, 50.0], [6.0, 50.0], [6.0, 52.0], [4.0, 52.0], [4.0, 50.0]]
    for inhalt in (
        {"type": "Polygon", "coordinates": [ring]},
        {
            "type": "Feature",
            "properties": {},
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        },
        {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "geometry": {"type": "MultiPolygon", "coordinates": [[ring]]}}
            ],
        },
    ):
        datei.write_text(json.dumps(inhalt), encoding="utf-8")
        eigene = coverage.resolve(str(datei), de)
        assert eigene is not None
        assert eigene.region == "eigene"
        assert eigene.geometry == {"type": "MultiPolygon", "coordinates": [[ring]]}
        assert _enthaelt(eigene.geometry, EINDHOVEN)
        assert not _enthaelt(eigene.geometry, LEIPZIG)


@pytest.mark.parametrize(
    "inhalt",
    [
        "kein json",
        json.dumps({"type": "Point", "coordinates": [1, 2]}),
        json.dumps({"type": "Polygon", "coordinates": []}),
        json.dumps({"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1]]]}),
        json.dumps({"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1]]]}),
        json.dumps({"type": "Polygon", "coordinates": [[[0, 0], [200, 0], [200, 1], [0, 0]]]}),
        json.dumps({"type": "Polygon", "coordinates": [[[0, 0], ["a", 0], [1, 1], [0, 0]]]}),
        json.dumps({"type": "Polygon", "coordinates": [[[0, 0], [True, 0], [1, 1], [0, 0]]]}),
        json.dumps({"type": "FeatureCollection", "features": []}),
    ],
)
def test_ungueltiges_gebiet_nennt_die_variable_ohne_inhalt(tmp_path: Path, inhalt: str) -> None:
    datei = tmp_path / "gebiet.geojson"
    datei.write_text(inhalt, encoding="utf-8")
    meldung = _fehler(BASEMAP_COVERAGE=str(datei))
    assert "BASEMAP_COVERAGE" in meldung
    assert str(datei) not in meldung
    assert "kein json" not in meldung


def test_gebiet_mit_falschen_grenzen_oder_zu_gross(tmp_path: Path) -> None:
    for wert in (
        "15,47,5,55",
        "5,47,15,95",
        "-190,0,10,10",
        str(tmp_path / "fehlt.geojson"),
        str(tmp_path),
    ):
        assert "BASEMAP_COVERAGE" in _fehler(BASEMAP_COVERAGE=wert)
    # Mehr Punkte, als der Browser bei jeder Bewegung der Karte prüfen soll.
    viele = [[i / 1000, 0.0] for i in range(coverage.MAX_POINTS)] + [[0.0, 1.0], [0.0, 0.0]]
    datei = tmp_path / "viele.geojson"
    datei.write_text(json.dumps({"type": "Polygon", "coordinates": [viele]}), encoding="utf-8")
    meldung = _fehler(BASEMAP_COVERAGE=str(datei))
    assert "BASEMAP_COVERAGE" in meldung
    assert str(coverage.MAX_POINTS) in meldung.replace(".", "").replace(" ", "")


# --- Dienst der zweiten Grundkarte -----------------------------------------------------------


def test_zweite_grundkarte_ist_bekannt_aber_voreingestellt_aus() -> None:
    assert "basemap_world" in KNOWN_SERVICES
    assert "basemap_world" not in DEFAULT_SERVICES
    assert "basemap" in DEFAULT_SERVICES
    standard = einstellungen()
    assert not standard.service_enabled("basemap_world")
    assert standard.service_enabled("basemap")
    assert standard.basemap_world_url == BASEMAP_WORLD_URL
    assert BASEMAP_WORLD_URL.startswith(f"{BKG}/gdz_basemapworld_vektor/")
    frei = einstellungen(EXTERNAL_SERVICES="gbif,basemap,basemap_world")
    assert frei.service_enabled("basemap_world")
    # Der Systemstatus nennt Zweck, gesendete Daten und Lizenz wie bei jedem Dienst.
    dienst = next(d for d in SERVICES if d.name == "basemap_world")
    assert dienst.purpose_de
    assert dienst.purpose_en
    assert dienst.sends_de == "Kartenausschnitt der Ansicht"
    assert "ODbL" in dienst.license


def test_eigene_zweite_grundkarte_braucht_namensnennung_und_ganze_vorlage() -> None:
    frei = {"EXTERNAL_SERVICES": "basemap,basemap_world", "BASEMAP_WORLD_URL": EIGENE_KARTE}
    meldung = _fehler(**frei)
    assert "BASEMAP_WORLD_ATTRIBUTION fehlt" in meldung
    assert "karten.example.org" not in meldung
    mit = einstellungen(**frei, BASEMAP_WORLD_ATTRIBUTION="© Kartendienst ({jahr})")
    assert mit.basemap_world_url == EIGENE_KARTE
    # Ohne Freigabe des Dienstes stört die fehlende Namensnennung nicht.
    assert not einstellungen(BASEMAP_WORLD_URL=EIGENE_KARTE).basemap_world_attribution
    for unvollstaendig in (
        "https://karten.example.org/{z}/{x}.png",
        "https://karten.example.org/{y}",
    ):
        assert "BASEMAP_WORLD_URL" in _fehler(BASEMAP_WORLD_URL=unvollstaendig)
    assert "BASEMAP_WORLD_URL" in _fehler(BASEMAP_WORLD_URL="ftp://karten.example.org/stil.json")
    assert "BASEMAP_WORLD_MAXZOOM" in _fehler(BASEMAP_WORLD_MAXZOOM="30")
    assert basemap.world_kind(EIGENE_KARTE) == "raster"
    assert basemap.world_kind(BASEMAP_WORLD_URL) == "style"


def test_browser_darf_die_zweite_grundkarte_nur_nach_freigabe_laden() -> None:
    andere = {"BASEMAP_WORLD_URL": EIGENE_KARTE, "BASEMAP_WORLD_ATTRIBUTION": "© Kartendienst"}
    ohne = einstellungen(**andere)
    assert basemap.origins(ohne) == [BKG]
    mit = einstellungen(**andere, EXTERNAL_SERVICES="basemap,basemap_world")
    assert basemap.origins(mit) == [BKG, "https://karten.example.org"]
    # Offline lädt der Browser sie nicht, und basemap.world liegt beim selben Anbieter.
    offline = einstellungen(
        **andere, EXTERNAL_SERVICES="basemap,basemap_world", OFFLINE_MODE="true"
    )
    assert basemap.origins(offline) == [BKG]
    assert basemap.origins(einstellungen(EXTERNAL_SERVICES="basemap,basemap_world")) == [BKG]
    lokal = einstellungen(BASEMAP_URL="pmtiles:///daten/karte.pmtiles")
    assert basemap.origins(lokal) == []

    richtlinie = content_security_policy(" ".join(basemap.origins(mit)))
    for abschnitt in ("img-src", "connect-src"):
        teil = next(t for t in richtlinie.split(";") if t.strip().startswith(abschnitt))
        assert BKG in teil
        assert "https://karten.example.org" in teil
    assert "karten.example.org" not in content_security_policy(" ".join(basemap.origins(ohne)))


@pytest.mark.db
async def test_kopfzeile_der_anwendung_folgt_der_freigabe(db: None) -> None:
    andere = {"BASEMAP_WORLD_URL": EIGENE_KARTE, "BASEMAP_WORLD_ATTRIBUTION": "© Kartendienst"}
    for dienste, erwartet in (("basemap", False), ("basemap,basemap_world", True)):
        app = baue_app(einstellungen(**andere, EXTERNAL_SERVICES=dienste))
        async with client_fuer(app) as client:
            antwort = await client.get("/health/live")
        richtlinie = antwort.headers["content-security-policy"]
        assert ("https://karten.example.org" in richtlinie) is erwartet
        assert BKG in richtlinie


# --- Namensnennung ---------------------------------------------------------------------------


def test_namensnennung_mit_verweisen_und_jahr() -> None:
    de = basemap.attribution(basemap.BASEMAP_DE, 2026)
    assert de.text == "© GeoBasis-DE / BKG (2026) CC BY 4.0"
    assert [(v.text, v.url) for v in de.links] == [
        ("BKG", "https://www.bkg.bund.de"),
        ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"),
    ]
    welt = basemap.attribution(basemap.BASEMAP_WORLD, 2027)
    assert welt.text == (
        "© basemap.de / BKG (2027) CC BY 4.0, außerhalb Deutschlands "
        "© Open Street Map Mitwirkende ODbL v. 1.0, © OpenMapTiles, Datenquellen"
    )
    assert [v.text for v in welt.links] == ["BKG", "CC BY 4.0", "ODbL v. 1.0", "Datenquellen"]
    assert welt.links[2].url == "https://opendatacommons.org/licenses/odbl/1-0/"
    assert welt.links[3].url.startswith(f"{BKG}/web_public/gdz/lizenz/")
    englisch = basemap.attribution(basemap.BASEMAP_WORLD_EN, 2027)
    assert "outside Germany © OpenStreetMap contributors ODbL v. 1.0" in englisch.text
    assert [v.url for v in englisch.links] == [v.url for v in welt.links]
    # Jeder Verweis steht wörtlich im Text, in der Reihenfolge des Textes.
    for angabe in (de, welt, englisch):
        stelle = 0
        for verweis in angabe.links:
            stelle = angabe.text.index(verweis.text, stelle) + len(verweis.text)


def test_namensnennung_uebernimmt_nur_http_verweise() -> None:
    eigene = basemap.attribution(
        "© Amt  [Karte](https://amt.example/karte) {jahr}, [Skript](javascript:alert(1)), "
        "[offen](http://amt.example/lizenz) [leer]()",
        2026,
    )
    assert [(v.text, v.url) for v in eigene.links] == [
        ("Karte", "https://amt.example/karte"),
        ("offen", "http://amt.example/lizenz"),
    ]
    assert eigene.text.startswith("© Amt Karte 2026, [Skript](javascript:alert(1))")
    assert basemap.attribution("ohne Verweis", 2026) == basemap.Attribution("ohne Verweis", ())


# --- Schnittstelle der Oberfläche ------------------------------------------------------------


@pytest.mark.db
async def test_instanz_nennt_gebiet_und_zweite_grundkarte_erst_nach_freigabe(db: None) -> None:
    jahr = datetime.now(TIMEZONE).year
    ohne = baue_app(einstellungen())
    async with client_fuer(ohne) as client:
        instanz = (await client.get("/api/v1/interface/instance")).json()
        gebiet = await client.get("/api/v1/interface/basemap-coverage")
    karte = instanz["basemap"]
    assert karte["enabled"] is True
    assert karte["name"] == "basemap.de"
    assert karte["coverage"] == "deutschland"
    assert karte["world"] is None
    assert karte["attribution"] == f"© GeoBasis-DE / BKG ({jahr}) CC BY 4.0"
    assert [v["text"] for v in karte["attribution_links"]] == ["BKG", "CC BY 4.0"]
    assert "basemap_world" in instanz["services_off"]
    # Das Gebiet ist ohne Anmeldung lesbar, wie die Angaben zur Instanz.
    assert gebiet.status_code == 200
    assert gebiet.json()["region"] == "deutschland"
    assert _enthaelt(gebiet.json()["geometry"], LEIPZIG)
    assert not _enthaelt(gebiet.json()["geometry"], EINDHOVEN)

    mit = baue_app(einstellungen(EXTERNAL_SERVICES="basemap,basemap_world"))
    async with client_fuer(mit) as client:
        instanz = (await client.get("/api/v1/interface/instance")).json()
    welt = instanz["basemap"]["world"]
    assert welt["kind"] == "style"
    assert welt["url"] == BASEMAP_WORLD_URL
    assert f"({jahr})" in welt["attribution"]
    assert "außerhalb Deutschlands" in welt["attribution"]
    assert "outside Germany" in welt["attribution_en"]
    assert [v["text"] for v in welt["attribution_links"]] == [
        "BKG",
        "CC BY 4.0",
        "ODbL v. 1.0",
        "Datenquellen",
    ]
    assert [v["text"] for v in welt["attribution_links_en"]][-1] == "data sources"
    assert "basemap_world" not in instanz["services_off"]


@pytest.mark.db
async def test_eigene_grundkarten_ohne_grenze_und_mit_rasterkacheln(db: None) -> None:
    app = baue_app(
        einstellungen(
            BASEMAP_URL="https://karten.example.org/stil.json",
            BASEMAP_ATTRIBUTION="© [Amt](https://amt.example) {jahr}",
            EXTERNAL_SERVICES="basemap,basemap_world",
            BASEMAP_WORLD_URL=EIGENE_KARTE,
            BASEMAP_WORLD_ATTRIBUTION="© [Kartendienst](https://karten.example.org/lizenz)",
            BASEMAP_WORLD_MAXZOOM="12",
        )
    )
    async with client_fuer(app) as client:
        instanz = (await client.get("/api/v1/interface/instance")).json()
        gebiet = await client.get("/api/v1/interface/basemap-coverage")
    karte = instanz["basemap"]
    assert karte["name"] is None
    assert karte["coverage"] == "welt"
    assert karte["attribution"] == f"© Amt {datetime.now(TIMEZONE).year}"
    assert karte["attribution_links"] == [{"text": "Amt", "url": "https://amt.example"}]
    assert karte["world"] == {
        "kind": "raster",
        "url": EIGENE_KARTE,
        "maxzoom": 12,
        "attribution": "© Kartendienst",
        "attribution_en": "© Kartendienst",
        "attribution_links": [{"text": "Kartendienst", "url": "https://karten.example.org/lizenz"}],
        "attribution_links_en": [
            {"text": "Kartendienst", "url": "https://karten.example.org/lizenz"}
        ],
    }
    assert gebiet.status_code == 200
    assert gebiet.json() is None

    rechteck = baue_app(einstellungen(BASEMAP_COVERAGE="5.8,47.2,15.1,55.1"))
    async with client_fuer(rechteck) as client:
        instanz = (await client.get("/api/v1/interface/instance")).json()
        gebiet = await client.get("/api/v1/interface/basemap-coverage")
    assert instanz["basemap"]["coverage"] == "eigene"
    assert gebiet.json()["region"] == "eigene"


@pytest.mark.db
async def test_zweite_grundkarte_laesst_sich_zur_laufzeit_schalten(db: None) -> None:
    admin = await konto("karten-admin@example.org", [Role.ADMIN])
    app = baue_app(einstellungen(EXTERNAL_SERVICES="basemap,basemap_world"))
    kopf = await sitzung(app, admin)
    async with client_fuer(app) as client:
        liste = (await client.get("/api/v1/operations/services", headers=kopf)).json()
        dienst = next(d for d in liste["services"] if d["name"] == "basemap_world")
        assert dienst["enabled"] is True
        assert dienst["configured"] is True
        assert [h["host"] for h in dienst["hosts"]] == ["sgx.geodatenzentrum.de"]
        aus = await client.put(
            "/api/v1/operations/services/basemap_world", json={"enabled": False}, headers=kopf
        )
        assert aus.status_code == 200, aus.text
        instanz = (await client.get("/api/v1/interface/instance")).json()
        assert instanz["basemap"]["world"] is None
        assert instanz["basemap"]["enabled"] is True
        ein = await client.put(
            "/api/v1/operations/services/basemap_world", json={"enabled": True}, headers=kopf
        )
        assert ein.status_code == 200, ein.text
        instanz = (await client.get("/api/v1/interface/instance")).json()
        assert instanz["basemap"]["world"] is not None
        offline = await client.put(
            "/api/v1/operations/offline", json={"offline": True}, headers=kopf
        )
        assert offline.status_code == 200
        instanz = (await client.get("/api/v1/interface/instance")).json()
        assert instanz["basemap"]["world"] is None

    # Ohne Freigabe in EXTERNAL_SERVICES lässt sich der Dienst nicht zur Laufzeit einschalten.
    gesperrt = baue_app(einstellungen())
    kopf = await sitzung(gesperrt, admin)
    async with client_fuer(gesperrt) as client:
        await client.put("/api/v1/operations/offline", json={"offline": False}, headers=kopf)
        liste = (await client.get("/api/v1/operations/services", headers=kopf)).json()
        dienst = next(d for d in liste["services"] if d["name"] == "basemap_world")
        assert dienst["enabled"] is False
        assert dienst["configured"] is False
        versuch = await client.put(
            "/api/v1/operations/services/basemap_world", json={"enabled": True}, headers=kopf
        )
        instanz = (await client.get("/api/v1/interface/instance")).json()
    assert versuch.status_code in (200, 409, 422)
    assert instanz["basemap"]["world"] is None


# --- Attrappe im Entwicklungsbetrieb ---------------------------------------------------------


async def test_attrappe_der_weltkarte_liefert_kacheln_vom_eigenen_rechner() -> None:
    from dienst_attrappen.weltkarte import app, kachel

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://attrappe") as client:
        gut = await client.get("/3/4/2.png")
        kopf = await client.head("/3/4/2.png")
        ausserhalb = await client.get("/3/8/2.png")
        fremd = await client.get("/stil.json")
        schreiben = await client.post("/3/4/2.png")
    assert gut.status_code == 200
    assert gut.headers["content-type"] == "image/png"
    assert gut.headers["access-control-allow-origin"] == "*"
    assert gut.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert kopf.status_code == 200
    assert kopf.content == b""
    assert ausserhalb.status_code == 404
    assert fremd.status_code == 404
    assert schreiben.status_code in (404, 405)
    # Benachbarte Kacheln unterscheiden sich, damit das Kartenbild als Raster erkennbar bleibt.
    assert kachel(3, 4, 2) != kachel(3, 5, 2)
    assert kachel(3, 4, 2) == kachel(3, 6, 4)
    assert kachel(3, 8, 0) is None
    assert kachel(-1, 0, 0) is None
    daten = gut.content
    # Der erste Datenblock ist gültig komprimiert, die Kachel also ein lesbares Bild.
    start = daten.index(b"IDAT") + 4
    laenge = int.from_bytes(daten[start - 8 : start - 4], "big")
    assert len(zlib.decompress(daten[start : start + laenge])) == 256 * (1 + 256 * 3)
