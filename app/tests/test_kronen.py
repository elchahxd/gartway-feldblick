"""Baumkronen: Rückrechnung in Geokoordinaten, Kronen je Hektar, Export und Bodenauflösung."""

from __future__ import annotations

import importlib.util
import io
import json
import math
import uuid
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from pyproj import CRS, Geod, Transformer
from sqlalchemy import func, select

import feldblick
from analyse_simulator.worker import Simulator
from feldblick import worker as app_worker
from feldblick.analysis import crowns
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import AuditEvent, Detection, Photo, Provenance, ResultStatus, Role
from feldblick.photos.geotiff import GeoInfo
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

from .bilder import _bild, geotiff
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage

# Transformation des Test-GeoTIFF: UTM 32N, 0,5 m je Pixel, linke obere Ecke bei
# Rechtswert 800000 und Hochwert 5820100.
TRANSFORMATION = (0.5, 0.0, 800000.0, 0.0, -0.5, 5820100.0)
UTM = Transformer.from_crs(25832, 4326, always_xy=True)


# --- Rechnung ohne Datenbank -------------------------------------------------------


def test_georeferenz_aus_dem_foto() -> None:
    info = GeoInfo(25832, TRANSFORMATION, 300, 200, True)
    gespeichert = info.as_json()
    assert gespeichert["projected"] is True
    wieder = GeoInfo.from_json(gespeichert, 300, 200)
    assert wieder == info
    ohne_kennung = {k: v for k, v in gespeichert.items() if k != "projected"}
    assert GeoInfo.from_json(ohne_kennung, 300, 200) == info
    assert GeoInfo.from_json({"bodenaufloesung_m": 0.2}, 300, 200) is None
    assert GeoInfo.from_json({"epsg": 25832, "transform": [1, 2]}, 300, 200) is None


def test_rahmen_im_bezugssystem_und_in_wgs84() -> None:
    formen = crowns.Shapes(GeoInfo(25832, TRANSFORMATION, 300, 200, True))
    ring = formen.crs([100.0, 50.0, 140.0, 90.0])
    assert ring == [
        [800050.0, 5820075.0],
        [800070.0, 5820075.0],
        [800070.0, 5820055.0],
        [800050.0, 5820055.0],
        [800050.0, 5820075.0],
    ]
    for (lon, lat), (x, y) in zip(formen.wgs84(ring), ring, strict=True):
        erwartet = UTM.transform(x, y)
        assert lon == pytest.approx(erwartet[0], abs=1e-7)
        assert lat == pytest.approx(erwartet[1], abs=1e-7)
    assert formen.wkt(ring).startswith("POLYGON((800050.0 5820075.0, ")


def test_kronenflaeche_und_histogramm() -> None:
    assert crowns.crown_area_m2([0, 0, 40, 40], 0.25) == pytest.approx(math.pi * 100)
    assert crowns.crown_area_m2([0, 0, 8, 4], 1.0) == pytest.approx(math.pi * 8)

    def markierung(breite: float, p: float, **werte: Any) -> Detection:
        return Detection(
            bbox=[0, 0, breite, breite],
            probability=p,
            origin=werte.get("origin", Provenance.MODEL),
            status=werte.get("status", ResultStatus.PROPOSED),
        )

    zeilen = [
        markierung(4, 0.9),  # 12,6 m² bei 1 m je Pixel
        markierung(4, 0.2),
        markierung(6, 0.5),  # 28,3 m²
        markierung(6, 0.4, status=ResultStatus.REJECTED),
        markierung(30, 0.1, status=ResultStatus.CONFIRMED),  # 706,9 m²
        markierung(12, 0.0, origin=Provenance.REVIEW, status=ResultStatus.CONFIRMED),
    ]
    klassen = crowns.histogram(zeilen, 1.0)
    assert [k["lower_m2"] for k in klassen] == list(crowns.HISTOGRAM_EDGES_M2)
    assert klassen[-1]["upper_m2"] is None
    nach_grenze = {k["lower_m2"]: k for k in klassen}
    assert nach_grenze[0.0]["expected"] == 0
    assert nach_grenze[10.0]["expected"] == pytest.approx(1.1)
    assert nach_grenze[10.0]["above_threshold"] == 1
    assert nach_grenze[20.0]["expected"] == pytest.approx(0.5)
    assert nach_grenze[80.0]["expected"] == pytest.approx(1.0)  # ergänzt, 113 m²
    assert nach_grenze[320.0]["expected"] == pytest.approx(1.0)
    assert sum(k["expected"] for k in klassen) == pytest.approx(3.6)


