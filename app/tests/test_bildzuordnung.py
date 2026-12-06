"""Bildprüfung, Bildzuordnung und Analysekette mit dem Simulator."""

from __future__ import annotations

import io
import uuid
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from PIL import Image, ImageFilter
from sqlalchemy import select, text

from analyse_simulator.worker import Simulator
from feldblick.analysis import pathways
from feldblick.analysis.capture import decide, facts
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import Job, JobStatus, Photo, Queue, Role
from feldblick.photos.quality import assess
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

from .bilder import _bild, jpeg_mit_exif
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage, ergebnis

KONTEXT = ("habitat_context", "habitat_context", "APP")
LEBENSRAUM = ("habitat", "habitat", "CPU")
KETTEN = {
    "CLOSEUP": [("species", "species", "GPU"), KONTEXT],
    "TOPDOWN": [
        ("structure_plot", "structure", "GPU"),
        ("flower_count", "detection", "GPU"),
        KONTEXT,
    ],
    "OBLIQUE": [
        ("flower_count", "detection", "GPU"),
        ("species", "species", "GPU"),
        LEBENSRAUM,
        KONTEXT,
    ],
    "LANDSCAPE": [LEBENSRAUM, KONTEXT],
    "AERIAL": [("crowns", "crowns", "GPU"), ("structure_aerial", "structure", "GPU"), KONTEXT],
}


@pytest.fixture
async def fach(db: None, tmp_path: Path) -> Anlage:
    """Anlage mit einer Person, die erfassen und begutachten darf."""
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings)
    person = await konto("fach@example.org", [Role.CONTRIBUTOR, Role.REVIEWER])
    eigenes = await projekt("Bildzuordnung", [person])
    kopf = await sitzung(app, person)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings, kopf, eigenes.id, transport)


def png(bild: Image.Image) -> bytes:
    puffer = io.BytesIO()
    bild.save(puffer, "PNG")
    return puffer.getvalue()


async def hochladen(anlage: Anlage, inhalt: bytes, name: str = "bild.png") -> str:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", (name, inhalt))],
            headers=anlage.kopf,
        )
    assert antwort.status_code == 201, antwort.text
    ergebnis_ = antwort.json()["results"][0]
    assert ergebnis_["status"] == "angenommen", ergebnis_
    return str(ergebnis_["photo_id"])


async def foto(anlage: Anlage, foto_id: str) -> dict[str, Any]:
    async with client_fuer(anlage.app) as client:
        antwort = await client.get(f"/api/v1/photos/{foto_id}", headers=anlage.kopf)
    return dict(antwort.json())


async def kette(foto_id: str) -> list[Job]:
    async with db_session.session_scope() as db:
        jobs = await db.scalars(
            select(Job)
            .where(Job.photo_id == uuid.UUID(foto_id), Job.params.has_key("pathway"))
            .order_by(Job.created_at, Job.id)
        )
        return list(jobs)


def offen(jobs: list[Job]) -> list[tuple[str, str, str]]:
    """Offene Aufträge der Kette, sortiert, weil gleichzeitig angelegte keine Reihenfolge haben."""
    return sorted(
        (str(j.params["pathway"]), j.kind, j.queue.value)
        for j in jobs
        if j.status in (JobStatus.QUEUED, JobStatus.RUNNING)
    )


async def simulator_zuordnen(anlage: Anlage, foto_id: str, klasse: str, tmp_path: Path) -> None:
    async with db_session.session_scope() as db:
        await db.execute(
            text(
                "UPDATE job SET params = params || jsonb_build_object('sim_capture_kind', "
                "CAST(:k AS text)) WHERE photo_id = :p AND kind = 'capture_kind'"
            ),
            {"k": klasse, "p": uuid.UUID(foto_id)},
        )
    simulator = Simulator("sim-cpu", tmp_path)
    worker = anlage.worker("sim-cpu")
    assert await run(worker, simulator.analyse, tmp_path, wait_seconds=0, max_jobs=1) == 1


