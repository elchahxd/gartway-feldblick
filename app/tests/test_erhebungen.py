"""Projekte, Erhebungen, Stichprobenpläne, Zuordnung über den Ort und Schreibschutz."""

from __future__ import annotations

import importlib.util
import io
import itertools
import math
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from geoalchemy2 import WKTElement
from PIL import Image
from pyproj import Transformer

import feldblick
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import (
    Detection,
    DetectionKind,
    HabitatContext,
    Photo,
    Provenance,
    ResultStatus,
    Role,
    SpeciesPrediction,
    Survey,
)
from feldblick.surveys import geometry, sampling

from .bilder import _bild, geotiff, jpeg_mit_exif
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage

# Gebiet bei Halle (Saale), 32N, Rechteck von 200 m mal 100 m in UTM.
EPSG = 32632
ZU_WGS84 = Transformer.from_crs(EPSG, 4326, always_xy=True)
ZU_UTM = Transformer.from_crs(4326, EPSG, always_xy=True)
RECHTECK = (705_000.0, 5_706_000.0, 705_200.0, 5_706_100.0)


def _box(x0: float, y0: float, x1: float, y1: float) -> geometry.Ring:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _wgs84(ring: geometry.Ring) -> dict[str, Any]:
    return geometry.polygon_geojson([ZU_WGS84.transform(x, y) for x, y in ring])


def _utm(geojson: dict[str, Any]) -> geometry.Ring:
    return [ZU_UTM.transform(x, y) for x, y in geojson["coordinates"][0][:-1]]


def _im_rechteck(ring: geometry.Ring, rand: float = 1e-6) -> bool:
    x0, y0, x1, y1 = RECHTECK
    return all(x0 - rand <= x <= x1 + rand and y0 - rand <= y <= y1 + rand for x, y in ring)


def _mitte(ring: geometry.Ring) -> tuple[float, float]:
    return sum(x for x, _ in ring) / len(ring), sum(y for _, y in ring) / len(ring)


GEBIET = _wgs84(_box(*RECHTECK))


def _abstaende(punkte: list[tuple[float, float]]) -> list[float]:
    return [math.dist(a, b) for a, b in itertools.combinations(punkte, 2)]


# --- Stichprobenpläne ------------------------------------------------------------------------


def test_raster_liegt_im_gebiet_und_ist_wiederholbar() -> None:
    projiziert = sampling.area_in_utm(GEBIET)
    gebiet, epsg = projiziert.area, projiziert.epsg
    assert epsg == EPSG
    plan = sampling.grid(gebiet, spacing_m=20, plot_size_m2=4, seed=7, epsg=epsg)
    assert plan.design == "systematisch"
    assert 40 <= len(plan.centers) <= 50
    # Das Gebiet ist in UTM bis auf Rundung das Rechteck.
    assert all(_im_rechteck(q, 0.01) for q in plan.squares())
    # Abstand im Raster genau 20 m, kleinster Abstand zweier Mittelpunkte ebenso.
    assert min(_abstaende(plan.centers)) == pytest.approx(20, abs=1e-6)
    xs = sorted({round(x, 6) for x, _ in plan.centers})
    assert all(b - a == pytest.approx(20) for a, b in itertools.pairwise(xs))

    gleich = sampling.grid(gebiet, spacing_m=20, plot_size_m2=4, seed=7, epsg=epsg)
    assert gleich.centers == plan.centers
    anders = sampling.grid(gebiet, spacing_m=20, plot_size_m2=4, seed=8, epsg=epsg)
    assert anders.params["versatz_m"] != plan.params["versatz_m"]
    assert plan.as_json(gebiet.area)["gebiet_m2"] == pytest.approx(20_000, rel=1e-3)

    gedreht = sampling.grid(
        gebiet, spacing_m=20, plot_size_m2=4, seed=7, epsg=epsg, rotation_deg=30
    )
    assert gedreht.centers
    assert all(_im_rechteck(q, 0.01) for q in gedreht.squares())
    seite = gedreht.squares()[0]
    assert math.dist(seite[0], seite[1]) == pytest.approx(2)
    assert math.degrees(
        math.atan2(seite[1][1] - seite[0][1], seite[1][0] - seite[0][0])
    ) == pytest.approx(30)

    with pytest.raises(ValueError, match="größer"):
        sampling.grid(gebiet, spacing_m=1, plot_size_m2=4, seed=1, epsg=epsg)
    zu_gross = sampling.grid(gebiet, spacing_m=500, plot_size_m2=40_000, seed=1, epsg=epsg)
    assert zu_gross.hints == ["keine_flaeche_passt"]


def test_zufallsplan_mit_mindestabstand() -> None:
    projiziert = sampling.area_in_utm(GEBIET)
    gebiet, epsg = projiziert.area, projiziert.epsg
    plan = sampling.random_points(
        gebiet, count=30, min_distance_m=12, plot_size_m2=1, seed=3, epsg=epsg
    )
    assert len(plan.centers) == 30
    assert plan.hints == []
    assert min(_abstaende(plan.centers)) >= 12
    assert all(_im_rechteck(q, 0.01) for q in plan.squares())
    assert (
        sampling.random_points(
            gebiet, count=30, min_distance_m=12, plot_size_m2=1, seed=3, epsg=epsg
        ).centers
        == plan.centers
    )
    assert (
        sampling.random_points(
            gebiet, count=30, min_distance_m=12, plot_size_m2=1, seed=4, epsg=epsg
        ).centers
        != plan.centers
    )
    # Ohne Mindestabstand überlappen sich die Quadrate trotzdem nicht.
    dicht = sampling.random_points(
        gebiet, count=50, min_distance_m=0, plot_size_m2=16, seed=1, epsg=epsg
    )
    assert all(
        abs(a[0] - b[0]) >= 4 or abs(a[1] - b[1]) >= 4
        for a, b in itertools.combinations(dicht.centers, 2)
    )
    # Mehr, als hineinpasst, ergibt weniger Flächen und einen Hinweis.
    voll = sampling.random_points(
        gebiet, count=500, min_distance_m=40, plot_size_m2=1, seed=1, epsg=epsg
    )
    assert len(voll.centers) < 500
    assert voll.hints == ["weniger_als_angefordert"]
    assert min(_abstaende(voll.centers)) >= 40


