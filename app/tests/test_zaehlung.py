"""Zählung mit Unsicherheit, Korrektur durch Fachleute, Dichte und Objektsätze."""

from __future__ import annotations

import itertools
import math
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import select

from analyse_simulator import MODEL_NAME
from analyse_simulator.worker import Simulator
from feldblick.analysis import chain, counting, objects, pathways
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import (
    AuditEvent,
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

DATEI = Path(__file__).parents[2] / "config" / "objekte.yaml"


# --- Rechnung ohne Datenbank -------------------------------------------------------


def _brute(ps: list[float]) -> list[float]:
    pmf = [0.0] * (len(ps) + 1)
    for treffer in itertools.product([0, 1], repeat=len(ps)):
        w = 1.0
        for t, p in zip(treffer, ps, strict=True):
            w *= p if t else 1 - p
        pmf[sum(treffer)] += w
    return pmf


@settings(max_examples=40, deadline=None)
@given(st.lists(st.floats(0, 1), min_size=0, max_size=9))
def test_poisson_binomial_ist_exakt(ps: list[float]) -> None:
    assert list(counting.poisson_binomial(ps)) == pytest.approx(_brute(ps), abs=1e-9)


@settings(max_examples=40, deadline=None)
@given(st.lists(st.floats(0, 1), min_size=1, max_size=60), st.integers(0, 5))
def test_intervall_umschliesst_den_erwartungswert(ps: list[float], fest: int) -> None:
    """Das Intervall einer ganzzahligen Verteilung reicht bis an den Erwartungswert heran."""
    schaetzung = counting.estimate(ps, fixed=fest)
    assert schaetzung.lower <= math.ceil(schaetzung.expected - 1e-9)
    assert schaetzung.upper >= math.floor(schaetzung.expected + 1e-9)
    assert fest <= schaetzung.lower <= schaetzung.upper <= len(ps) + fest


def test_randfaelle_und_naeherung() -> None:
    sicher = counting.estimate([1.0] * 12)
    assert (sicher.lower, sicher.expected, sicher.upper) == (12, 12.0, 12)
    nichts = counting.estimate([0.0] * 7)
    assert (nichts.lower, nichts.upper) == (0, 0)
    assert counting.estimate([]).as_dict()["n"] == 0
    exakt = counting.estimate([0.3] * counting.EXACT_LIMIT)
    naeherung = counting.estimate([0.3] * (counting.EXACT_LIMIT + 1))
    assert exakt.method == "exakt"
    assert naeherung.method == "normal"
    assert abs(naeherung.lower - exakt.lower) <= 2
    assert abs(naeherung.upper - exakt.upper) <= 2
    breit = counting.estimate([0.5] * 40, level=0.95)
    schmal = counting.estimate([0.5] * 40, level=0.8)
    assert breit.upper - breit.lower > schmal.upper - schmal.lower


def test_platt_und_polygon() -> None:
    assert counting.platt(0.5, 1.0, 0.0) == pytest.approx(0.5)
    assert counting.platt(0.9, 2.0, 0.0) > 0.9
    quadrat = [[0, 0], [10, 0], [10, 10], [0, 10]]
    assert counting.inside((5, 5), quadrat)
    assert not counting.inside((11, 5), quadrat)
    schief = [[0, 0], [10, 2], [8, 12], [-2, 9]]
    assert counting.inside((4, 6), schief)


# --- Objektsätze -------------------------------------------------------------------


def test_objektsaetze_sind_gueltig_und_schema_aktuell() -> None:
    saetze = objects.load(DATEI)
    blueten = saetze.sets["blueten"]
    assert blueten.kind == "FLOWER"
    assert set(blueten.groups) == {"bluete", "insekt"}
    parameter = blueten.job_params("blueten")
    assert parameter["groups"]["dolde"] == "bluete"
    assert parameter["classes"]["insekt"]
    schema = DATEI.with_name("objekte.schema.json").read_text(encoding="utf-8")
    assert schema == objects.json_schema(), "make schemata ausführen"
    objects.check_references(DATEI, saetze, pathways.load(DATEI.with_name("analysewege.yaml")))


@pytest.mark.parametrize(
    ("aenderung", "fundstelle"),
    [
        ({"group": "unbekannt"}, "unbekannte Gruppe"),
        ({"prompts": ["a white flower"]}, "mehreren Klassen"),
    ],
)
def test_ungueltige_objektsaetze(
    tmp_path: Path, aenderung: dict[str, Any], fundstelle: str
) -> None:
    import yaml

    daten = yaml.safe_load(DATEI.read_text(encoding="utf-8"))
    daten["sets"]["blueten"]["classes"]["gelb"] |= aenderung
    ziel = tmp_path / "objekte.yaml"
    ziel.write_text(yaml.safe_dump(daten, allow_unicode=True), encoding="utf-8")
    with pytest.raises(pathways.PathwaysError) as fehler:
        objects.load(ziel)
    assert fundstelle in "; ".join(fehler.value.messages)


def test_analyseweg_mit_unbekanntem_objektsatz() -> None:
    saetze = objects.load(DATEI)
    regeln = pathways.load(DATEI.with_name("analysewege.yaml"))
    ohne = saetze.model_copy(update={"sets": {}})
    with pytest.raises(pathways.PathwaysError) as fehler:
        objects.check_references(DATEI, ohne, regeln)
    assert "flower_count" in fehler.value.messages[0]


# --- Durchlauf mit Simulator --------------------------------------------------------


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings_ = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings_)
    person = await konto("zaehlung@example.org", [Role.CONTRIBUTOR, Role.REVIEWER])
    eigenes = await projekt("Zählung", [person])
    kopf = await sitzung(app, person)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings_, kopf, eigenes.id, transport)