# --- Flächen aus der Georeferenz --------------------------------------------------------

GEOD = Geod(ellps="WGS84")
GEOGRAFISCH = [1, 1, 0, 3, 1024, 0, 1, 2, 1025, 0, 1, 1, 2048, 0, 1, 4326]


def _gedreht(kante: float, grad: float, x: float, y: float) -> tuple[float, ...]:
    """Transformation eines um `grad` gedrehten Rasters mit quadratischen Pixeln."""
    w = math.radians(grad)
    return (
        kante * math.cos(w),
        kante * math.sin(w),
        x,
        kante * math.sin(w),
        -kante * math.cos(w),
        y,
    )


def _foto(info: GeoInfo) -> Photo:
    return Photo(width=info.width, height=info.height, geo=info.as_json())


def _info(epsg: int, transformation: tuple[float, ...], breite: int, hoehe: int) -> GeoInfo:
    projiziert = CRS.from_epsg(epsg).is_projected
    return GeoInfo(epsg, transformation, breite, hoehe, projiziert)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("epsg", "transformation", "groesse", "hektar", "aufloesung"),
    [
        # Geografisches Raster, Nordwestecke bei 60° Nord, 0,00001° je Achse
        (4326, (1e-5, 0.0, 10.0, 0.0, -1e-5, 60.0), (100, 100), 0.621690, 0.78847),
        # Projiziertes Raster mit rechteckigen Pixeln von 0,5 mal 2 m
        (25832, (0.5, 0.0, 500000.0, 0.0, -2.0, 5800000.0), (100, 100), 1.000000, 1.0),
        # Um 30° gedrehtes Raster mit Pixeln von 0,5 m
        (25832, _gedreht(0.5, 30, 650000.0, 5780000.0), (200, 100), 0.500000, 0.5),
        # Dasselbe Raster um 90° gedreht, die Zeilen laufen nach Norden
        (25832, (0.0, 0.5, 650000.0, 0.5, 0.0, 5780000.0), (200, 100), 0.500000, 0.5),
    ],
)
def test_bildflaeche_aus_der_georeferenz(
    epsg: int,
    transformation: tuple[float, ...],
    groesse: tuple[int, int],
    hektar: float,
    aufloesung: float,
) -> None:
    foto = _foto(_info(epsg, transformation, *groesse))
    wert = crowns.resolution_of(foto)
    assert wert is not None
    assert wert.source == "georeferenz"
    assert wert.metres == pytest.approx(aufloesung, rel=1e-4)
    assert crowns.image_area_ha(foto, wert.pixel_area_m2) == pytest.approx(hektar, abs=1e-6)