def test_gebiet_muss_flaeche_sein() -> None:
    with pytest.raises(ValueError, match="Fläche"):
        sampling.area_in_utm({"type": "Point", "coordinates": [11.9, 51.4]})
    with pytest.raises(ValueError, match="geschlossen"):
        sampling.area_in_utm({"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1]]]})


def test_geometrie_mit_loch_und_einbuchtung() -> None:
    aussen = _box(0, 0, 100, 100)
    loch = _box(40, 40, 60, 60)
    gebiet = geometry.Area((geometry.Polygon(aussen, (loch,)),))
    assert gebiet.area == pytest.approx(10_000 - 400)
    assert not gebiet.contains_point(50, 50)
    assert gebiet.contains_point(10, 10)
    assert gebiet.contains_ring(_box(5, 5, 15, 15))
    # Quadrat um das Loch herum, alle Ecken liegen im Gebiet, das Loch liegt darin.
    assert not gebiet.contains_ring(_box(30, 30, 70, 70))
    # L-Form, das Quadrat überspannt die Einbuchtung.
    l_form = geometry.Area(
        (geometry.Polygon([(0, 0), (100, 0), (100, 50), (50, 50), (50, 100), (0, 100)]),)
    )
    assert not l_form.contains_ring(_box(40, 40, 60, 60))
    assert l_form.contains_ring(_box(10, 10, 40, 40))
    assert l_form.centroid() == pytest.approx((125 / 3, 125 / 3))
    plan = sampling.random_points(
        gebiet, count=40, min_distance_m=5, plot_size_m2=4, seed=2, epsg=EPSG
    )
    assert all(gebiet.contains_ring(q) for q in plan.squares())


# --- Schnittstelle -------------------------------------------------------------------------


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings)
    person = await konto(
        "erhebung@example.org", [Role.CONTRIBUTOR, Role.REVIEWER, Role.MANAGER, Role.ADMIN]
    )
    eigenes = await projekt("Erhebungen", [person])
    kopf = await sitzung(app, person)
    return Anlage(app, settings, kopf, eigenes.id, httpx.ASGITransport(app=app))


async def _anfrage(anlage: Anlage, methode: str, pfad: str, status: int, **werte: Any) -> Any:
    async with client_fuer(anlage.app) as client:
        antwort = await client.request(methode, f"/api/v1{pfad}", headers=anlage.kopf, **werte)
    assert antwort.status_code == status, antwort.text
    return antwort.json() if antwort.content else None


async def _erhebung(anlage: Anlage) -> dict[str, Any]:
    return dict(
        await _anfrage(
            anlage,
            "POST",
            f"/projects/{anlage.projekt_id}/surveys",
            201,
            json={
                "name": "Mähwiese Nord",
                "method": "QUADRAT",
                "sampling_design": "SYSTEMATIC",
                "start_date": "2026-05-01",
                "end_date": "2026-06-30",
                "area": GEBIET,
                "observers": ["Team A"],
                "protocol": {"wetter": "sonnig", "temperatur_c": 21.5},
            },
        )
    )


@pytest.mark.db
async def test_projekt_mitglieder_und_erhebung(anlage: Anlage) -> None:
    neu = await _anfrage(
        anlage,
        "POST",
        "/projects",
        201,
        json={"name": "Neues Projekt", "default_license": "CC0-1.0"},
    )
    assert neu["default_license"] == "CC0-1.0"
    zweite = await konto("mitglied@example.org", [Role.CONTRIBUTOR])
    mitglieder = await _anfrage(
        anlage,
        "POST",
        f"/projects/{neu['id']}/members",
        200,
        json={"email": "Mitglied@Example.org"},
    )
    assert [m["email"] for m in mitglieder] == ["erhebung@example.org", "mitglied@example.org"]
    assert mitglieder[1]["roles"] == ["CONTRIBUTOR"]
    await _anfrage(anlage, "POST", f"/projects/{neu['id']}/members", 422, json={"email": "x@y.z"})
    await _anfrage(anlage, "DELETE", f"/projects/{neu['id']}/members/{zweite.id}", 204)
    assert len(await _anfrage(anlage, "GET", f"/projects/{neu['id']}/members", 200)) == 1

    erhebung = await _erhebung(anlage)
    assert erhebung["status"] == "PLANNED"
    assert erhebung["total_area_m2"] == pytest.approx(20_000, rel=1e-3)
    assert erhebung["protocol"] == {"wetter": "sonnig", "temperatur_c": 21.5}
    assert erhebung["area"]["type"] == "MultiPolygon"
    liste = await _anfrage(anlage, "GET", f"/projects/{anlage.projekt_id}/surveys", 200)
    assert [e["id"] for e in liste] == [erhebung["id"]]
    await _anfrage(
        anlage,
        "PATCH",
        f"/surveys/{erhebung['id']}",
        422,
        json={"start_date": "2026-07-01", "end_date": "2026-06-01"},
    )
    laufend = await _anfrage(
        anlage, "PATCH", f"/surveys/{erhebung['id']}", 200, json={"status": "RUNNING"}
    )
    assert laufend["status"] == "RUNNING"
    fehler = await _anfrage(
        anlage, "PATCH", f"/surveys/{erhebung['id']}", 409, json={"status": "PLANNED"}
    )
    assert fehler["error"]["code"] == "statuswechsel"


@pytest.mark.db
async def test_probeflaechen_von_hand_import_und_plan(anlage: Anlage) -> None:
    erhebung = await _erhebung(anlage)
    pfad = f"/surveys/{erhebung['id']}/plots"
    quadrat = _wgs84(_box(705_010, 5_706_010, 705_012, 5_706_012))
    hand = await _anfrage(
        anlage,
        "POST",
        pfad,
        201,
        json={"type": "Feature", "geometry": quadrat, "properties": {"code": "H1"}},
    )
    (flaeche,) = hand["features"]
    assert flaeche["properties"]["code"] == "H1"
    assert flaeche["properties"]["origin"] == "MANUAL"
    assert flaeche["properties"]["area_m2"] == pytest.approx(4, rel=1e-3)

    importiert = await _anfrage(
        anlage,
        "POST",
        pfad,
        201,
        json={
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "geometry": quadrat, "properties": {"code": "H1"}},
                {"type": "Feature", "geometry": quadrat, "properties": {}},
            ],
        },
    )
    assert sorted(f["properties"]["code"] for f in importiert["features"]) == ["H1", "P2", "P3"]
    await _anfrage(
        anlage,
        "POST",
        pfad,
        422,
        json={"type": "Feature", "geometry": {"type": "Point", "coordinates": [11.9, 51.5]}},
    )

    plan_pfad = f"{pfad}/generate"
    raster = {"design": "systematisch", "spacing_m": 25, "plot_size_m2": 4, "seed": 11}
    await _anfrage(anlage, "POST", plan_pfad, 422, json=raster)
    erzeugt = await _anfrage(anlage, "POST", plan_pfad, 201, json=raster | {"replace": True})
    plan = erzeugt["plan"]
    assert plan["art"] == "systematisch"
    assert plan["startwert"] == 11
    assert plan["anzahl"] == len(erzeugt["plots"]["features"]) > 20
    for feature in erzeugt["plots"]["features"]:
        assert feature["properties"]["origin"] == "GRID"
        assert feature["properties"]["code"].startswith("R")
        assert _im_rechteck(_utm(feature["geometry"]), 0.01)
        assert feature["properties"]["area_m2"] == pytest.approx(4)
    zweiter = await _anfrage(anlage, "POST", plan_pfad, 201, json=raster | {"replace": True})
    assert [f["geometry"] for f in zweiter["plots"]["features"]] == [
        f["geometry"] for f in erzeugt["plots"]["features"]
    ]

    zufall = await _anfrage(
        anlage,
        "POST",
        plan_pfad,
        201,
        json={
            "design": "zufaellig",
            "count": 12,
            "min_distance_m": 15,
            "plot_size_m2": 1,
            "seed": 5,
            "replace": True,
        },
    )
    mitten = [_mitte(_utm(f["geometry"])) for f in zufall["plots"]["features"]]
    assert len(mitten) == 12
    assert min(_abstaende(mitten)) >= 15 - 0.01
    daten = await _anfrage(anlage, "GET", f"/surveys/{erhebung['id']}", 200)
    assert daten["sampling_design"] == "RANDOM"
    assert daten["plot_size_m2"] == 1
    assert daten["sampling_plan"]["mindestabstand_m"] == 15
    assert daten["plots"] == 12


