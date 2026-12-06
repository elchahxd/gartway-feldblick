"""Dichte und Hochrechnung: feste Zählungen gegen bekannte Intervalle, Annahmen, Durchlauf."""

from __future__ import annotations

import math
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from analyse_simulator import MODEL_NAME
from analyse_simulator.worker import Simulator
from feldblick.analysis import density
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import (
    CaptureKind,
    ModelRegistry,
    Photo,
    Plot,
    PlotOrigin,
    Role,
    SamplingDesign,
    Survey,
    SurveyMethod,
)
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

from .bilder import _bild
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage

# --- Intervalle ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("k", "unten", "oben"),
    [
        # Garwood (1936), exakte 95-Prozent-Grenzen aus Quantilen der Chi-Quadrat-Verteilung
        (0, 0.0, 3.6889),
        (1, 0.0253, 5.5716),
        (5, 1.6235, 11.6683),
        (10, 4.7954, 18.3904),
        (100, 81.3640, 121.6268),
    ],
)
def test_poisson_intervall_nach_garwood(k: int, unten: float, oben: float) -> None:
    low, high = density.poisson_interval(k)
    assert low == pytest.approx(unten, abs=5e-4)
    assert high == pytest.approx(oben, abs=5e-4)


def test_bootstrap_ist_reproduzierbar_und_passt_zur_normalnaeherung() -> None:
    werte = list(np.random.default_rng(1).normal(10, 2, 60))
    eins = density.bootstrap_mean(werte, replicates=4000, seed=7)
    zwei = density.bootstrap_mean(werte, replicates=4000, seed=7)
    anders = density.bootstrap_mean(werte, replicates=4000, seed=8)
    assert eins == zwei
    assert (eins.lower, eins.upper) != (anders.lower, anders.upper)
    mittel = float(np.mean(werte))
    se = float(np.std(werte, ddof=1) / math.sqrt(len(werte)))
    assert eins.mean == pytest.approx(mittel)
    assert eins.se == pytest.approx(se)
    assert eins.lower == pytest.approx(mittel - 1.96 * se, abs=0.15 * se + 0.05)
    assert eins.upper == pytest.approx(mittel + 1.96 * se, abs=0.15 * se + 0.05)
    gleich = density.bootstrap_mean([3.0, 3.0, 3.0], replicates=500, seed=1)
    assert (gleich.lower, gleich.mean, gleich.upper, gleich.se) == (3.0, 3.0, 3.0, 0.0)


def _flaeche(code: str, anzahl: float, flaeche: float = 2.0, quelle: str = "probeflaeche") -> Any:
    return density.PlotDensity(
        plot_id=code,
        code=code,
        area_m2=flaeche,
        count=anzahl,
        density=anzahl / flaeche,
        photos=1,
        source=quelle,  # type: ignore[arg-type]
        corrected=False,
    )


def test_eine_probeflaeche_mit_poisson_intervall() -> None:
    ergebnis = density.estimate([_flaeche("A", 10, 2.0)], "RANDOM", 10_000.0)
    dichte = ergebnis["density"]
    assert dichte["method"] == "poisson"
    assert dichte["mean"] == 5.0
    assert dichte["lower"] == pytest.approx(4.7954 / 2, abs=1e-3)
    assert dichte["upper"] == pytest.approx(18.3904 / 2, abs=1e-3)
    hoch = ergebnis["extrapolation"]
    assert hoch["total"] == 50_000.0
    assert hoch["lower"] == pytest.approx(4.7954 / 2 * 10_000, rel=1e-3)


def test_hochrechnung_nur_mit_plan_und_gesamtflaeche() -> None:
    flaechen = [_flaeche(c, n) for c, n in (("A", 8), ("B", 12), ("C", 10), ("D", 6))]
    ohne_plan = density.estimate(flaechen, "OPPORTUNISTIC", 10_000.0)
    assert ohne_plan["extrapolation"] is None
    assert {"code": "keine_hochrechnung_ohne_plan"} in ohne_plan["hints"]
    assert ohne_plan["density"]["method"] == "bootstrap"
    ohne_flaeche = density.estimate(flaechen, "RANDOM", None)
    assert ohne_flaeche["extrapolation"] is None
    assert {"code": "gesamtflaeche_fehlt"} in ohne_flaeche["hints"]
    mit = density.estimate(flaechen, "SYSTEMATIC", 10_000.0, replicates=2000, seed=3)
    dichte = mit["density"]
    assert dichte["mean"] == pytest.approx(4.5)
    assert dichte["se"] == pytest.approx(np.std([4, 6, 5, 3], ddof=1) / 2, abs=1e-6)
    assert 3.0 <= dichte["lower"] < 4.5 < dichte["upper"] <= 6.0
    assert mit["extrapolation"]["total"] == pytest.approx(45_000.0)
    assert mit["extrapolation"]["lower"] == pytest.approx(dichte["lower"] * 10_000, rel=1e-6)
    assert {"code": "wenige_probeflaechen", "anzahl": 4} in mit["hints"]
    leer = density.estimate([], "RANDOM", 10_000.0)
    assert leer["density"] is None
    assert {"code": "keine_probeflaechen_mit_zaehlung"} in leer["hints"]