def test_geografisches_raster_mit_flaechen_vom_ellipsoid() -> None:
    """Orthofoto in EPSG:4326 bei 52,5° Nord mit Pixeln von 0,000001° je Achse."""
    info = _info(4326, (1e-6, 0.0, 13.4, 0.0, -1e-6, 52.5), 1000, 1000)
    # Kanten des Bildes am Boden, unabhängig von der Rechnung der Anwendung
    breite = GEOD.inv(13.4, 52.4995, 13.401, 52.4995)[2]
    hoehe = GEOD.inv(13.4005, 52.5, 13.4005, 52.499)[2]
    foto = _foto(info)
    wert = crowns.resolution_of(foto)
    assert wert is not None
    assert wert.metres == pytest.approx(math.sqrt(breite * hoehe) / 1000, rel=1e-3)
    assert crowns.image_area_ha(foto, wert.pixel_area_m2) == pytest.approx(
        breite * hoehe / 10_000, rel=1e-3
    )
    krone = crowns.crown_area_m2([0, 0, 100, 100], wert.pixel_area_m2)
    assert krone == pytest.approx(math.pi / 4 * breite / 10 * hoehe / 10, rel=1e-3)
    kanten = info.pixel_edges_m()
    assert kanten[0] == pytest.approx(breite / 1000, rel=1e-3)
    assert kanten[1] == pytest.approx(hoehe / 1000, rel=1e-3)


def test_web_mercator_mit_flaechen_am_boden() -> None:
    """Orthofoto in EPSG:3857 bei 52,5° Nord mit 0,1 Kartenmetern je Pixel."""
    x, y = Transformer.from_crs(4326, 3857, always_xy=True).transform(13.4, 52.5)
    info = _info(3857, (0.1, 0.0, x, 0.0, -0.1, y), 1000, 1000)
    ring = info.footprint()
    am_boden = abs(GEOD.polygon_area_perimeter([p[0] for p in ring], [p[1] for p in ring])[0])
    foto = _foto(info)
    wert = crowns.resolution_of(foto)
    assert wert is not None
    assert wert.metres == pytest.approx(math.sqrt(am_boden) / 1000, rel=5e-3)
    assert crowns.image_area_ha(foto, wert.pixel_area_m2) == pytest.approx(
        am_boden / 10_000, rel=5e-3
    )


def test_geografisches_raster_mit_quadratischen_pixeln_am_boden() -> None:
    """Gradgrößen je Achse verschieden, am Boden quadratische Pixel von 0,05 m."""
    breite_grad = 52.5
    ost = GEOD.inv(13.4, breite_grad, 13.401, breite_grad)[2] / 1e-3
    nord = GEOD.inv(13.4, breite_grad, 13.4, breite_grad + 1e-3)[2] / 1e-3
    info = _info(4326, (0.05 / ost, 0.0, 13.4, 0.0, -0.05 / nord, breite_grad), 1000, 1000)
    foto = _foto(info)
    wert = crowns.resolution_of(foto)
    assert wert is not None
    assert wert.metres == pytest.approx(0.05, rel=1e-3)
    assert crowns.image_area_ha(foto, wert.pixel_area_m2) == pytest.approx(0.25, rel=2e-3)


def test_dasselbe_orthofoto_in_drei_bezugssystemen() -> None:
    """Orthofoto bei 52,1° Nord und 11,6° Ost mit 0,1 m Pixeln, 100 mal 100 m am Boden."""
    lon, lat = 11.6, 52.1
    x, y = Transformer.from_crs(4326, 25832, always_xy=True).transform(lon, lat)
    mx, my = Transformer.from_crs(4326, 3857, always_xy=True).transform(lon, lat)
    ost = GEOD.inv(lon, lat, lon + 1e-3, lat)[2] / 1e-3
    nord = GEOD.inv(lon, lat, lon, lat - 1e-3)[2] / 1e-3
    s = 0.1 / math.cos(math.radians(lat))
    for info in (
        _info(25832, (0.1, 0.0, x, 0.0, -0.1, y), 1000, 1000),
        _info(4326, (0.1 / ost, 0.0, lon, 0.0, -0.1 / nord, lat), 1000, 1000),
        _info(3857, (s, 0.0, mx, 0.0, -s, my), 1000, 1000),
    ):
        foto = _foto(info)
        wert = crowns.resolution_of(foto)
        assert wert is not None
        assert wert.metres == pytest.approx(0.1, rel=5e-3), info.epsg
        assert crowns.image_area_ha(foto, wert.pixel_area_m2) == pytest.approx(1.0, rel=1e-2)