async def _abarbeiten(anlage: Anlage, tmp_path: Path) -> int:
    faehigkeiten = Capabilities(
        worker_id="sim-zaehlung",
        queues=["GPU"],
        kinds=["detection"],
        device="cpu",
        code_version="t",
    )
    client = WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)
    simulator = Simulator("sim-zaehlung", tmp_path, scenario="normal")
    return await run(client, simulator.analyse, tmp_path, wait_seconds=0, idle_exit_seconds=0)


async def _foto(anlage: Anlage, saat: int = 1) -> str:
    puffer = BytesIO()
    _bild(1200, 900, saat=saat).save(puffer, "PNG")
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", (f"bluehstreifen-{saat}.png", puffer.getvalue()))],
            headers=anlage.kopf,
        )
    return str(antwort.json()["results"][0]["photo_id"])


async def _zaehlen(anlage: Anlage, tmp_path: Path, foto_id: str, **werte: Any) -> dict[str, Any]:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/photos/{foto_id}/counts", json=werte, headers=anlage.kopf
        )
        assert antwort.status_code == 202, antwort.text
    assert await _abarbeiten(anlage, tmp_path) == 1
    return dict(antwort.json())


async def _gruppe(anlage: Anlage, foto_id: str, gruppe: str = "bluete") -> dict[str, Any]:
    (zaehlung,) = [
        z for z in await _get(anlage, f"/api/v1/photos/{foto_id}/counts") if z["group"] == gruppe
    ]
    return dict(zaehlung)


async def _markierungen(anlage: Anlage, foto_id: str) -> list[dict[str, Any]]:
    alle = await _get(anlage, f"/api/v1/photos/{foto_id}/detections")
    return [m for m in alle if m["group"] == "bluete"]


async def _get(anlage: Anlage, pfad: str) -> Any:
    async with client_fuer(anlage.app) as client:
        antwort = await client.get(pfad, headers=anlage.kopf)
        assert antwort.status_code == 200, antwort.text
        return antwort.json()


@pytest.mark.db
async def test_zaehlung_mit_intervall_und_anzeigeschwelle(anlage: Anlage, tmp_path: Path) -> None:
    foto_id = await _foto(anlage)
    await _zaehlen(anlage, tmp_path, foto_id)
    zaehlungen = await _get(anlage, f"/api/v1/photos/{foto_id}/counts")
    gruppen = {z["group"]: z for z in zaehlungen}
    assert set(gruppen) == {"bluete", "insekt"}
    bluete = gruppen["bluete"]
    assert bluete["label"]["de"] == "Blüten"
    markierungen = await _get(anlage, f"/api/v1/photos/{foto_id}/detections")
    eigene = [m for m in markierungen if m["group"] == "bluete"]
    automatisch = bluete["automatic"]
    assert automatisch["detections"] == len(eigene)
    assert automatisch["expected"] == pytest.approx(sum(m["probability"] for m in eigene), abs=1e-3)
    assert automatisch["lower"] <= automatisch["expected"] <= automatisch["upper"]
    assert automatisch["level"] == 0.9
    schwelle = automatisch["display_threshold"]
    assert schwelle == 0.3
    assert automatisch["above_threshold"] == sum(1 for m in eigene if m["probability"] >= schwelle)
    assert all(m["above_threshold"] == (m["probability"] >= schwelle) for m in eigene)
    assert bluete["calibrated"] is False
    assert "nicht kalibriert" in bluete["calibration_note"]["de"]
    assert bluete["corrected"] is None
    assert bluete["density"] is None
    assert bluete["params"]["kacheln"] >= 1
    assert "classes" not in bluete["params"]
    assert {m["label_text"]["de"] for m in eigene} <= {
        "Gelbe Blüte",
        "Weiße Blüte",
        "Violette oder blaue Blüte",
        "Rote oder rosa Blüte",
        "Blütenkopf",
        "Dolde",
    }