def test_korrektur_um_die_erkennungsleistung() -> None:
    leistung = density.Detection(80, 20, 80, {"datensatz": "pruefsatz-blueten"})
    assert leistung.precision == pytest.approx(0.8)
    assert leistung.recall == pytest.approx(0.5)
    flaechen = [_flaeche(c, n) for c, n in (("A", 8), ("B", 12), ("C", 10), ("D", 6))]
    mit = density.estimate(flaechen, "RANDOM", 100.0, detection=leistung, seed=5)
    korrektur = mit["detection_correction"]
    assert korrektur["mean"] == pytest.approx(4.5 * 1.6)
    assert korrektur["note"] == "modellannahme"
    assert korrektur["lower"] < korrektur["mean"] < korrektur["upper"]
    ohne = mit["density"]
    assert korrektur["upper"] - korrektur["lower"] > 1.6 * (ohne["upper"] - ohne["lower"])
    assert mit["extrapolation"]["corrected"] is True
    assert mit["extrapolation"]["total"] == pytest.approx(720.0)


def _themen(annahmen: list[dict[str, str]]) -> list[str]:
    return [a["topic"] for a in annahmen]


def test_annahmen_fuer_drei_faelle() -> None:
    # Zufällige Probeflächen mit Rahmen, vier Flächen, Hochrechnung
    zufall = density.assumptions("RANDOM", {"rahmen", "probeflaeche"}, 4, 10_000.0, None, False)
    assert _themen(zufall) == [
        "stichprobenplan",
        "erfassungsbereich",
        "raender",
        "erkennung",
        "unsicherheit",
        "hochrechnung",
    ]
    text = " ".join(a["de"] for a in zufall)
    assert "zufällig im Gebiet verteilt" in text
    assert "Kantenlänge" in text
    assert "deren Mitte im Rahmen liegt" in text
    assert "noch nicht kalibriert" in text
    assert "Bootstrap über 4 Probeflächen" in text
    assert "Gesamtfläche von 10.000 m²" in text

    # Gelegentliche Fotos ohne Plan, eine Probefläche
    gelegentlich = density.assumptions("OPPORTUNISTIC", {"probeflaeche"}, 1, None, None, True)
    assert _themen(gelegentlich) == [
        "stichprobenplan",
        "erfassungsbereich",
        "raender",
        "erkennung",
        "unsicherheit",
    ]
    text = " ".join(a["de"] for a in gelegentlich)
    assert "ohne Stichprobenplan" in text
    assert "nicht auf das Gebiet übertragen" in text
    assert "exakte Poisson-Intervall" in text
    assert "kalibriert" not in text
    assert "Rahmen" not in text

    # Systematisches Raster mit Korrektur um die Erkennungsleistung
    leistung = density.Detection(80, 20, 20)
    raster = density.assumptions("SYSTEMATIC", {"probeflaeche"}, 6, None, leistung, False)
    text = " ".join(a["de"] for a in raster)
    assert "regelmäßigen Raster" in text
    assert "Als Modellannahme" in text
    assert "Präzision 0,80" in text
    assert "Hochgerechnet" not in text
    englisch = " ".join(a["en"] for a in raster)
    assert "model assumption" in englisch
    for eintrag in zufall + gelegentlich + raster:
        assert ": " not in eintrag["de"]


# --- Durchlauf mit Simulator --------------------------------------------------------


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings_ = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings_)
    person = await konto("dichte@example.org", [Role.CONTRIBUTOR, Role.REVIEWER])
    eigenes = await projekt("Dichte", [person])
    kopf = await sitzung(app, person)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings_, kopf, eigenes.id, transport)


async def _zaehlen(anlage: Anlage, tmp_path: Path, saat: int) -> str:
    puffer = BytesIO()
    _bild(900, 700, saat=saat).save(puffer, "PNG")
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", (f"flaeche-{saat}.png", puffer.getvalue()))],
            headers=anlage.kopf,
        )
        foto_id = str(antwort.json()["results"][0]["photo_id"])
        auftrag = await client.post(
            f"/api/v1/photos/{foto_id}/counts", json={}, headers=anlage.kopf
        )
        assert auftrag.status_code == 202
    faehigkeiten = Capabilities(
        worker_id="sim-dichte", queues=["GPU"], kinds=["detection"], device="cpu", code_version="t"
    )
    client_ = WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)
    simulator = Simulator("sim-dichte", tmp_path, scenario="normal")
    assert await run(client_, simulator.analyse, tmp_path, wait_seconds=0, idle_exit_seconds=0) == 1
    return foto_id