async def _foto(
    anlage: Anlage,
    erhebung_id: str,
    punkt: tuple[float, float],
    genauigkeit: float | None = None,
) -> uuid.UUID:
    lon, lat = ZU_WGS84.transform(*punkt)
    async with db_session.session_scope() as db:
        foto = Photo(
            project_id=anlage.projekt_id,
            survey_id=uuid.UUID(erhebung_id),
            sha256=uuid.uuid4().hex * 2,
            storage_key=uuid.uuid4().hex * 2,
            file_name="ort.jpg",
            media_type="image/jpeg",
            width=10,
            height=10,
            size_bytes=100,
            license="CC0-1.0",
            location=WKTElement(f"POINT({lon} {lat})", srid=4326),
            location_source=Provenance.EXIF,
            location_accuracy_m=genauigkeit,
        )
        db.add(foto)
        await db.flush()
        return foto.id


def _flaeche(x: float, y: float, code: str) -> dict[str, Any]:
    polygon = _box(x, y, x + 2, y + 2)
    return {
        "type": "Feature",
        "geometry": _wgs84(polygon),
        "properties": {"code": code},
    }


@pytest.mark.db
async def test_zuordnung_ueber_den_ort(anlage: Anlage) -> None:
    erhebung = await _erhebung(anlage)
    flaechen = await _anfrage(
        anlage,
        "POST",
        f"/surveys/{erhebung['id']}/plots",
        201,
        json={
            "type": "FeatureCollection",
            "features": [
                _flaeche(705_010, 5_706_010, "A"),
                _flaeche(705_030, 5_706_010, "B"),
                _flaeche(705_036, 5_706_010, "C"),
            ],
        },
    )
    kennung = {f["properties"]["code"]: f["id"] for f in flaechen["features"]}
    innen = await _foto(anlage, erhebung["id"], (705_011, 5_706_011))
    puffer = await _foto(anlage, erhebung["id"], (705_015, 5_706_011), genauigkeit=5)
    weit = await _foto(anlage, erhebung["id"], (705_100, 5_706_080), genauigkeit=5)
    zwischen = await _foto(anlage, erhebung["id"], (705_034.5, 5_706_011), genauigkeit=10)
    von_hand = await _foto(anlage, erhebung["id"], (705_011, 5_706_011))
    ergebnis = await _anfrage(
        anlage,
        "PUT",
        f"/photos/{von_hand}/plot",
        200,
        json={"plot_id": kennung["B"]},
    )
    assert ergebnis["status"] == "abweichung"
    assert ergebnis["note"] == "Der Aufnahmeort liegt in Probefläche A."

    bericht = await _anfrage(anlage, "POST", f"/surveys/{erhebung['id']}/photos/assign", 200)
    assert bericht["counts"] == {
        "abweichung": 1,
        "ausserhalb": 1,
        "mehrdeutig": 1,
        "zugeordnet": 2,
    }
    abweichungen = {d["photo_id"]: d for d in bericht["deviations"]}
    assert abweichungen[str(weit)]["plot_id"] is None
    assert abweichungen[str(zwischen)]["status"] == "mehrdeutig"
    assert abweichungen[str(zwischen)]["plot_id"] == kennung["C"]
    async with db_session.session_scope() as db:
        a = await db.get(Photo, innen)
        b = await db.get(Photo, puffer)
        c = await db.get(Photo, von_hand)
        assert a is not None
        assert b is not None
        assert c is not None
        assert (str(a.plot_id), a.plot_source, a.plot_note) == (
            kennung["A"],
            Provenance.EXIF,
            None,
        )
        assert str(b.plot_id) == kennung["A"]
        assert b.plot_note == "Zugeordnet über den Puffer, 3,0 m entfernt."
        assert (str(c.plot_id), c.plot_source) == (kennung["B"], Provenance.REVIEW)

    # Probeflächen mit Fotos lassen sich weder entfernen noch neu erzeugen.
    fehler = await _anfrage(
        anlage, "DELETE", f"/surveys/{erhebung['id']}/plots/{kennung['A']}", 409
    )
    assert fehler["error"]["code"] == "probeflaeche_mit_fotos"
    raster = {"design": "systematisch", "spacing_m": 25, "plot_size_m2": 4, "replace": True}
    await _anfrage(anlage, "POST", f"/surveys/{erhebung['id']}/plots/generate", 409, json=raster)
    await _anfrage(anlage, "PUT", f"/photos/{von_hand}/plot", 200, json={"plot_id": None})
    await _anfrage(
        anlage, "PUT", f"/photos/{puffer}/plot", 422, json={"plot_id": str(uuid.uuid4())}
    )