@pytest.mark.db
async def test_korrektur_durch_fachleute(anlage: Anlage, tmp_path: Path) -> None:
    foto_id = await _foto(anlage, 2)
    await _zaehlen(anlage, tmp_path, foto_id)
    markierungen = await _markierungen(anlage, foto_id)
    assert len(markierungen) >= 4
    verwerfen, bestaetigen, verschieben = markierungen[:3]
    offen = markierungen[3:]
    async with client_fuer(anlage.app) as client:
        for markierung, aenderung in (
            (verwerfen, {"status": "REJECTED"}),
            (bestaetigen, {"status": "CONFIRMED"}),
            (verschieben, {"bbox": [10, 10, 60, 70]}),
        ):
            antwort = await client.patch(
                f"/api/v1/detections/{markierung['id']}", json=aenderung, headers=anlage.kopf
            )
            assert antwort.status_code == 200, antwort.text
        assert antwort.json()["status"] == "CORRECTED"
        assert antwort.json()["bbox"] == [10, 10, 60, 70]
        neu = await client.post(
            f"/api/v1/photos/{foto_id}/detections",
            json={"label": "dolde", "bbox": [100, 100, 180, 160]},
            headers=anlage.kopf,
        )
        assert neu.status_code == 201, neu.text
        assert neu.json()["origin"] == "REVIEW"
        falsch = await client.post(
            f"/api/v1/photos/{foto_id}/detections",
            json={"label": "dolde", "bbox": [100, 100, 5000, 160]},
            headers=anlage.kopf,
        )
        assert falsch.status_code == 422
        unbekannt = await client.post(
            f"/api/v1/photos/{foto_id}/detections",
            json={"label": "pilz", "bbox": [1, 1, 5, 5]},
            headers=anlage.kopf,
        )
        assert unbekannt.status_code == 422
    bluete = await _gruppe(anlage, foto_id)
    korrigiert = bluete["corrected"]
    assert korrigiert["confirmed"] == 2
    assert korrigiert["rejected"] == 1
    assert korrigiert["added"] == 1
    assert korrigiert["open"] == len(offen)
    assert korrigiert["expected"] == pytest.approx(
        3 + sum(m["probability"] for m in offen), abs=1e-3
    )
    assert korrigiert["lower"] >= 3
    assert bluete["automatic"]["detections"] == len(markierungen)
    alle = await _get(anlage, f"/api/v1/photos/{foto_id}/detections")
    assert sum(1 for m in alle if m["origin"] == "REVIEW") == 1
    async with db_session.session_scope() as session:
        aktionen = list(
            await session.scalars(
                select(AuditEvent.action).where(AuditEvent.action.like("markierung.%"))
            )
        )
    assert sorted(aktionen) == ["markierung.aendern"] * 3 + ["markierung.ergaenzen"]