# --- Durchlauf mit Simulator --------------------------------------------------------


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings_ = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings_)
    person = await konto("kronen@example.org", [Role.CONTRIBUTOR, Role.REVIEWER])
    eigenes = await projekt("Kronen", [person])
    kopf = await sitzung(app, person)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings_, kopf, eigenes.id, transport)


async def _abarbeiten(anlage: Anlage, tmp_path: Path) -> int:
    faehigkeiten = Capabilities(
        worker_id="sim-kronen", queues=["GPU"], kinds=["crowns"], device="cpu", code_version="t"
    )
    client = WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)
    simulator = Simulator("sim-kronen", tmp_path, scenario="normal")
    return await run(client, simulator.analyse, tmp_path, wait_seconds=0, idle_exit_seconds=0)


async def _hochladen(anlage: Anlage, name: str, inhalt: bytes) -> str:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", (name, inhalt))],
            headers=anlage.kopf,
        )
    assert antwort.status_code in (200, 201), antwort.text
    return str(antwort.json()["results"][0]["photo_id"])


async def _orthofoto(anlage: Anlage, tmp_path: Path) -> str:
    pfad = tmp_path / "orthofoto.tif"
    geotiff(pfad, aufloesung=0.5)
    return await _hochladen(anlage, "orthofoto.tif", pfad.read_bytes())


async def _kronen(anlage: Anlage, tmp_path: Path, foto_id: str) -> dict[str, Any]:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(f"/api/v1/photos/{foto_id}/crowns", headers=anlage.kopf)
        assert antwort.status_code == 202, antwort.text
    assert await _abarbeiten(anlage, tmp_path) == 1
    return await _get(anlage, f"/api/v1/photos/{foto_id}/crowns")


async def _get(anlage: Anlage, pfad: str) -> Any:
    async with client_fuer(anlage.app) as client:
        antwort = await client.get(pfad, headers=anlage.kopf)
        assert antwort.status_code == 200, antwort.text
        return antwort.json()


@pytest.mark.db
async def test_kronen_im_georeferenzierten_orthofoto(anlage: Anlage, tmp_path: Path) -> None:
    foto_id = await _orthofoto(anlage, tmp_path)
    vorher = await _get(anlage, f"/api/v1/photos/{foto_id}/crowns")
    assert vorher["count_id"] is None
    assert vorher["georeferenced"] is True
    ergebnis = await _kronen(anlage, tmp_path, foto_id)
    assert ergebnis["label"]["de"] == "Baumkronen"
    assert ergebnis["crs"] == "EPSG:25832"
    assert ergebnis["ground_resolution_m"] == pytest.approx(0.5)
    assert ergebnis["resolution_source"] == "georeferenz"
    flaeche = 300 * 200 * 0.25 / 10_000
    assert ergebnis["area_ha"] == pytest.approx(flaeche)
    automatisch = ergebnis["automatic"]
    assert automatisch["detections"] > 10
    assert automatisch["lower"] <= automatisch["expected"] <= automatisch["upper"]
    je_hektar = ergebnis["per_hectare"]["automatic"]
    assert je_hektar["expected"] == pytest.approx(automatisch["expected"] / flaeche, abs=1e-3)
    assert je_hektar["lower"] == pytest.approx(automatisch["lower"] / flaeche, abs=1e-3)
    assert je_hektar["upper"] == pytest.approx(automatisch["upper"] / flaeche, abs=1e-3)
    assert ergebnis["per_hectare"]["level"] == 0.9
    assert sum(k["expected"] for k in ergebnis["histogram"]) == pytest.approx(
        automatisch["expected"], abs=0.01
    )
    assert ergebnis["calibrated"] is False
    assert ergebnis["params"]["bezugssystem"] == "EPSG:25832"
    assert ergebnis["params"]["bodenaufloesung_m"] == pytest.approx(0.5)
    assert len(ergebnis["assumptions"]) == 4

    async with db_session.session_scope() as session:
        zeilen = list(
            await session.scalars(select(Detection).where(Detection.photo_id == uuid.UUID(foto_id)))
        )
        assert len(zeilen) == automatisch["detections"]
        probe = zeilen[0]
        x0, y0, x1, y1 = (float(v) for v in probe.bbox)
        assert probe.polygon[0] == pytest.approx([800000 + 0.5 * x0, 5820100 - 0.5 * y0])
        assert probe.polygon[2] == pytest.approx([800000 + 0.5 * x1, 5820100 - 0.5 * y1])
        mitte = await session.execute(
            select(
                func.ST_X(func.ST_Centroid(Detection.geom)),
                func.ST_Y(func.ST_Centroid(Detection.geom)),
            ).where(Detection.id == probe.id)
        )
        lon, lat = mitte.one()
        erwartet = UTM.transform(800000 + 0.25 * (x0 + x1), 5820100 - 0.25 * (y0 + y1))
        assert lon == pytest.approx(erwartet[0], abs=1e-6)
        assert lat == pytest.approx(erwartet[1], abs=1e-6)
        assert probe.area_m2 == pytest.approx(math.pi / 4 * (x1 - x0) * (y1 - y0) * 0.25, abs=1e-2)

    markierungen = await _get(anlage, f"/api/v1/photos/{foto_id}/detections?object_set=kronen")
    assert len(markierungen) == automatisch["detections"]
    assert markierungen[0]["label_text"]["de"] == "Baumkrone"
    zaehlungen = await _get(anlage, f"/api/v1/photos/{foto_id}/counts")
    assert [z["label"]["de"] for z in zaehlungen] == ["Baumkronen"]