@pytest.mark.db
async def test_upload_mit_ort_des_geraets_und_zuordnung(anlage: Anlage) -> None:
    """Der Feldmodus schickt den Ort der Ortung mit. Er gilt nur für Dateien ohne eigenen Ort."""
    erhebung = await _erhebung(anlage)
    flaechen = await _anfrage(
        anlage,
        "POST",
        f"/surveys/{erhebung['id']}/plots",
        201,
        json={
            "type": "FeatureCollection",
            "features": [_flaeche(705_010, 5_706_010, "A"), _flaeche(705_050, 5_706_010, "B")],
        },
    )
    kennung = {f["properties"]["code"]: f["id"] for f in flaechen["features"]}
    # Drei Meter neben Fläche B, die Genauigkeit von 5 m reicht für die Zuordnung über den Puffer.
    lon, lat = ZU_WGS84.transform(705_055, 5_706_011)
    pfad = f"/projects/{anlage.projekt_id}/photos"
    ort = {"lat": str(lat), "lon": str(lon), "location_accuracy_m": "5"}
    ohne = await _anfrage(
        anlage,
        "POST",
        pfad,
        201,
        files=[("files", ("feld.jpg", jpeg_mit_exif(ort=None, saat=31)))],
        data={"survey_id": erhebung["id"], **ort},
    )
    mit = await _anfrage(
        anlage,
        "POST",
        pfad,
        201,
        files=[("files", ("exif.jpg", jpeg_mit_exif(saat=32)))],
        data={"survey_id": erhebung["id"], **ort},
    )
    geraet = await _anfrage(anlage, "GET", f"/photos/{ohne['results'][0]['photo_id']}", 200)
    assert geraet["location_source"] == "DEVICE"
    assert geraet["location_accuracy_m"] == 5
    assert geraet["location"] == pytest.approx({"lat": lat, "lon": lon})
    assert geraet["plot_id"] == kennung["B"]
    assert not [b for b in geraet["quality_findings"] if b.get("code") == "ort_fehlt"]
    exif = await _anfrage(anlage, "GET", f"/photos/{mit['results'][0]['photo_id']}", 200)
    assert exif["location_source"] == "EXIF"
    assert exif["location"] == pytest.approx({"lat": 52.512345, "lon": 13.401234}, abs=1e-5)

    for daten in ({"lat": str(lat)}, {"location_accuracy_m": "5"}, {"lat": "91", "lon": "0"}):
        fehler = await _anfrage(
            anlage,
            "POST",
            pfad,
            422,
            files=[("files", ("x.jpg", jpeg_mit_exif(ort=None, saat=33)))],
            data={"survey_id": erhebung["id"], **daten},
        )
        assert fehler["error"]["code"]


