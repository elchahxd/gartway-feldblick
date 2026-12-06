"""Landbedeckung über Bereichsabfragen, Schutzgebietsimport und Rechnen in UTM."""

from __future__ import annotations

import json
import math
from pathlib import Path

import httpx
import pytest
from pyproj import Geod
from sqlalchemy import func, select
from typer.testing import CliRunner

from feldblick.cli import app as cli
from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.db.models import ExternalCache, ProtectedArea
from feldblick.errors import ExternalServiceError, ServiceDisabledError
from feldblick.geo import protected, to_utm, utm_epsg, worldcover

from .conftest import KeinNetz
from .geodaten_hilfen import (
    GROESSE,
    KACHEL,
    ORT_GRENZE,
    ORT_GRUENLAND,
    PIXEL,
    WEST,
    Bereichsdienst,
    WfsDienst,
    gebiet,
    landbedeckung_tif,
    utm_rechteck,
    wfs_objekte,
)
from .hilfen import einstellungen

KACHELNAME = "N51E012"


def _settings(tmp_path: Path, **werte: str) -> Settings:
    return einstellungen(
        DATA_DIR=str(tmp_path / "daten"),
        WORLDCOVER_URL="https://landbedeckung.test/karten/{tile}.tif",
        **werte,
    )


def _kachelanfragen(dienst: Bereichsdienst) -> list[tuple[str, int, int]]:
    return [a for a in dienst.anfragen if a[1] != 0]


def test_kachelname_und_utm_zone() -> None:
    assert worldcover.tile_name(51.57, 12.01) == "N51E012"
    assert worldcover.tile_name(47.9, 7.8) == "N45E006"
    assert worldcover.tile_name(-34.6, -58.4) == "S36W060"
    assert utm_epsg(12.01, 51.57) == 32633
    assert utm_epsg(9.0, 51.0) == 32632
    assert utm_epsg(-58.4, -34.6) == 32721


def test_pixelflaeche_in_utm_gegen_ellipsoid() -> None:
    """Die Fläche eines Pixels aus UTM entspricht der Fläche auf dem Ellipsoid.

    Die Abweichung ist der Maßstabsfaktor der Zone und bleibt unter einem Promille."""
    layout = worldcover._layout(landbedeckung_tif())
    lat, lon = ORT_GRUENLAND
    zeile = int((layout.origin_y - lat) / layout.size_y)
    spalte = int((lon - layout.origin_x) / layout.size_x)
    flaeche = worldcover._pixel_areas(
        layout, range(zeile, zeile + 1), range(spalte, spalte + 1), to_utm(lon, lat)
    )[0, 0]
    west = WEST + spalte * PIXEL
    nord = layout.origin_y - zeile * PIXEL
    ellipsoid, _ = Geod(ellps="WGS84").polygon_area_perimeter(
        [west, west + PIXEL, west + PIXEL, west], [nord, nord, nord - PIXEL, nord - PIXEL]
    )
    assert flaeche == pytest.approx(abs(ellipsoid), rel=1e-3)
    assert 50 < flaeche < 60