@pytest.mark.db
async def test_export_als_geojson_mit_korrekturen(anlage: Anlage, tmp_path: Path) -> None:
    foto_id = await _orthofoto(anlage, tmp_path)
    ergebnis = await _kronen(anlage, tmp_path, foto_id)
    markierungen = await _get(anlage, f"/api/v1/photos/{foto_id}/detections?object_set=kronen")
    verworfen = markierungen[0]
    async with client_fuer(anlage.app) as client:
        antwort = await client.patch(
            f"/api/v1/detections/{verworfen['id']}",
            json={"status": "REJECTED"},
            headers=anlage.kopf,
        )
        assert antwort.status_code == 200, antwort.text
        neu = await client.post(
            f"/api/v1/photos/{foto_id}/detections",
            json={"object_set": "kronen", "label": "krone", "bbox": [20, 20, 40, 40]},
            headers=anlage.kopf,
        )
        assert neu.status_code == 201, neu.text
        export = await client.get(f"/api/v1/photos/{foto_id}/crowns.geojson", headers=anlage.kopf)
    assert export.status_code == 200, export.text
    assert export.headers["content-type"].startswith("application/geo+json")
    assert "attachment" in export.headers["content-disposition"]
    daten = export.json()
    assert daten["type"] == "FeatureCollection"
    assert daten["properties"]["source_crs"] == "EPSG:25832"
    kennungen = {f["id"] for f in daten["features"]}
    assert verworfen["id"] not in kennungen
    assert neu.json()["id"] in kennungen
    assert len(daten["features"]) == ergebnis["automatic"]["detections"]
    ergaenzt = next(f for f in daten["features"] if f["id"] == neu.json()["id"])
    assert ergaenzt["properties"]["origin"] == "REVIEW"
    assert ergaenzt["properties"]["area_m2"] == pytest.approx(math.pi * 100 * 0.25, abs=0.01)
    ring = ergaenzt["geometry"]["coordinates"][0]
    assert ring[0] == pytest.approx(list(UTM.transform(800010.0, 5820090.0)), abs=1e-7)
    assert ring[0] == ring[-1]

    async with db_session.session_scope() as session:
        zeile = await session.get(Detection, uuid.UUID(neu.json()["id"]))
        assert zeile is not None
        assert zeile.geom is not None
        assert zeile.polygon[0] == [800010.0, 5820090.0]

    nachher = await _get(anlage, f"/api/v1/photos/{foto_id}/crowns")
    korrigiert = nachher["corrected"]
    assert korrigiert["rejected"] == 1
    assert korrigiert["added"] == 1
    assert nachher["per_hectare"]["corrected"]["expected"] == pytest.approx(
        korrigiert["expected"] / nachher["area_ha"], abs=1e-3
    )