@pytest.mark.db
async def test_abgeschlossene_erhebung_ist_schreibgeschuetzt(anlage: Anlage) -> None:
    erhebung = await _erhebung(anlage)
    pfad = f"/surveys/{erhebung['id']}"
    flaeche = await _anfrage(
        anlage,
        "POST",
        f"{pfad}/plots",
        201,
        json={"type": "FeatureCollection", "features": [_flaeche(705_010, 5_706_010, "A")]},
    )
    foto = await _foto(anlage, erhebung["id"], (705_011, 5_706_011))
    await _anfrage(anlage, "PATCH", pfad, 200, json={"status": "CLOSED"})

    gesperrt = [
        ("PATCH", pfad, {"json": {"name": "Neu"}}),
        ("PATCH", pfad, {"json": {"status": "RUNNING"}}),
        ("POST", f"{pfad}/plots", {"json": {"type": "Feature", "geometry": GEBIET}}),
        (
            "POST",
            f"{pfad}/plots/generate",
            {"json": {"design": "zufaellig", "count": 2, "plot_size_m2": 1, "replace": True}},
        ),
        ("POST", f"{pfad}/photos/assign", {}),
        ("PUT", f"/photos/{foto}/plot", {"json": {"plot_id": None}}),
        ("PATCH", f"/photos/{foto}", {"json": {"lat": 51.5, "lon": 11.9}}),
        ("DELETE", f"{pfad}/plots/{flaeche['features'][0]['id']}", {}),
        (
            "POST",
            f"/projects/{anlage.projekt_id}/photos",
            {
                "files": [("files", ("neu.jpg", jpeg_mit_exif()))],
                "data": {"survey_id": erhebung["id"]},
            },
        ),
    ]
    for methode, ziel, werte in gesperrt:
        fehler = await _anfrage(anlage, methode, ziel, 409, **werte)
        assert fehler["error"]["code"] == "erhebung_abgeschlossen", (methode, ziel)

    # Die Begutachtung bleibt möglich, etwa die Aufnahmeart.
    await _anfrage(
        anlage, "PUT", f"/photos/{foto}/capture-kind", 200, json={"capture_kind": "TOPDOWN"}
    )
    assert (await _anfrage(anlage, "GET", pfad, 200))["status"] == "CLOSED"


@pytest.mark.db
async def test_karte_der_erhebung(anlage: Anlage) -> None:
    """Die Karte liefert Fotos mit und ohne Ort, Probeflächen, Kronen und Landbedeckung."""
    erhebung = await _erhebung(anlage)
    flaechen = await _anfrage(
        anlage,
        "POST",
        f"/surveys/{erhebung['id']}/plots",
        201,
        json={"type": "FeatureCollection", "features": [_flaeche(705_010, 5_706_010, "A")]},
    )
    flaeche_id = uuid.UUID(flaechen["features"][0]["id"])
    mit_ort = await _foto(anlage, erhebung["id"], (705_011, 5_706_011))
    ohne_ort = await _foto(anlage, erhebung["id"], (705_011, 5_706_011))
    async with db_session.session_scope() as db:
        foto = await db.get(Photo, ohne_ort)
        assert foto is not None
        foto.location = None
        foto.location_source = None
        db.add_all(
            [
                SpeciesPrediction(
                    photo_id=mit_ort,
                    model="simulator",
                    model_revision="1",
                    code_version="test",
                    set_level=0.9,
                    temperature=1.0,
                    prior_used=False,
                    needs_review=True,
                    review_reasons=["menge_gross"],
                ),
                HabitatContext(photo_id=mit_ort, landcover_class="30"),
                HabitatContext(plot_id=flaeche_id, landcover_class="40"),
                Detection(
                    photo_id=mit_ort,
                    kind=DetectionKind.CROWN,
                    label="Krone",
                    bbox=[0, 0, 4, 4],
                    probability=0.8,
                    area_m2=12.5,
                    origin=Provenance.MODEL,
                    geom=WKTElement(
                        "POLYGON((12.0 51.0, 12.0001 51.0, 12.0001 51.0001, 12.0 51.0))", srid=4326
                    ),
                ),
                Detection(
                    photo_id=mit_ort,
                    kind=DetectionKind.CROWN,
                    label="Krone",
                    bbox=[0, 0, 4, 4],
                    origin=Provenance.MODEL,
                    status=ResultStatus.REJECTED,
                    geom=WKTElement(
                        "POLYGON((12.0 51.0, 12.0001 51.0, 12.0001 51.0001, 12.0 51.0))", srid=4326
                    ),
                ),
            ]
        )

    karte = await _anfrage(anlage, "GET", f"/surveys/{erhebung['id']}/map", 200)
    assert karte["area"]["type"] == "MultiPolygon"
    assert karte["plot_extent"]["type"] == "Polygon"
    [punkt] = karte["photos"]["features"]
    assert punkt["id"] == str(mit_ort)
    assert punkt["geometry"]["type"] == "Point"
    assert punkt["properties"]["uncertain"] is True
    assert punkt["properties"]["landcover"] == 30
    assert [f["id"] for f in karte["photos_without_location"]] == [str(ohne_ort)]
    assert karte["photos_without_location"][0]["uncertain"] is False
    [flaeche] = karte["plots"]["features"]
    assert (flaeche["properties"]["code"], flaeche["properties"]["landcover"]) == ("A", 40)
    assert len(karte["crowns"]["features"]) == 1
    assert karte["aerials"] == {"type": "FeatureCollection", "features": []}
    assert karte["landcover"]["classes"] == {
        "30": {"de": "Grünland", "en": "Grassland"},
        "40": {"de": "Ackerland", "en": "Cropland"},
    }
    assert "WorldCover" in karte["landcover"]["source"]

    fremd = await konto("fremd@example.org", [Role.CONTRIBUTOR])
    async with client_fuer(anlage.app) as client:
        antwort = await client.get(
            f"/api/v1/surveys/{erhebung['id']}/map", headers=await sitzung(anlage.app, fremd)
        )
    assert antwort.status_code == 403