@pytest.mark.db
async def test_dichte_mit_massstab_und_probeflaeche(anlage: Anlage, tmp_path: Path) -> None:
    foto_id = await _foto(anlage, 3)
    await _zaehlen(anlage, tmp_path, foto_id)
    markierungen = await _markierungen(anlage, foto_id)
    rahmen = [[0, 0], [600, 0], [600, 900], [0, 900]]
    async with client_fuer(anlage.app) as client:
        ohne_kante = await client.put(
            f"/api/v1/photos/{foto_id}/scale", json={"frame": rahmen}, headers=anlage.kopf
        )
        assert ohne_kante.status_code == 422
        antwort = await client.put(
            f"/api/v1/photos/{foto_id}/scale",
            json={"frame": rahmen, "edge_m": 0.5},
            headers=anlage.kopf,
        )
        assert antwort.status_code == 200, antwort.text
        assert antwort.json()["area_m2"] == 0.25
    bluete = await _gruppe(anlage, foto_id)
    dichte = bluete["density"]
    innen = [m for m in markierungen if (m["bbox"][0] + m["bbox"][2]) / 2 < 600]
    assert dichte["source"] == "rahmen"
    assert dichte["area_m2"] == 0.25
    assert dichte["counted"] == len(innen)
    erwartet = sum(m["probability"] for m in innen) / 0.25
    assert dichte["automatic"]["expected"] == pytest.approx(erwartet, abs=1e-2)
    assert (
        dichte["automatic"]["lower"]
        <= dichte["automatic"]["expected"]
        <= dichte["automatic"]["upper"]
    )
    texte = " ".join(a["de"] for a in dichte["assumptions"])
    assert "Rahmen" in texte
    assert "Verdeckte" in texte

    async with client_fuer(anlage.app) as client:
        entfernt = await client.put(
            f"/api/v1/photos/{foto_id}/scale", json={"frame": None}, headers=anlage.kopf
        )
        assert entfernt.json()["frame"] is None
    async with db_session.session_scope() as session:
        erhebung = Survey(
            project_id=anlage.projekt_id,
            name="Blühstreifen",
            method=SurveyMethod.QUADRAT,
            sampling_design=SamplingDesign.SYSTEMATIC,
        )
        session.add(erhebung)
        await session.flush()
        flaeche = Plot(
            survey_id=erhebung.id,
            code="P1",
            geom="SRID=4326;POLYGON((13 52,13.0001 52,13.0001 52.0001,13 52.0001,13 52))",
            area_m2=4.0,
            origin=PlotOrigin.MANUAL,
        )
        session.add(flaeche)
        await session.flush()
        foto = await session.get(Photo, uuid.UUID(foto_id))
        assert foto is not None
        foto.plot_id = flaeche.id
        foto.capture_kind = CaptureKind.TOPDOWN
    bluete = await _gruppe(anlage, foto_id)
    assert bluete["density"]["source"] == "probeflaeche"
    assert bluete["density"]["area_m2"] == 4.0
    assert bluete["density"]["counted"] == len(markierungen)


@pytest.mark.db
async def test_kalibrierte_wahrscheinlichkeiten(anlage: Anlage, tmp_path: Path) -> None:
    async with db_session.session_scope() as session:
        session.add(
            ModelRegistry(
                task="detection",
                name=MODEL_NAME,
                source="test",
                revision="sim-1",
                license="Apache-2.0",
                config={"platt": {"a": 2.0, "b": -1.0}, "dataset": {"name": "test"}},
                config_version=1,
                reason="Test",
                active=True,
            )
        )
    foto_id = await _foto(anlage, 4)
    await _zaehlen(anlage, tmp_path, foto_id)
    bluete = await _gruppe(anlage, foto_id)
    markierungen = await _markierungen(anlage, foto_id)
    assert bluete["model"] == MODEL_NAME
    assert bluete["calibrated"] is True
    assert bluete["calibration_note"] is None
    for m in markierungen:
        assert m["probability"] == pytest.approx(counting.platt(m["score"], 2.0, -1.0), abs=1e-5)


@pytest.mark.db
async def test_anforderung_und_kette(anlage: Anlage) -> None:
    foto_id = await _foto(anlage, 5)
    async with client_fuer(anlage.app) as client:
        unbekannt = await client.post(
            f"/api/v1/photos/{foto_id}/counts", json={"object_set": "pilze"}, headers=anlage.kopf
        )
        assert unbekannt.status_code == 422
        vergleich = await client.post(
            f"/api/v1/photos/{foto_id}/counts",
            json={"model": "grounding-dino-tiny"},
            headers=anlage.kopf,
        )
        assert vergleich.status_code == 202
    async with db_session.session_scope() as session:
        from feldblick.db.models import Job

        auftrag = await session.get(Job, uuid.UUID(vergleich.json()["job_id"]))
        assert auftrag is not None
        assert auftrag.params["model"] == "grounding-dino-tiny"
        assert auftrag.params["classes"]["gelb"] == ["a yellow flower", "a yellow blossom"]
        foto = await session.get(Photo, uuid.UUID(foto_id))
        assert foto is not None
        neue = await chain.start(session, foto, "TOPDOWN", generation=3)
    erkennung = [j for j in neue if j.kind == "detection"]
    assert len(erkennung) == 1
    assert erkennung[0].params["object_set"] == "blueten"
    assert erkennung[0].params["groups"]["insekt"] == "insekt"
    assert erkennung[0].params["tile_size"] == 1024