@pytest.mark.db
async def test_landbedeckung_mit_bereichsabfragen(db: None, tmp_path: Path) -> None:
    dienst = Bereichsdienst({f"{KACHELNAME}.tif": landbedeckung_tif()})
    settings = _settings(tmp_path)
    async with (
        db_session.session_scope() as session,
        httpx.AsyncClient(transport=dienst.transport()) as http,
    ):
        innen = await worldcover.read_landcover(session, settings, http, *ORT_GRUENLAND)
        assert innen.point_class == 30
        assert innen.shares == {30: pytest.approx(1.0)}
        assert sum(innen.areas_m2.values()) == pytest.approx(math.pi * 250**2, rel=0.015)
        assert innen.from_cache is False
        assert innen.url.endswith(f"/{KACHELNAME}.tif")
        assert len(_kachelanfragen(dienst)) == 1

        dienst.anfragen.clear()
        grenze = await worldcover.read_landcover(session, settings, http, *ORT_GRENZE)
        assert set(grenze.shares) == {30, 40}
        assert grenze.shares[30] == pytest.approx(0.5, abs=0.02)
        assert grenze.point_class == 40
        geholt = _kachelanfragen(dienst)
        assert len(geholt) == 4
        assert len(geholt) < (GROESSE // KACHEL) ** 2
        assert grenze.as_json()["namen"]["40"] == {"de": "Ackerland", "en": "Cropland"}

        dienst.anfragen.clear()
        erneut = await worldcover.read_landcover(session, settings, http, *ORT_GRENZE)
        assert dienst.anfragen == []
        assert erneut.from_cache is True
        assert erneut.shares == grenze.shares
        eintraege = await session.scalar(
            select(func.count())
            .select_from(ExternalCache)
            .where(ExternalCache.service == "worldcover")
        )
        assert eintraege == 1 + 1 + 4


@pytest.mark.db
async def test_ohne_netz_nur_zwischenspeicher(db: None, tmp_path: Path) -> None:
    dienst = Bereichsdienst({f"{KACHELNAME}.tif": landbedeckung_tif()})
    online = _settings(tmp_path)
    offline = _settings(tmp_path, OFFLINE_MODE="true")
    async with db_session.session_scope() as session:
        async with httpx.AsyncClient(transport=dienst.transport()) as http:
            vorher = await worldcover.read_landcover(session, online, http, *ORT_GRUENLAND)
        async with httpx.AsyncClient(transport=KeinNetz()) as ohne_netz:
            aus_speicher = await worldcover.read_landcover(
                session, offline, ohne_netz, *ORT_GRUENLAND
            )
            assert aus_speicher.from_cache is True
            assert aus_speicher.shares == vorher.shares
            assert aus_speicher.checksums == vorher.checksums
            with pytest.raises(ServiceDisabledError):
                await worldcover.read_landcover(session, offline, ohne_netz, 48.5, 9.5)
            with pytest.raises(ExternalServiceError):
                await worldcover.read_landcover(session, online, ohne_netz, 48.5, 9.5)
            abgeschaltet = _settings(tmp_path, EXTERNAL_SERVICES="gbif")
            with pytest.raises(ServiceDisabledError):
                await worldcover.read_landcover(session, abgeschaltet, ohne_netz, *ORT_GRENZE)


@pytest.mark.db
async def test_schutzgebiete_aus_wfs_seitenweise(
    db: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Import gegen die nachgebaute WFS-Antwort in `daten/bfn` mit zwei Seiten."""
    monkeypatch.setattr(protected, "PAGE_SIZE", 2)
    nsg = protected.BY_CODE["NSG"]
    dienst = WfsDienst({nsg.layer: wfs_objekte()})
    settings = _settings(tmp_path)
    async with (
        db_session.session_scope() as session,
        httpx.AsyncClient(transport=dienst.transport()) as http,
    ):
        ergebnis = await protected.import_all(session, settings, http, [nsg])
    (ebene,) = ergebnis.layers
    assert (ebene.features, ebene.skipped, ebene.swapped_axes, ebene.pages) == (2, 1, 1, 2)
    assert [a["STARTINDEX"] for a in dienst.anfragen] == ["0", "2"]
    erste = dienst.anfragen[0]
    assert erste["OUTPUTFORMAT"] == "application/json"
    assert erste["SRSNAME"] == "EPSG:4326"
    assert erste["TYPENAMES"] == nsg.layer
    assert erste["REQUEST"] == "GetFeature"

    async with db_session.session_scope() as session:
        zeilen = (
            await session.execute(
                select(
                    ProtectedArea.source_id,
                    ProtectedArea.name,
                    func.ST_X(func.ST_Centroid(ProtectedArea.geom)),
                    func.ST_Y(func.ST_Centroid(ProtectedArea.geom)),
                    func.ST_GeometryType(ProtectedArea.geom),
                ).order_by(ProtectedArea.source_id)
            )
        ).all()
    assert [z[0] for z in zeilen] == ["TEST-NSG-101", "TEST-NSG-102"]
    assert zeilen[1][1] == "Testgebiet Trockenhang"
    # Das zweite Gebiet kam in der Folge Breite, Länge und liegt nach dem Tausch richtig.
    assert zeilen[1][2] == pytest.approx(12.052, abs=1e-6)
    assert zeilen[1][3] == pytest.approx(51.59125, abs=1e-6)
    assert {z[4] for z in zeilen} == {"ST_MultiPolygon"}

    async with (
        db_session.session_scope() as session,
        httpx.AsyncClient(transport=dienst.transport()) as http,
    ):
        await protected.import_all(session, settings, http, [nsg])
        assert await session.scalar(select(func.count()).select_from(ProtectedArea)) == 2

    manifest = tmp_path / "manifest.json"
    protected.write_manifest(manifest, ergebnis)
    inhalt = json.loads(manifest.read_text("utf-8"))
    assert inhalt["lizenz"] == "dl-de/by-2-0"
    assert inhalt["objekte"] == 2
    assert inhalt["abgerufen_am"].startswith(ergebnis.retrieved_at.date().isoformat())
    assert inhalt["ebenen"][0]["kategorie"] == "NSG"
    assert len(inhalt["ebenen"][0]["sha256"]) == 64


@pytest.mark.db
async def test_import_ohne_freigabe_und_bei_fehler(db: None, tmp_path: Path) -> None:
    def fehler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    async with (
        db_session.session_scope() as session,
        httpx.AsyncClient(transport=httpx.MockTransport(fehler)) as http,
    ):
        with pytest.raises(ServiceDisabledError):
            await protected.import_all(session, _settings(tmp_path, EXTERNAL_SERVICES="gbif"), http)
        with pytest.raises(ExternalServiceError):
            await protected.import_all(session, _settings(tmp_path), http)


@pytest.mark.db
async def test_abstand_zum_naechsten_gebiet_in_utm(db: None, tmp_path: Path) -> None:
    """Ein Gebiet beginnt in UTM genau 1000 m östlich des Ortes, eines enthält den Ort."""
    lat, lon = ORT_GRUENLAND
    ffh = protected.BY_CODE["FFH"]
    nsg = protected.BY_CODE["NSG"]
    lsg = protected.BY_CODE["LSG"]
    dienst = WfsDienst(
        {
            ffh.layer: [
                gebiet("FFH-1", "Auenwald", utm_rechteck(lat, lon, (-500, 500), (-500, 500)))
            ],
            nsg.layer: [
                gebiet("NSG-1", "Hangwiese", utm_rechteck(lat, lon, (1000, 3000), (-1000, 1000)))
            ],
            lsg.layer: [
                gebiet("LSG-1", "Talaue", utm_rechteck(lat, lon, (-1000, 1000), (4000, 6000)))
            ],
        }
    )
    async with (
        db_session.session_scope() as session,
        httpx.AsyncClient(transport=dienst.transport()) as http,
    ):
        await protected.import_all(session, _settings(tmp_path), http, [ffh, nsg, lsg])
    async with db_session.session_scope() as session:
        ort = func.ST_SetSRID(func.ST_MakePoint(lon, lat), 4326)
        innen = await protected.containing(session, ort)
        assert [(h.category, h.name) for h in innen] == [("FFH", "Auenwald")]
        naechstes = await protected.nearest(session, lon, lat, exclude=[h.id for h in innen])
        assert naechstes is not None
        assert naechstes.category == "NSG"
        assert naechstes.distance_m == pytest.approx(1000.0, abs=0.01)
        angabe = naechstes.as_json()
        assert angabe["angabe"] == "laut BfN"
        assert angabe["kategorie_name"] == {"de": "Naturschutzgebiet", "en": "Nature reserve"}
        ohne_ausschluss = await protected.nearest(session, lon, lat)
        assert ohne_ausschluss is not None
        assert ohne_ausschluss.category == "FFH"
        assert ohne_ausschluss.distance_m == pytest.approx(0.0)

        objekte, gekuerzt = await protected.map_features(
            session, (lon - 0.05, lat - 0.05, lon + 0.1, lat + 0.1), ["NSG", "FFH"], 1
        )
        assert gekuerzt is True
        assert len(objekte) == 1
        objekte, gekuerzt = await protected.map_features(
            session, (lon - 0.05, lat - 0.05, lon + 0.1, lat + 0.1), None, 10
        )
        assert (len(objekte), gekuerzt) == (3, False)
        assert objekte[0]["geometry"]["type"] in ("Polygon", "MultiPolygon")


def test_achsenfolge_wird_erkannt() -> None:
    richtig = {"type": "Polygon", "coordinates": [[[12.0, 51.5], [12.1, 51.5], [12.0, 51.6]]]}
    assert protected.normalize_axes(richtig) == (richtig, False)
    vertauscht = {"type": "Polygon", "coordinates": [[[51.5, 12.0], [51.5, 12.1], [51.6, 12.0]]]}
    getauscht, geaendert = protected.normalize_axes(vertauscht)
    assert geaendert is True
    assert getauscht["coordinates"] == richtig["coordinates"]


def test_kommandozeile_lehnt_unbekannte_kategorie_ab() -> None:
    ergebnis = CliRunner().invoke(cli, ["geodaten", "schutzgebiete", "--kategorie", "XYZ"])
    assert ergebnis.exit_code == 2
    assert "Unbekannte Kategorie XYZ" in ergebnis.output


def test_manifest_der_schutzgebiete_unter_data_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Das Manifest liegt unter DATA_DIR, nicht im schreibgeschützten Arbeitsverzeichnis."""
    from datetime import UTC, datetime

    import feldblick.cli as kommandozeile

    einstellung = _settings(tmp_path)
    ergebnis = protected.ImportResult(url="https://wfs.test", retrieved_at=datetime.now(UTC))
    monkeypatch.setattr(kommandozeile, "load_or_exit", lambda: einstellung)
    monkeypatch.setattr(kommandozeile, "_run", lambda _fabrik: ergebnis)
    monkeypatch.chdir(tmp_path)
    antwort = CliRunner().invoke(cli, ["geodaten", "schutzgebiete"])
    assert antwort.exit_code == 0, antwort.output
    ziel = tmp_path / "daten" / "geodaten" / "schutzgebiete" / "manifest.json"
    assert json.loads(ziel.read_text("utf-8"))["dienst"] == "https://wfs.test"
    assert "Manifest in" in antwort.output

    # Ein nicht beschreibbares Ziel bricht mit klarer Meldung ab statt mit einem Stacktrace.
    blockiert = tmp_path / "keinordner"
    blockiert.write_text("", "utf-8")
    antwort = CliRunner().invoke(
        cli, ["geodaten", "schutzgebiete", "--manifest", str(blockiert / "manifest.json")]
    )
    assert antwort.exit_code == 1
    assert "Manifest nicht geschrieben" in antwort.output