@pytest.mark.db
async def test_karte_nennt_genauigkeit_und_herkunft_des_orts(anlage: Anlage) -> None:
    """Die Karte erfährt je Foto den Halbmesser der Ortsunsicherheit und die Herkunft des Orts."""
    erhebung = await _erhebung(anlage)
    genau = await _foto(anlage, erhebung["id"], (705_011, 5_706_011), 5.0)
    grob = await _foto(anlage, erhebung["id"], (705_011, 5_706_011), 6000.0)
    ohne = await _foto(anlage, erhebung["id"], (705_011, 5_706_011))
    async with db_session.session_scope() as db:
        foto = await db.get(Photo, grob)
        assert foto is not None
        foto.location_source = Provenance.IMPORT
    # Ein Ort von der Karte trägt keine Genauigkeit, die frühere Angabe entfällt.
    await _anfrage(anlage, "PATCH", f"/photos/{ohne}", 200, json={"lat": 51.5, "lon": 11.9})

    karte = await _anfrage(anlage, "GET", f"/surveys/{erhebung['id']}/map", 200)
    angaben = {
        f["id"]: (f["properties"]["location_accuracy_m"], f["properties"]["location_source"])
        for f in karte["photos"]["features"]
    }
    assert angaben == {
        str(genau): (5.0, "EXIF"),
        str(grob): (6000.0, "IMPORT"),
        str(ohne): (None, "MAP"),
    }


@pytest.mark.db
async def test_karte_nennt_umrisse_georeferenzierter_luftbilder(
    anlage: Anlage, tmp_path: Path
) -> None:
    """Der Umriss eines Luftbilds nennt die Ecken in der Reihenfolge des Bildes, auch gedreht."""
    erhebung = await _erhebung(anlage)
    ecke = (705_020.0, 5_706_080.0)
    # Ein nach Norden ausgerichtetes Bild und eines, das um 30 Grad gedreht im Raster liegt.
    winkel = math.radians(30)
    gedreht = (
        0.5 * math.cos(winkel),
        0.5 * math.sin(winkel),
        705_100.0,
        -0.5 * math.sin(winkel),
        0.5 * math.cos(winkel) * -1,
        5_706_060.0,
    )
    fotos: dict[str, str] = {}
    for name, lage in (("nord.tif", {"ecke": ecke}), ("gedreht.tif", {"transformation": gedreht})):
        pfad = tmp_path / name
        geotiff(pfad, aufloesung=0.5, daten=np.asarray(_bild(300, 200, len(fotos) + 3)), **lage)
        async with client_fuer(anlage.app) as client:
            antwort = await client.post(
                f"/api/v1/projects/{anlage.projekt_id}/photos",
                files=[("files", (name, pfad.read_bytes()))],
                data={"survey_id": erhebung["id"]},
                headers=anlage.kopf,
            )
        assert antwort.status_code == 201, antwort.text
        fotos[name] = str(antwort.json()["results"][0]["photo_id"])
    ohne_bezug = await _foto(anlage, erhebung["id"], (705_011, 5_706_011))

    karte = await _anfrage(anlage, "GET", f"/surveys/{erhebung['id']}/map", 200)
    umrisse = {f["id"]: f for f in karte["aerials"]["features"]}
    assert set(umrisse) == set(fotos.values())
    assert str(ohne_bezug) not in umrisse
    assert len(karte["photos"]["features"]) == 3

    nord = umrisse[fotos["nord.tif"]]
    assert nord["properties"] == {"id": fotos["nord.tif"], "file_name": "nord.tif"}
    assert nord["geometry"]["type"] == "Polygon"
    [ring] = nord["geometry"]["coordinates"]
    assert len(ring) == 5
    assert ring[0] == ring[-1]
    # 300 mal 200 Pixel mit 0,5 m: oben links die Ecke der Datei, dann im Uhrzeigersinn.
    erwartet = [(0, 0), (150, 0), (150, -100), (0, -100)]
    for punkt, (dx, dy) in zip(ring[:4], erwartet, strict=True):
        x, y = ZU_UTM.transform(punkt[0], punkt[1])
        assert (x, y) == pytest.approx((ecke[0] + dx, ecke[1] + dy), abs=0.01)

    [ring] = umrisse[fotos["gedreht.tif"]]["geometry"]["coordinates"]
    a, b, c, d, e, f = gedreht
    for punkt, (spalte, zeile) in zip(
        ring[:4], [(0, 0), (300, 0), (300, 200), (0, 200)], strict=True
    ):
        x, y = ZU_UTM.transform(punkt[0], punkt[1])
        assert (x, y) == pytest.approx(
            (a * spalte + b * zeile + c, d * spalte + e * zeile + f), abs=0.01
        )

    # Die Vorschau, die die Karte auf den Umriss legt, zeigt das ganze Bild im selben Seitenmaß.
    async with client_fuer(anlage.app) as client:
        vorschau = await client.get(
            f"/api/v1/photos/{fotos['nord.tif']}/image/klein", headers=anlage.kopf
        )
    assert vorschau.status_code == 200
    assert vorschau.headers["content-type"] == "image/webp"
    with Image.open(io.BytesIO(vorschau.content)) as bild:
        assert bild.size == (300, 200)


