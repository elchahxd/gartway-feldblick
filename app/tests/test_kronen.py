"""Baumkronen: Rückrechnung in Geokoordinaten, Kronen je Hektar, Export und Bodenauflösung."""

from __future__ import annotations

import math
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import pytest
from pyproj import Transformer
from sqlalchemy import func, select

from analyse_simulator.worker import Simulator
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
    assert crowns.crown_area_m2([0, 0, 40, 40], 0.5) == pytest.approx(math.pi * 100)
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
        assert crowns.resolution_of(foto) == crowns.Resolution(0.5, "georeferenz")