@pytest.mark.db
async def test_bodenaufloesung_ohne_georeferenz(anlage: Anlage, tmp_path: Path) -> None:
    puffer = BytesIO()
    _bild(400, 300, saat=15).save(puffer, "PNG")
    foto_id = await _hochladen(anlage, "drohne.png", puffer.getvalue())
    ergebnis = await _kronen(anlage, tmp_path, foto_id)
    assert ergebnis["georeferenced"] is False
    assert ergebnis["ground_resolution_m"] is None
    assert ergebnis["per_hectare"] is None
    assert ergebnis["histogram"] is None
    assert ergebnis["automatic"]["detections"] > 0
    async with client_fuer(anlage.app) as client:
        export = await client.get(f"/api/v1/photos/{foto_id}/crowns.geojson", headers=anlage.kopf)
        assert export.status_code == 409
        assert export.json()["error"]["code"] == "keine_georeferenz"
        falsch = await client.put(
            f"/api/v1/photos/{foto_id}/ground-resolution",
            json={"ground_resolution_m": 50},
            headers=anlage.kopf,
        )
        assert falsch.status_code == 422
        antwort = await client.put(
            f"/api/v1/photos/{foto_id}/ground-resolution",
            json={"ground_resolution_m": 0.2},
            headers=anlage.kopf,
        )
        assert antwort.status_code == 200, antwort.text
        assert antwort.json()["source"] == "angabe"
    mit = await _get(anlage, f"/api/v1/photos/{foto_id}/crowns")
    assert mit["resolution_source"] == "angabe"
    assert mit["area_ha"] == pytest.approx(400 * 300 * 0.04 / 10_000)
    assert mit["per_hectare"]["automatic"]["expected"] == pytest.approx(
        mit["automatic"]["expected"] / mit["area_ha"], abs=1e-3
    )
    async with db_session.session_scope() as session:
        flaechen = list(
            await session.scalars(
                select(Detection.area_m2).where(Detection.photo_id == uuid.UUID(foto_id))
            )
        )
        assert all(f is not None and f > 0 for f in flaechen)
        aktionen = list(
            await session.scalars(
                select(AuditEvent.action).where(AuditEvent.action.like("foto.bodenaufloesung%"))
            )
        )
        assert aktionen == ["foto.bodenaufloesung_setzen"]
    neu = await _kronen(anlage, tmp_path, foto_id)
    assert neu["params"]["bodenaufloesung_m"] == pytest.approx(0.2)


@pytest.mark.db
async def test_georeferenz_laesst_sich_nicht_ueberschreiben(anlage: Anlage, tmp_path: Path) -> None:
    foto_id = await _orthofoto(anlage, tmp_path)
    async with client_fuer(anlage.app) as client:
        antwort = await client.put(
            f"/api/v1/photos/{foto_id}/ground-resolution",
            json={"ground_resolution_m": 0.1},
            headers=anlage.kopf,
        )
    assert antwort.status_code == 422
    async with db_session.session_scope() as session:
        foto = await session.get(Photo, uuid.UUID(foto_id))
        assert foto is not None
        assert crowns.resolution_of(foto) == crowns.Resolution(0.5, "georeferenz", 0.25)