# --- Geometrien mit Höhe, überlappende Flächen, große Erhebungen ----------------------------


def _mit_hoehe(geojson: dict[str, Any], hoehe: float = 100.0) -> dict[str, Any]:
    def tiefer(teil: Any) -> Any:
        if teil and isinstance(teil[0], int | float):
            return [*teil, hoehe]
        return [tiefer(t) for t in teil]

    return {"type": geojson["type"], "coordinates": tiefer(geojson["coordinates"])}


@pytest.mark.db
async def test_geometrien_mit_hoehe_ergeben_dieselbe_flaeche(anlage: Anlage) -> None:
    erhebung = await _erhebung(anlage)
    eben = _wgs84(_box(705_010, 5_706_010, 705_030, 5_706_025))
    pfad = f"/surveys/{erhebung['id']}/plots"
    await _anfrage(
        anlage,
        "POST",
        pfad,
        201,
        json={"type": "Feature", "geometry": eben, "properties": {"code": "XY"}},
    )
    await _anfrage(
        anlage,
        "POST",
        pfad,
        201,
        json={
            "type": "Feature",
            "geometry": _mit_hoehe(eben),
            "properties": {"code": "XYZ"},
        },
    )
    sammlung = await _anfrage(
        anlage,
        "POST",
        pfad,
        201,
        json={
            "type": "FeatureCollection",
            "features": [
                {"geometry": _mit_hoehe(eben, 87.5), "properties": {"code": "Import"}},
            ],
        },
    )
    flaechen = {f["properties"]["code"]: f for f in sammlung["features"]}
    assert set(flaechen) == {"XY", "XYZ", "Import"}
    for code in ("XYZ", "Import"):
        assert flaechen[code]["geometry"] == flaechen["XY"]["geometry"]
        assert flaechen[code]["properties"]["area_m2"] == flaechen["XY"]["properties"]["area_m2"]
    assert flaechen["XY"]["properties"]["area_m2"] == pytest.approx(300, rel=0.01)

    vorher = await _anfrage(anlage, "GET", f"/surveys/{erhebung['id']}", 200)
    geaendert = await _anfrage(
        anlage,
        "PATCH",
        f"/surveys/{erhebung['id']}",
        200,
        json={"area": _mit_hoehe(GEBIET)},
    )
    assert geaendert["area"] == vorher["area"]
    multi = {"type": "MultiPolygon", "coordinates": [_mit_hoehe(GEBIET)["coordinates"]]}
    geaendert = await _anfrage(
        anlage, "PATCH", f"/surveys/{erhebung['id']}", 200, json={"area": multi}
    )
    assert geaendert["area"] == vorher["area"]

    # Positionen ohne zwei endliche Zahlen bleiben ungültig.
    for kaputt in (
        [[[12.0, 51.0], [12.1, 51.0], [12.1, "51.1"], [12.0, 51.0]]],
        [[[12.0, 51.0], [12.1, 51.0], [12.1], [12.0, 51.0]]],
        [[[12.0, 51.0], [12.1, 51.0], [True, 51.1], [12.0, 51.0]]],
    ):
        antwort = await _anfrage(
            anlage,
            "POST",
            pfad,
            422,
            json={"type": "Feature", "geometry": {"type": "Polygon", "coordinates": kaputt}},
        )
        assert antwort["error"]["fields"] == ["features.0.geometry"]


@pytest.mark.db
async def test_handzuordnung_in_der_schnittmenge_zweier_flaechen(anlage: Anlage) -> None:
    erhebung = await _erhebung(anlage)
    flaechen = await _anfrage(
        anlage,
        "POST",
        f"/surveys/{erhebung['id']}/plots",
        201,
        json={
            "type": "FeatureCollection",
            "features": [
                {
                    "geometry": _wgs84(_box(705_010, 5_706_010, 705_014, 5_706_014)),
                    "properties": {"code": "A"},
                },
                {
                    "geometry": _wgs84(_box(705_012, 5_706_011, 705_016, 5_706_015)),
                    "properties": {"code": "B"},
                },
            ],
        },
    )
    kennung = {f["properties"]["code"]: f["id"] for f in flaechen["features"]}
    in_beiden = await _foto(anlage, erhebung["id"], (705_013, 5_706_012))
    nur_in_a = await _foto(anlage, erhebung["id"], (705_010.5, 5_706_010.5))

    for code in ("B", "A"):
        ergebnis = await _anfrage(
            anlage, "PUT", f"/photos/{in_beiden}/plot", 200, json={"plot_id": kennung[code]}
        )
        assert (ergebnis["status"], ergebnis["note"]) == ("von_hand", None)
        assert ergebnis["plot_id"] == kennung[code]

    ergebnis = await _anfrage(
        anlage, "PUT", f"/photos/{nur_in_a}/plot", 200, json={"plot_id": kennung["B"]}
    )
    assert ergebnis["status"] == "abweichung"
    assert ergebnis["note"] == "Der Aufnahmeort liegt in Probefläche A."

    bericht = await _anfrage(anlage, "POST", f"/surveys/{erhebung['id']}/photos/assign", 200)
    assert bericht["counts"] == {"abweichung": 1, "von_hand": 1}
    assert [d["photo_id"] for d in bericht["deviations"]] == [str(nur_in_a)]