def test_qualitaetsbefunde_einzeln() -> None:
    regeln = pathways.active().quality
    scharf = _bild(1200, 900, saat=3)
    assert assess(scharf, regeln) == []
    unscharf = [b["code"] for b in assess(scharf.filter(ImageFilter.GaussianBlur(8)), regeln)]
    assert unscharf == ["unscharf"]
    hell = np.asarray(scharf, dtype=np.int16) + 200
    ueber = Image.fromarray(np.clip(hell, 0, 255).astype(np.uint8), "RGB")
    assert "ueberbelichtet" in [b["code"] for b in assess(ueber, regeln)]
    dunkel = Image.fromarray((np.asarray(scharf) // 40).astype(np.uint8), "RGB")
    assert "unterbelichtet" in [b["code"] for b in assess(dunkel, regeln)]
    klein = assess(_bild(320, 240, saat=3), regeln)
    assert [b["code"] for b in klein] == ["aufloesung_gering"]
    assert klein[0]["kurze_seite_px"] == 240


@pytest.mark.db
async def test_befunde_sind_hinweise_ohne_folgen_fuer_die_prioritaet(fach: Anlage) -> None:
    scharf = await hochladen(fach, png(_bild(1200, 900, saat=4)), "scharf.png")
    weich = await hochladen(
        fach, png(_bild(1200, 900, saat=5).filter(ImageFilter.GaussianBlur(8))), "weich.png"
    )
    assert [b["code"] for b in (await foto(fach, scharf))["quality_findings"]] == ["ort_fehlt"]
    befunde = (await foto(fach, weich))["quality_findings"]
    assert [b["code"] for b in befunde] == ["unscharf", "ort_fehlt"]
    assert befunde[0]["wert"] < befunde[0]["schwelle"]
    async with db_session.session_scope() as db:
        prioritaeten = (
            await db.scalars(select(Job.priority).where(Job.kind == "capture_kind"))
        ).all()
    assert list(prioritaeten) == [50, 50]


@pytest.mark.db
@pytest.mark.parametrize("klasse", list(KETTEN))
async def test_jede_klasse_legt_ihren_analyseweg_an(
    fach: Anlage, tmp_path: Path, klasse: str
) -> None:
    foto_id = await hochladen(fach, png(_bild(1000, 800, saat=7)))
    await simulator_zuordnen(fach, foto_id, klasse, tmp_path)
    daten = await foto(fach, foto_id)
    assert daten["capture_kind"] == klasse
    assert daten["capture_kind_source"] == "MODEL"
    assert daten["capture_kind_confidence"] >= 0.5
    assert daten["capture_kind_scores"]["hinweise"] == []
    assert daten["status"] == "PROCESSING"
    jobs = await kette(foto_id)
    assert offen(jobs) == sorted(KETTEN[klasse])
    assert {j.params["generation"] for j in jobs} == {1}
    async with db_session.session_scope() as db:
        zuordnung = await db.scalar(
            select(Job).where(Job.photo_id == uuid.UUID(foto_id), Job.kind == "capture_kind")
        )
    assert zuordnung is not None
    assert zuordnung.queue is Queue.CPU
    assert zuordnung.params["prompt_set"] == "v1"
    assert all(j.parent_id == zuordnung.id for j in jobs)
    regeln = pathways.active().analyses
    for job in jobs:
        assert job.priority == regeln[str(job.params["pathway"])].priority


def test_hinweise_aus_den_metadaten() -> None:
    regeln = pathways.active().capture_kind
    modell = {"LANDSCAPE": 0.4, "AERIAL": 0.3, "CLOSEUP": 0.1, "TOPDOWN": 0.1, "OBLIQUE": 0.1}
    ohne = decide(modell, facts({}, {}), regeln)
    assert (ohne.kind, ohne.hints, ohne.decided_by_hints) == ("LANDSCAPE", [], False)
    geotiff = decide(modell, facts({}, {"epsg": 25832}), regeln)
    assert (geotiff.kind, geotiff.hints, geotiff.decided_by_hints) == ("AERIAL", ["geotiff"], True)
    hoch = decide(modell, facts({"kameraneigung_grad": -90, "flughoehe_m": 40}, {}), regeln)
    assert (hoch.kind, hoch.hints) == ("AERIAL", ["drohne_senkrecht_hoch"])
    tief = decide(modell, facts({"kameraneigung_grad": -88, "flughoehe_m": 3}, {}), regeln)
    assert (tief.kind, tief.hints) == ("TOPDOWN", ["drohne_senkrecht_tief"])
    ohne_hoehe = decide(modell, facts({"kameraneigung_grad": -88}, {}), regeln)
    assert ohne_hoehe.hints == []
    nah = decide(
        {"CLOSEUP": 0.3, "OBLIQUE": 0.35, "LANDSCAPE": 0.15, "AERIAL": 0.1, "TOPDOWN": 0.1},
        facts({"brennweite_35mm": 105}, {}),
        regeln,
    )
    assert (nah.kind, nah.hints) == ("CLOSEUP", ["lange_brennweite"])
    assert sum(nah.scores.values()) == pytest.approx(1.0, abs=1e-3)


@pytest.mark.db
async def test_drohnenfoto_und_unsichere_zuordnung(fach: Anlage) -> None:
    drohne = await hochladen(fach, jpeg_mit_exif(saat=11), "drohne.jpg")
    worker = fach.worker("w-zuordnung")
    job = await worker.claim()
    assert job is not None
    assert job.context["metadata"]["kameraneigung_grad"] == -90
    modell = {"LANDSCAPE": 0.4, "AERIAL": 0.3, "CLOSEUP": 0.1, "TOPDOWN": 0.1, "OBLIQUE": 0.1}
    await worker.submit(job.job_id, ergebnis("w-zuordnung", modell), {})
    daten = await foto(fach, drohne)
    assert daten["capture_kind"] == "AERIAL"
    assert daten["capture_kind_source"] == "METADATA"
    assert daten["capture_kind_scores"]["modell"]["LANDSCAPE"] == pytest.approx(0.4)
    assert daten["capture_kind_scores"]["hinweise"] == ["drohne_senkrecht_hoch"]
    assert offen(await kette(drohne)) == sorted(KETTEN["AERIAL"])

    flach = await hochladen(fach, png(_bild(1000, 800, saat=12)), "flach.png")
    job = await worker.claim()
    assert job is not None
    await worker.submit(job.job_id, ergebnis("w-zuordnung"), {})
    daten = await foto(fach, flach)
    unsicher = [b for b in daten["quality_findings"] if b["code"] == "zuordnung_unsicher"]
    assert unsicher == [{"code": "zuordnung_unsicher", "wahrscheinlichkeit": 0.2, "schwelle": 0.5}]
    assert offen(await kette(flach)), "Auch eine unsichere Zuordnung legt die Analysen an"


@pytest.mark.db
async def test_korrektur_bricht_alte_kette_ab_und_legt_neue_an(
    fach: Anlage, tmp_path: Path
) -> None:
    foto_id = await hochladen(fach, png(_bild(1000, 800, saat=21)))
    await simulator_zuordnen(fach, foto_id, "CLOSEUP", tmp_path)
    erste = sorted(str(j.id) for j in await kette(foto_id))
    assert len(erste) == 2
    async with client_fuer(fach.app) as client:
        adresse = f"/api/v1/photos/{foto_id}/capture-kind"
        antwort = await client.put(adresse, json={"capture_kind": "TOPDOWN"}, headers=fach.kopf)
        assert antwort.status_code == 200, antwort.text
        korrektur = antwort.json()
        assert korrektur["changed"] is True
        assert korrektur["generation"] == 2
        assert sorted(korrektur["cancelled_jobs"]) == erste
        assert korrektur["photo"]["capture_kind"] == "TOPDOWN"
        assert korrektur["photo"]["capture_kind_source"] == "REVIEW"
        assert korrektur["photo"]["capture_kind_confidence"] is None

        gleich = await client.put(adresse, json={"capture_kind": "TOPDOWN"}, headers=fach.kopf)
        assert gleich.json()["changed"] is False

        leer = await client.put(adresse, json={}, headers=fach.kopf)
        assert leer.status_code == 422

        dritte = await client.put(adresse, json={"capture_kind": "LANDSCAPE"}, headers=fach.kopf)
        assert dritte.json()["generation"] == 3
        assert len(dritte.json()["cancelled_jobs"]) == 3
    jobs = await kette(foto_id)
    status = sorted((j.params["generation"], j.params["pathway"], j.status.value) for j in jobs)
    assert status == [
        (1, "habitat_context", "CANCELLED"),
        (1, "species", "CANCELLED"),
        (2, "flower_count", "CANCELLED"),
        (2, "habitat_context", "CANCELLED"),
        (2, "structure_plot", "CANCELLED"),
        (3, "habitat", "QUEUED"),
        (3, "habitat_context", "QUEUED"),
    ]
    async with db_session.session_scope() as db:
        aktionen = (
            await db.execute(
                text(
                    "SELECT before, after FROM audit_event "
                    "WHERE action = 'foto.bildzuordnung_korrigieren' ORDER BY id"
                )
            )
        ).all()
    assert [a[1]["capture_kind"] for a in aktionen] == ["TOPDOWN", "LANDSCAPE"]
    assert aktionen[0][0] == {"capture_kind": "CLOSEUP", "source": "MODEL"}


@pytest.mark.db
async def test_spaetes_modellergebnis_ueberschreibt_die_korrektur_nicht(
    fach: Anlage, tmp_path: Path
) -> None:
    foto_id = await hochladen(fach, png(_bild(1000, 800, saat=31)))
    async with client_fuer(fach.app) as client:
        antwort = await client.put(
            f"/api/v1/photos/{foto_id}/capture-kind",
            json={"capture_kind": "AERIAL"},
            headers=fach.kopf,
        )
    assert antwort.json()["generation"] == 1
    await simulator_zuordnen(fach, foto_id, "CLOSEUP", tmp_path)
    daten = await foto(fach, foto_id)
    assert (daten["capture_kind"], daten["capture_kind_source"]) == ("AERIAL", "REVIEW")
    assert daten["capture_kind_scores"]["modell"]["CLOSEUP"] > 0.5
    assert offen(await kette(foto_id)) == sorted(KETTEN["AERIAL"])


@pytest.mark.db
async def test_folgeanalyse_nach_der_strukturanalyse(fach: Anlage, tmp_path: Path) -> None:
    foto_id = await hochladen(fach, png(_bild(1000, 800, saat=41)))
    await simulator_zuordnen(fach, foto_id, "TOPDOWN", tmp_path)
    faehigkeiten = Capabilities(
        worker_id="sim-gpu",
        queues=["GPU"],
        kinds=["structure"],
        device="cpu",
        code_version="test",
    )
    gpu = WorkerClient("https://test", TOKEN, faehigkeiten, transport=fach.transport)
    simulator = Simulator("sim-gpu", tmp_path)
    assert await run(gpu, simulator.analyse, tmp_path, wait_seconds=0, max_jobs=1) == 1
    jobs = {str(j.params["pathway"]): j for j in await kette(foto_id)}
    assert jobs["structure_plot"].status is JobStatus.SUCCEEDED
    folge = jobs["composition"]
    assert (folge.kind, folge.queue, folge.status) == ("composition", Queue.APP, JobStatus.QUEUED)
    assert folge.parent_id == jobs["structure_plot"].id
    assert folge.params["generation"] == 1
    async with db_session.session_scope() as db:
        eintrag = await db.get(Photo, uuid.UUID(foto_id))
        assert eintrag is not None
        assert eintrag.capture_kind is not None