@pytest.mark.db
@pytest.mark.parametrize(
    ("schluessel", "skala", "ecke", "hektar"),
    [
        (GEOGRAFISCH, (1e-5, 1e-5), (10.0, 60.0), 0.6217),
        (None, (0.5, 2.0), (500000.0, 5800000.0), 1.0),
    ],
)
async def test_flaeche_und_dichte_nach_bezugssystem(
    anlage: Anlage,
    tmp_path: Path,
    schluessel: list[int] | None,
    skala: tuple[float, float],
    ecke: tuple[float, float],
    hektar: float,
) -> None:
    pfad = tmp_path / "raster.tif"
    geotiff(pfad, schluessel=schluessel, skala=skala, ecke=ecke, daten=np.asarray(_bild(100, 100)))
    foto_id = await _hochladen(anlage, "raster.tif", pfad.read_bytes())
    ergebnis = await _kronen(anlage, tmp_path, foto_id)
    assert ergebnis["area_ha"] == pytest.approx(hektar, abs=1e-4)
    automatisch = ergebnis["automatic"]
    assert ergebnis["per_hectare"]["automatic"]["expected"] == pytest.approx(
        automatisch["expected"] / hektar, rel=1e-3
    )
    pixel = hektar * 10_000 / (100 * 100)
    async with db_session.session_scope() as session:
        zeilen = list(
            await session.scalars(select(Detection).where(Detection.photo_id == uuid.UUID(foto_id)))
        )
    assert zeilen
    for zeile in zeilen:
        x0, y0, x1, y1 = (float(v) for v in zeile.bbox)
        assert zeile.area_m2 == pytest.approx(math.pi / 4 * (x1 - x0) * (y1 - y0) * pixel, rel=1e-3)


async def _erhebung(anlage: Anlage) -> str:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/surveys",
            json={"name": "Kronen am Hang", "method": "QUADRAT"},
            headers=anlage.kopf,
        )
    assert antwort.status_code == 201, antwort.text
    return str(antwort.json()["id"])


async def _kronen_im_export(anlage: Anlage, erhebung_id: str) -> list[dict[str, Any]]:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/surveys/{erhebung_id}/exports",
            json={"format": "geojson"},
            headers=anlage.kopf,
        )
        assert antwort.status_code == 202, antwort.text
        export_id = antwort.json()["id"]
        while await app_worker.run_one(anlage.settings, "app-test"):
            pass
        datei = await client.get(f"/api/v1/exports/{export_id}/file", headers=anlage.kopf)
    assert datei.status_code == 200, datei.text
    with zipfile.ZipFile(io.BytesIO(datei.content)) as archiv:
        return list(json.loads(archiv.read("kronen.geojson"))["features"])


@pytest.mark.db
async def test_karte_export_und_foto_zeigen_dieselben_kronen(
    anlage: Anlage, tmp_path: Path
) -> None:
    leitung = await konto(
        "kronen-leitung@example.org", [Role.CONTRIBUTOR, Role.REVIEWER, Role.MANAGER]
    )
    eigenes = await projekt("Kronen am Hang", [leitung])
    kopf = await sitzung(anlage.app, leitung)
    anlage = Anlage(anlage.app, anlage.settings, kopf, eigenes.id, anlage.transport)
    erhebung_id = await _erhebung(anlage)
    pfad = tmp_path / "orthofoto.tif"
    geotiff(pfad)
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", ("orthofoto.tif", pfad.read_bytes()))],
            data={"survey_id": erhebung_id},
            headers=anlage.kopf,
        )
    assert antwort.status_code == 201, antwort.text
    foto_id = str(antwort.json()["results"][0]["photo_id"])
    erster = await _kronen(anlage, tmp_path, foto_id)
    zweiter = await _kronen(anlage, tmp_path, foto_id)
    assert erster["count_id"] != zweiter["count_id"]
    anzahl = zweiter["automatic"]["detections"]

    markierungen = await _get(anlage, f"/api/v1/photos/{foto_id}/detections?object_set=kronen")
    verworfen = markierungen[0]["id"]
    async with client_fuer(anlage.app) as client:
        antwort = await client.patch(
            f"/api/v1/detections/{verworfen}", json={"status": "REJECTED"}, headers=anlage.kopf
        )
        assert antwort.status_code == 200, antwort.text
        neu = await client.post(
            f"/api/v1/photos/{foto_id}/detections",
            json={"object_set": "kronen", "label": "krone", "bbox": [20, 20, 40, 40]},
            headers=anlage.kopf,
        )
        assert neu.status_code == 201, neu.text
        einzeln = await client.get(f"/api/v1/photos/{foto_id}/crowns.geojson", headers=anlage.kopf)
        assert einzeln.status_code == 200, einzeln.text
    karte = await _get(anlage, f"/api/v1/surveys/{erhebung_id}/map")
    export = await _kronen_im_export(anlage, erhebung_id)

    im_foto = {f["id"] for f in einzeln.json()["features"]}
    auf_der_karte = {f["id"] for f in karte["crowns"]["features"]}
    im_export = {f["id"] for f in export}
    assert len(im_foto) == anzahl
    assert auf_der_karte == im_foto
    assert im_export == im_foto
    assert neu.json()["id"] in im_foto
    assert verworfen not in im_foto