@pytest.mark.db
async def test_kennzahlen_und_blaettern_ueber_alle_fotos_der_erhebung(anlage: Anlage) -> None:
    erhebung = await _erhebung(anlage)
    beginn = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)
    async with db_session.session_scope() as db:
        fotos = [
            Photo(
                project_id=anlage.projekt_id,
                survey_id=uuid.UUID(erhebung["id"]),
                sha256=f"{nummer:064x}",
                storage_key=uuid.uuid4().hex,
                file_name=f"foto-{nummer:03d}.jpg",
                media_type="image/jpeg",
                width=10,
                height=10,
                size_bytes=100,
                license="CC0-1.0",
                captured_at=beginn if nummer < 500 else datetime(2026, 6, 12, 15, 0, tzinfo=UTC),
                exif={"kameramodell": "Kamera A" if nummer < 500 else "Kamera B"},
                created_at=beginn + timedelta(seconds=nummer),
            )
            for nummer in range(501)
        ]
        db.add_all(fotos)
        await db.flush()
        kennungen = [str(f.id) for f in fotos]

    daten = await _anfrage(anlage, "GET", f"/surveys/{erhebung['id']}", 200)
    assert daten["photos"] == 501
    assert daten["captured_from"].startswith("2026-06-01")
    assert daten["captured_to"].startswith("2026-06-12")
    assert daten["cameras"] == ["Kamera A", "Kamera B"]

    letztes = await _anfrage(anlage, "GET", f"/photos/{kennungen[-1]}/neighbors", 200)
    assert (letztes["position"], letztes["total"], letztes["next"]) == (501, 501, None)
    assert letztes["previous"] == {"id": kennungen[499], "file_name": "foto-499.jpg"}
    erstes = await _anfrage(anlage, "GET", f"/photos/{kennungen[0]}/neighbors", 200)
    assert (erstes["position"], erstes["previous"]) == (1, None)
    assert erstes["next"]["id"] == kennungen[1]
    mitte = await _anfrage(anlage, "GET", f"/photos/{kennungen[250]}/neighbors", 200)
    assert (mitte["position"], mitte["previous"]["id"], mitte["next"]["id"]) == (
        251,
        kennungen[249],
        kennungen[251],
    )
    # Dieselbe Reihenfolge wie die Fotoliste.
    seite = await _anfrage(
        anlage,
        "GET",
        f"/projects/{anlage.projekt_id}/photos?survey_id={erhebung['id']}&limit=500&offset=500",
        200,
    )
    assert [f["id"] for f in seite] == [kennungen[500]]


@pytest.mark.db
async def test_flaechen_und_protokoll_nur_mit_endlichen_zahlen(anlage: Anlage) -> None:
    pfad = f"/api/v1/projects/{anlage.projekt_id}/surveys"
    kopf = anlage.kopf | {"content-type": "application/json"}
    async with client_fuer(anlage.app) as client:
        flaeche = await client.post(
            pfad, headers=kopf, content=b'{"name": "A", "total_area_m2": 1e309}'
        )
        protokoll = await client.post(
            pfad, headers=kopf, content=b'{"name": "B", "protocol": {"temperatur": 1e309}}'
        )
        riesig = await client.post(pfad, headers=kopf, json={"name": "C", "total_area_m2": 2e12})
        gueltig = await client.post(pfad, headers=kopf, json={"name": "D", "total_area_m2": 5000})
        aendern = await client.patch(
            f"/api/v1/surveys/{gueltig.json()['id']}",
            headers=kopf,
            content=b'{"protocol": {"wind": NaN}, "total_area_m2": -Infinity}',
        )
        liste = await client.get(pfad, headers=anlage.kopf)
    for antwort, felder in (
        (flaeche, ["total_area_m2"]),
        (protokoll, ["protocol.temperatur"]),
        (riesig, ["total_area_m2"]),
        (aendern, ["protocol.wind", "total_area_m2"]),
    ):
        assert antwort.status_code == 422, antwort.text
        assert antwort.json()["error"]["code"] == "eingabe_ungueltig"
        assert antwort.json()["error"]["fields"] == felder
    assert gueltig.status_code == 201
    assert [(e["name"], e["total_area_m2"]) for e in liste.json()] == [("D", 5000.0)]


@pytest.mark.db
async def test_update_leert_unendliche_gesamtflaechen(anlage: Anlage) -> None:
    erhebung = await _erhebung(anlage)
    async with db_session.session_scope() as db:
        zeile = await db.get(Survey, uuid.UUID(erhebung["id"]))
        assert zeile is not None
        zeile.total_area_m2 = math.inf
    migration = _migration("0011_endliche_gesamtflaechen")
    async with db_session.engine().begin() as conn:
        assert await conn.run_sync(migration.clear) == 1
    async with db_session.session_scope() as db:
        zeile = await db.get(Survey, uuid.UUID(erhebung["id"]))
        assert zeile is not None
        assert zeile.total_area_m2 is None
    dichte = await _anfrage(anlage, "GET", f"/surveys/{erhebung['id']}/density", 200)
    assert dichte["total_area_m2"] is None


def _migration(name: str) -> Any:
    pfad = Path(feldblick.__file__).parent / "migrations" / "versions" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"migration_{name}", pfad)
    assert spec is not None
    assert spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul
