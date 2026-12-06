"""Lebensraumkontext je Foto und Probefläche mit Simulator und Dienst-Attrappen."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text

from analyse_simulator.worker import Simulator
from feldblick import external
from feldblick import worker as app_worker
from feldblick.analysis import habitat, pathways
from feldblick.config import Settings, hash_token
from feldblick.db import session as db_session
from feldblick.db.models import (
    HabitatContext,
    Photo,
    Plot,
    PlotOrigin,
    Role,
    SamplingDesign,
    Survey,
    SurveyMethod,
)
from feldblick.geo import protected
from feldblick_protokoll import HABITATS, Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

from .bilder import jpeg_mit_exif
from .geodaten_hilfen import (
    ORT_GRUENLAND,
    Bereichsdienst,
    WfsDienst,
    gebiet,
    landbedeckung_tif,
    utm_rechteck,
)
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .test_bildzuordnung import hochladen, kette, simulator_zuordnen
from .worker_hilfen import TOKEN, Anlage

REGELN = pathways.active().habitat


def _werte(haupt: str, anteil: float) -> dict[str, float]:
    rest = (1 - anteil) / (len(HABITATS) - 1)
    return {h: anteil if h == haupt else rest for h in HABITATS}


def test_abgleich_mit_der_landbedeckung() -> None:
    gruenland = {"klasse": 30, "anteile": {"30": 0.85, "40": 0.15}}
    gleich = habitat.compare(_werte("gruenland", 0.7), gruenland, REGELN)
    assert gleich is not None
    assert gleich.status == "uebereinstimmung"
    assert gleich.sentence() is None

    widerspruch = habitat.compare(_werte("wald", 0.7), gruenland, REGELN)
    assert widerspruch is not None
    assert widerspruch.status == "widerspruch"
    assert widerspruch.landcover == [30]
    satz = widerspruch.sentence()
    assert satz is not None
    assert "Wald" in satz
    assert "Grünland" in satz
    assert "70 Prozent" in satz

    # Ein Anteil ab min_share im Umkreis zählt mit, hier Acker zu 25 Prozent.
    gemischt = {"klasse": 30, "anteile": {"30": 0.75, "40": 0.25}}
    acker = habitat.compare(_werte("acker", 0.6), gemischt, REGELN)
    assert acker is not None
    assert (acker.status, acker.landcover) == ("uebereinstimmung", [30, 40])

    unsicher = habitat.compare(_werte("wald", 0.3), gruenland, REGELN)
    assert unsicher is not None
    assert unsicher.status == "nicht_beurteilt"
    assert unsicher.sentence() is None

    assert habitat.compare(None, gruenland, REGELN) is None
    assert habitat.compare(_werte("wald", 0.7), {"status": "abgeschaltet"}, REGELN) is None


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings = einstellungen(
        DATA_DIR=str(tmp_path / "daten"),
        WORKER_TOKENS=hash_token(TOKEN),
        WORLDCOVER_URL="https://landbedeckung.test/karten/{tile}.tif",
    )
    app = baue_app(settings)
    person = await konto("lebensraum@example.org", [Role.CONTRIBUTOR, Role.REVIEWER])
    eigenes = await projekt("Lebensraum", [person])
    kopf = await sitzung(app, person)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings, kopf, eigenes.id, transport)


async def _schutzgebiete(settings: Settings) -> None:
    lat, lon = ORT_GRUENLAND
    ffh = protected.BY_CODE["FFH"]
    nsg = protected.BY_CODE["NSG"]
    dienst = WfsDienst(
        {
            ffh.layer: [
                gebiet("FFH-7", "Auenwald", utm_rechteck(lat, lon, (-500, 500), (-500, 500)))
            ],
            nsg.layer: [
                gebiet("NSG-7", "Hangwiese", utm_rechteck(lat, lon, (1000, 3000), (-1000, 1000)))
            ],
        }
    )
    async with (
        db_session.session_scope() as session,
        httpx.AsyncClient(transport=dienst.transport()) as http,
    ):
        await protected.import_all(session, settings, http, [ffh, nsg])


async def _lebensraum_simulieren(anlage: Anlage, tmp_path: Path, foto_id: str, art: str) -> None:
    async with db_session.session_scope() as db:
        await db.execute(
            text(
                "UPDATE job SET params = params || jsonb_build_object('sim_habitat', "
                "CAST(:h AS text)) WHERE photo_id = :p AND kind = 'habitat'"
            ),
            {"h": art, "p": uuid.UUID(foto_id)},
        )
    faehigkeiten = Capabilities(
        worker_id="sim-lebensraum",
        queues=["CPU"],
        kinds=["habitat"],
        device="cpu",
        code_version="t",
    )
    client = WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)
    simulator = Simulator("sim-lebensraum", tmp_path, scenario="normal")
    assert await run(client, simulator.analyse, tmp_path, wait_seconds=0, idle_exit_seconds=0) == 1


async def _app_aufgaben(anlage: Anlage) -> int:
    anzahl = 0
    while await app_worker.run_one(anlage.settings, "app-test"):
        anzahl += 1
    return anzahl


async def _get(anlage: Anlage, pfad: str, status: int = 200) -> Any:
    async with client_fuer(anlage.app) as client:
        antwort = await client.get(pfad, headers=anlage.kopf)
    assert antwort.status_code == status, antwort.text
    return antwort.json()


async def _post(anlage: Anlage, pfad: str, status: int = 202) -> Any:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(pfad, headers=anlage.kopf)
    assert antwort.status_code == status, antwort.text
    return antwort.json()


@pytest.mark.db
async def test_kontext_mit_widerspruch_und_belegen(anlage: Anlage, tmp_path: Path) -> None:
    dienst = Bereichsdienst({"N51E012.tif": landbedeckung_tif()})
    lat, lon = ORT_GRUENLAND
    foto_id = await hochladen(anlage, jpeg_mit_exif(ort=(lat, lon)), "landschaft.jpg")
    await simulator_zuordnen(anlage, foto_id, "LANDSCAPE", tmp_path)
    jobs = {j.params["pathway"]: j for j in await kette(foto_id)}
    assert set(jobs) == {"habitat", "habitat_context"}
    assert set(jobs["habitat"].params["prompts"]) == set(HABITATS)
    assert jobs["habitat"].params["prompt_set"] == REGELN.prompt_set

    # Ohne Netz und ohne Zwischenspeicher entsteht der Kontext mit Grund statt Landbedeckung.
    assert await _app_aufgaben(anlage) == 1
    erst = (await _get(anlage, f"/api/v1/photos/{foto_id}/context"))["context"]
    assert erst["landcover"]["status"] == "nicht_erreichbar"
    assert erst["nearest_protected_area"] == {"status": "nicht_importiert"}
    assert erst["evidence"] == []

    await _schutzgebiete(anlage.settings)
    external.TRANSPORT = dienst.transport()
    auftrag = await _post(anlage, f"/api/v1/photos/{foto_id}/context")
    offen = await _get(anlage, f"/api/v1/photos/{foto_id}/context")
    assert offen["open_job"] == {"id": auftrag["job_id"], "status": "QUEUED"}
    assert await _app_aufgaben(anlage) == 1

    daten = await _get(anlage, f"/api/v1/photos/{foto_id}/context")
    kontext = daten["context"]
    assert daten["has_location"] is True
    assert daten["open_job"] is None
    assert kontext["landcover"]["status"] == "ok"
    assert kontext["landcover"]["klasse"] == 30
    assert kontext["landcover"]["anteile"] == {"30": 1.0}
    assert [g["name"] for g in kontext["protected_areas"]] == ["Auenwald"]
    assert kontext["protected_areas"][0]["angabe"] == "laut BfN"
    naechstes = kontext["nearest_protected_area"]
    assert (naechstes["kategorie"], naechstes["abstand_m"]) == ("NSG", 1000.0)
    assert kontext["elevation"] == {"wert_m": None, "status": "nicht_erhoben"}
    assert kontext["habitat_suggestion"] is None
    assert kontext["conflict"] is None
    arten = sorted(b["kind"] for b in kontext["evidence"])
    assert arten == ["LANDCOVER", "PROTECTED_AREA", "PROTECTED_AREA"]
    landbedeckung = next(b for b in kontext["evidence"] if b["kind"] == "LANDCOVER")
    assert landbedeckung["license"] == "CC BY 4.0"
    assert "10.5281/zenodo.7254221" in landbedeckung["citation"]
    gebiet_beleg = next(b for b in kontext["evidence"] if b["kind"] == "PROTECTED_AREA")
    assert gebiet_beleg["license"] == "dl-de/by-2-0"
    assert [q["license"] for q in kontext["sources"]] == ["CC BY 4.0", "dl-de/by-2-0"]
    assert daten["labels"]["saum_hecke"] == {
        "de": "Saum und Hecke",
        "en": "Field margin and hedgerow",
    }

    # Der Vorschlag aus dem Foto kommt nach dem Kontext und erzeugt den Widerspruch.
    await _lebensraum_simulieren(anlage, tmp_path, foto_id, "wald")
    kontext = (await _get(anlage, f"/api/v1/photos/{foto_id}/context"))["context"]
    vorschlag = kontext["habitat_suggestion"]
    assert vorschlag["vorschlag"] == "wald"
    assert vorschlag["automatisch"] is True
    assert vorschlag["modell"]
    assert vorschlag["auftrag"]
    assert kontext["comparison"]["status"] == "widerspruch"
    assert kontext["comparison"]["passende_lebensraeume"] == [
        "gruenland",
        "bluehstreifen",
        "saum_hecke",
    ]
    assert "Wald" in kontext["conflict"]
    assert "Grünland" in kontext["conflict"]

    # Neu erhoben bleibt der Vorschlag erhalten, der alte Kontext ist nicht mehr aktuell.
    await _post(anlage, f"/api/v1/photos/{foto_id}/context")
    assert await _app_aufgaben(anlage) == 1
    neu = (await _get(anlage, f"/api/v1/photos/{foto_id}/context"))["context"]
    assert neu["id"] != kontext["id"]
    assert neu["habitat_suggestion"]["vorschlag"] == "wald"
    assert neu["conflict"] == kontext["conflict"]
    async with db_session.session_scope() as db:
        zeilen = list(
            await db.scalars(
                select(HabitatContext.current).where(HabitatContext.photo_id == uuid.UUID(foto_id))
            )
        )
    assert sorted(zeilen) == [False, False, True]

    # Die Belegliste des Fotos nennt jeden Beleg einmal mit seinem Zweck.
    belege = await _get(anlage, f"/api/v1/photos/{foto_id}/evidence")
    aktuell = {b["id"] for b in neu["evidence"]}
    assert aktuell <= {b["id"] for b in belege}
    assert len({b["id"] for b in belege}) == len(belege)
    assert all("kontext" in b["uses"] for b in belege if b["id"] in aktuell)
    assert {b["kind"] for b in belege} == {"LANDCOVER", "PROTECTED_AREA"}


@pytest.mark.db
async def test_kontext_der_probeflaeche_und_karte(anlage: Anlage, tmp_path: Path) -> None:
    external.TRANSPORT = Bereichsdienst({"N51E012.tif": landbedeckung_tif()}).transport()
    await _schutzgebiete(anlage.settings)
    lat, lon = ORT_GRUENLAND
    foto_id = await hochladen(anlage, jpeg_mit_exif(ort=(lat, lon)), "schraeg.jpg")
    await simulator_zuordnen(anlage, foto_id, "OBLIQUE", tmp_path)
    await _lebensraum_simulieren(anlage, tmp_path, foto_id, "gruenland")
    ring = utm_rechteck(lat, lon, (-10, 10), (-10, 10))
    async with db_session.session_scope() as db:
        erhebung = Survey(
            project_id=anlage.projekt_id,
            name="Wiese",
            method=SurveyMethod.QUADRAT,
            sampling_design=SamplingDesign.RANDOM,
        )
        db.add(erhebung)
        await db.flush()
        wkt = ", ".join(f"{x} {y}" for x, y in ring)
        flaeche = Plot(
            survey_id=erhebung.id,
            code="P1",
            geom=f"SRID=4326;POLYGON(({wkt}))",
            area_m2=400.0,
            origin=PlotOrigin.MANUAL,
        )
        db.add(flaeche)
        await db.flush()
        foto = await db.get(Photo, uuid.UUID(foto_id))
        assert foto is not None
        foto.plot_id = flaeche.id
        foto.survey_id = erhebung.id
        flaeche_id = flaeche.id
    await _app_aufgaben(anlage)
    foto_kontext = (await _get(anlage, f"/api/v1/photos/{foto_id}/context"))["context"]
    assert foto_kontext["comparison"]["status"] == "uebereinstimmung"
    assert foto_kontext["conflict"] is None

    leer = await _get(anlage, f"/api/v1/plots/{flaeche_id}/context")
    assert leer["context"] is None
    await _post(anlage, f"/api/v1/plots/{flaeche_id}/context")
    assert await _app_aufgaben(anlage) == 1
    kontext = (await _get(anlage, f"/api/v1/plots/{flaeche_id}/context"))["context"]
    assert kontext["landcover"]["umkreis_m"] == 250.0
    assert [g["kategorie"] for g in kontext["protected_areas"]] == ["FFH"]
    assert kontext["habitat_suggestion"]["herkunft"] == "mittel_der_fotos"
    assert kontext["habitat_suggestion"]["fotos"] == 1
    assert kontext["habitat_suggestion"]["vorschlag"] == "gruenland"

    karte = await _get(
        anlage, f"/api/v1/protected-areas?bbox={lon - 0.05},{lat - 0.05},{lon + 0.1},{lat + 0.1}"
    )
    assert karte["type"] == "FeatureCollection"
    assert sorted(f["properties"]["kategorie"] for f in karte["features"]) == ["FFH", "NSG"]
    assert "BfN" in karte["attribution"]
    nur_nsg = await _get(
        anlage,
        f"/api/v1/protected-areas?bbox={lon - 0.05},{lat - 0.05},{lon + 0.1},{lat + 0.1}"
        "&category=NSG",
    )
    assert [f["properties"]["name"] for f in nur_nsg["features"]] == ["Hangwiese"]
    await _get(anlage, "/api/v1/protected-areas?bbox=5,47,15,55", status=422)
    await _get(anlage, "/api/v1/protected-areas?bbox=12,51,11,52", status=422)
    await _get(anlage, "/api/v1/protected-areas?bbox=12,51,12.1,51.1&category=XYZ", status=422)


@pytest.mark.db
async def test_ohne_ort_kein_kontext(anlage: Anlage, tmp_path: Path) -> None:
    foto_id = await hochladen(anlage, jpeg_mit_exif(ort=None), "ohne-ort.jpg")
    daten = await _get(anlage, f"/api/v1/photos/{foto_id}/context")
    assert (daten["has_location"], daten["context"]) == (False, None)
    fehler = await _post(anlage, f"/api/v1/photos/{foto_id}/context", status=409)
    assert fehler["error"]["code"] == "ohne_ort"
    await simulator_zuordnen(anlage, foto_id, "CLOSEUP", tmp_path)
    assert "habitat_context" in {j.params["pathway"] for j in await kette(foto_id)}
    assert await _app_aufgaben(anlage) == 1
    assert (await _get(anlage, f"/api/v1/photos/{foto_id}/context"))["context"] is None