async def _erhebung(
    anlage: Anlage, fotos: list[str], plan: SamplingDesign, gesamt: float | None
) -> uuid.UUID:
    async with db_session.session_scope() as session:
        erhebung = Survey(
            project_id=anlage.projekt_id,
            name="Blühfläche",
            method=SurveyMethod.QUADRAT,
            sampling_design=plan,
            total_area_m2=gesamt,
        )
        session.add(erhebung)
        await session.flush()
        for nummer, foto_id in enumerate(fotos):
            x = 13 + nummer * 0.001
            flaeche = Plot(
                survey_id=erhebung.id,
                code=f"Q{nummer + 1}",
                geom=f"SRID=4326;POLYGON(({x} 52,{x + 0.0001} 52,{x + 0.0001} 52.0001,"
                f"{x} 52.0001,{x} 52))",
                area_m2=0.25 * (nummer + 1),
                origin=PlotOrigin.MANUAL,
            )
            session.add(flaeche)
            await session.flush()
            foto = await session.get(Photo, uuid.UUID(foto_id))
            assert foto is not None
            foto.plot_id = flaeche.id
            foto.survey_id = erhebung.id
            foto.capture_kind = CaptureKind.TOPDOWN
        return erhebung.id


async def _get(anlage: Anlage, pfad: str) -> Any:
    async with client_fuer(anlage.app) as client:
        antwort = await client.get(pfad, headers=anlage.kopf)
        assert antwort.status_code == 200, antwort.text
        return antwort.json()


@pytest.mark.db
async def test_dichte_der_erhebung_mit_hochrechnung(anlage: Anlage, tmp_path: Path) -> None:
    fotos = [await _zaehlen(anlage, tmp_path, saat) for saat in (31, 32, 33)]
    erhebung_id = await _erhebung(anlage, fotos, SamplingDesign.SYSTEMATIC, 5_000.0)
    schaetzung = await _get(anlage, f"/api/v1/surveys/{erhebung_id}/density?replicates=500")
    assert schaetzung["label"]["de"] == "Blüten"
    assert schaetzung["unit"] == "1/m²"
    assert schaetzung["n_plots"] == 3
    for nummer, (flaeche, foto_id) in enumerate(zip(schaetzung["plots"], fotos, strict=True)):
        zaehlungen = await _get(anlage, f"/api/v1/photos/{foto_id}/counts")
        (bluete,) = [z for z in zaehlungen if z["group"] == "bluete"]
        assert flaeche["area_m2"] == 0.25 * (nummer + 1)
        assert flaeche["density"] == pytest.approx(
            bluete["density"]["automatic"]["expected"], abs=1e-3
        )
        assert flaeche["source"] == "probeflaeche"
    dichten = [f["density"] for f in schaetzung["plots"]]
    dichte = schaetzung["density"]
    assert dichte["method"] == "bootstrap"
    assert dichte["replicates"] == 500
    assert dichte["mean"] == pytest.approx(np.mean(dichten), abs=1e-5)
    assert min(dichten) <= dichte["lower"] <= dichte["mean"] <= dichte["upper"] <= max(dichten)
    assert schaetzung["extrapolation"]["total"] == pytest.approx(dichte["mean"] * 5_000, abs=0.1)
    assert [a["topic"] for a in schaetzung["assumptions"]][-1] == "hochrechnung"
    zweites = await _get(anlage, f"/api/v1/surveys/{erhebung_id}/density?replicates=500")
    assert zweites["density"] == dichte

    ohne = await _get(anlage, f"/api/v1/surveys/{erhebung_id}/density?correct_detection=true")
    assert {"code": "keine_erkennungsleistung"} in ohne["hints"]
    assert ohne["detection_correction"] is None
    async with db_session.session_scope() as session:
        session.add(
            ModelRegistry(
                task="detection",
                name=MODEL_NAME,
                source="simulator",
                revision="test",
                license="Apache-2.0",
                config={
                    "leistung": {
                        "blueten/bluete": {"tp": 90, "fp": 10, "fn": 30, "datensatz": "pruefsatz"}
                    }
                },
                active=True,
            )
        )
    mit = await _get(anlage, f"/api/v1/surveys/{erhebung_id}/density?correct_detection=true")
    korrektur = mit["detection_correction"]
    assert korrektur["precision"] == pytest.approx(0.9)
    assert korrektur["recall"] == pytest.approx(0.75)
    assert korrektur["mean"] == pytest.approx(mit["density"]["mean"] * 1.2, rel=1e-4)
    assert korrektur["source"]["datensatz"] == "pruefsatz"
    assert "Als Modellannahme" in " ".join(a["de"] for a in mit["assumptions"])


@pytest.mark.db
async def test_gelegentliche_fotos_ohne_hochrechnung(anlage: Anlage, tmp_path: Path) -> None:
    foto = await _zaehlen(anlage, tmp_path, 34)
    erhebung_id = await _erhebung(anlage, [foto], SamplingDesign.OPPORTUNISTIC, 5_000.0)
    schaetzung = await _get(anlage, f"/api/v1/surveys/{erhebung_id}/density")
    assert schaetzung["extrapolation"] is None
    assert {"code": "keine_hochrechnung_ohne_plan"} in schaetzung["hints"]
    assert schaetzung["density"]["method"] == "poisson"
    async with client_fuer(anlage.app) as client:
        falsch = await client.get(
            f"/api/v1/surveys/{erhebung_id}/density?replicates=10", headers=anlage.kopf
        )
    assert falsch.status_code == 422