def _migration(name: str) -> Any:
    pfad = Path(feldblick.__file__).parent / "migrations" / "versions" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"migration_{name}", pfad)
    assert spec is not None
    assert spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pytest.mark.db
async def test_gespeicherte_flaechen_werden_nachgerechnet(anlage: Anlage, tmp_path: Path) -> None:
    """Werte früherer Versionen werden bei der Migration aus der Georeferenz neu gerechnet."""
    fotos: list[uuid.UUID] = []
    for nummer, ecke in enumerate([(10.0, 60.0), (11.0, 50.0)]):
        pfad = tmp_path / f"raster-{nummer}.tif"
        geotiff(
            pfad,
            schluessel=GEOGRAFISCH,
            skala=(1e-5, 1e-5),
            ecke=ecke,
            daten=np.asarray(_bild(100, 100)),
        )
        fotos.append(uuid.UUID(await _hochladen(anlage, pfad.name, pfad.read_bytes())))
    await _kronen(anlage, tmp_path, str(fotos[0]))
    richtig: dict[uuid.UUID, tuple[float, float]] = {}
    async with db_session.session_scope() as session:
        for foto_id in fotos:
            foto = await session.get(Photo, foto_id)
            assert foto is not None
            richtig[foto_id] = (foto.geo["bodenaufloesung_m"], foto.location_accuracy_m)
            # Stand einer früheren Version mit anderen Werten
            foto.geo = {**foto.geo, "bodenaufloesung_m": 0.5566}
            foto.location_accuracy_m = 0.557
        flaechen = {
            d.id: d.area_m2
            for d in await session.scalars(select(Detection).where(Detection.photo_id == fotos[0]))
        }
        assert flaechen
        for zeile in await session.scalars(select(Detection).where(Detection.photo_id == fotos[0])):
            zeile.area_m2 = 1.0
    migration = _migration("0009_flaechen_aus_georeferenz")

    async def pruefen() -> None:
        async with db_session.session_scope() as session:
            for foto_id in fotos:
                foto = await session.get(Photo, foto_id)
                assert foto is not None
                assert foto.geo["bodenaufloesung_m"] == pytest.approx(richtig[foto_id][0], abs=1e-6)
                assert foto.location_accuracy_m == pytest.approx(richtig[foto_id][1], abs=1e-3)
            kronen = select(Detection).where(Detection.photo_id == fotos[0])
            for zeile in await session.scalars(kronen):
                assert zeile.area_m2 == pytest.approx(flaechen[zeile.id], abs=1e-3)

    # Stapel aus einem Foto, damit der zweite Stapel nach der Kennung weiterliest. Ein zweiter
    # Lauf ergibt dieselben Werte.
    for _ in range(2):
        async with db_session.engine().begin() as conn:
            bearbeitet = await conn.run_sync(lambda verbindung: migration.recompute(verbindung, 1))
        assert bearbeitet == 2
        await pruefen()
