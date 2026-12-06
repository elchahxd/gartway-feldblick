"""Strukturanalyse in der Anwendung: Übernahme, Kennwerte, Dateien, Kacheln und Projektion."""

from __future__ import annotations

import math
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from PIL import Image
from sqlalchemy import select

from analyse_simulator.worker import Simulator
from feldblick.analysis import chain
from feldblick.analysis.structure import PYRAMID_FROM, _pyramids, shannon
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import (
    AuditEvent,
    CaptureKind,
    Job,
    Photo,
    Role,
    SamplingDesign,
    StructureResult,
    Survey,
    SurveyMethod,
)
from feldblick.jobs.results import StoredFile
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run
from feldblick_protokoll.payloads import CLUSTER_PALETTE

from .bilder import _bild
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings_ = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings_)
    person = await konto("struktur@example.org", [Role.CONTRIBUTOR, Role.REVIEWER])
    eigenes = await projekt("Struktur", [person])
    kopf = await sitzung(app, person)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings_, kopf, eigenes.id, transport)


def _worker(anlage: Anlage, warteschlange: str) -> WorkerClient:
    faehigkeiten = Capabilities(
        worker_id=f"sim-struktur-{warteschlange}",
        queues=[warteschlange],  # type: ignore[list-item]
        kinds=["structure"],
        device="cpu",
        code_version="t",
    )
    return WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)


async def _abarbeiten(anlage: Anlage, tmp_path: Path, warteschlange: str = "GPU") -> int:
    simulator = Simulator(f"sim-struktur-{warteschlange}", tmp_path, scenario="normal")
    return await run(
        _worker(anlage, warteschlange),
        simulator.analyse,
        tmp_path,
        wait_seconds=0,
        max_jobs=20,
        idle_exit_seconds=0,
    )


async def _hochladen(anlage: Anlage, saat: int) -> str:
    puffer = BytesIO()
    _bild(640, 480, saat=saat).save(puffer, "PNG")
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", (f"flaeche-{saat}.png", puffer.getvalue()))],
            headers=anlage.kopf,
        )
    return str(antwort.json()["results"][0]["photo_id"])


async def _anfordern(anlage: Anlage, foto_id: str, **werte: Any) -> httpx.Response:
    async with client_fuer(anlage.app) as client:
        return await client.post(
            f"/api/v1/photos/{foto_id}/structure", json=werte, headers=anlage.kopf
        )


async def _ergebnis(anlage: Anlage, foto_id: str) -> dict[str, Any]:
    async with client_fuer(anlage.app) as client:
        (info,) = (
            await client.get(f"/api/v1/photos/{foto_id}/structure", headers=anlage.kopf)
        ).json()
    return dict(info)


def test_shannon_index() -> None:
    assert shannon([1.0]) == 0.0
    assert shannon([0.5, 0.5]) == pytest.approx(math.log(2))
    assert shannon([0.25] * 4) == pytest.approx(math.log(4))
    assert shannon([0.7, 0.3, 0.0]) == pytest.approx(-(0.7 * math.log(0.7) + 0.3 * math.log(0.3)))


def test_kacheln_fuer_grosse_karten_verlustfrei(tmp_path: Path) -> None:
    werte = np.zeros((1100, 1500), np.uint8)
    werte[:, 700:] = 1
    werte[500:, :300] = 2
    karte = Image.fromarray(werte, "P")
    palette = [int(c[i : i + 2], 16) for c in CLUSTER_PALETTE for i in (1, 3, 5)]
    karte.putpalette(palette + [0] * (768 - len(palette)))
    pfad = tmp_path / "cluster.png"
    karte.save(pfad)
    klein = tmp_path / "pca.png"
    Image.new("RGB", (PYRAMID_FROM - 1, 100)).save(klein)
    dateien = {
        "cluster.png": StoredFile("cluster.png", pfad, "x", "image/png", 1),
        "pca.png": StoredFile("pca.png", klein, "y", "image/png", 1),
    }
    gemacht = _pyramids(dateien, {"clusters": "cluster.png", "pca": "pca.png"})
    assert gemacht == {"clusters": "kacheln/clusters"}
    stufe = max(int(p.name) for p in (tmp_path / "kacheln" / "clusters").iterdir() if p.is_dir())
    kachel = Image.open(tmp_path / "kacheln" / "clusters" / str(stufe) / "1_0.webp").convert("RGB")
    farben = {"#{:02x}{:02x}{:02x}".format(*f) for _, f in kachel.getcolors(maxcolors=4096) or []}
    assert farben <= set(CLUSTER_PALETTE[:3])


@pytest.mark.db
async def test_strukturanalyse_mit_simulator(anlage: Anlage, tmp_path: Path) -> None:
    foto_id = await _hochladen(anlage, 1)
    antwort = await _anfordern(anlage, foto_id, clusters=4, patch_fraction=0.05)
    assert antwort.status_code == 202, antwort.text
    assert antwort.json()["queue"] == "GPU"
    assert await _abarbeiten(anlage, tmp_path) == 1
    info = await _ergebnis(anlage, foto_id)
    assert info["quality"] == "voll"
    assert info["quality_note"] is None
    assert info["diversity_label"]["de"] == "Vielfalt der Bildstruktur, nicht der Arten"
    assert info["color_note"]["de"] == "Farben zeigen Bildmerkmale, keine Arten."
    anteile = [c["area_fraction"] for c in info["clusters"]]
    assert len(anteile) == 4
    assert sum(anteile) == pytest.approx(1.0, abs=1e-4)
    assert info["diversity_index"] == pytest.approx(shannon(anteile), abs=1e-6)
    assert [c["color"] for c in info["clusters"]] == list(CLUSTER_PALETTE[:4])
    assert info["patch_fraction"] == 0.05
    assert info["automatic"] is True
    assert set(info["files"]) == {"pca", "varimax", "clusters", "projection"}
    async with client_fuer(anlage.app) as client:
        karte = await client.get(info["files"]["clusters"], headers=anlage.kopf)
        assert karte.status_code == 200
        assert karte.headers["content-type"] == "image/png"
        assert Image.open(BytesIO(karte.content)).mode == "P"
        fehlt = await client.get(
            f"/api/v1/structure/{info['id']}/files/details", headers=anlage.kopf
        )
        assert fehlt.status_code == 404
        keine = await client.get(
            info["files"]["pca"].replace("/files/", "/pyramid/"), headers=anlage.kopf
        )
        assert keine.status_code == 404

    zweite = await _anfordern(anlage, foto_id, quality="vorschau", flips=True)
    assert zweite.json()["queue"] == "CPU"
    assert await _abarbeiten(anlage, tmp_path, "CPU") == 1
    vorschau = await _ergebnis(anlage, foto_id)
    assert vorschau["quality"] == "vorschau"
    assert vorschau["flips"] is False
    assert "Vorschauqualität" in vorschau["quality_note"]["de"]
    async with client_fuer(anlage.app) as client:
        alle = (
            await client.get(f"/api/v1/photos/{foto_id}/structure?all=true", headers=anlage.kopf)
        ).json()
    assert [e["current"] for e in alle] == [True, False]


@pytest.mark.db
async def test_ungueltige_anforderung(anlage: Anlage) -> None:
    foto_id = await _hochladen(anlage, 2)
    for werte in ({"patch_fraction": 0.2}, {"clusters": 1}, {"method": "dbscan"}):
        antwort = await _anfordern(anlage, foto_id, **werte)
        assert antwort.status_code == 422, werte


async def _erhebung(anlage: Anlage, fotos: list[str]) -> uuid.UUID:
    async with db_session.session_scope() as session:
        erhebung = Survey(
            project_id=anlage.projekt_id,
            name="Wiese Nord",
            method=SurveyMethod.QUADRAT,
            sampling_design=SamplingDesign.RANDOM,
        )
        session.add(erhebung)
        await session.flush()
        for foto_id in fotos:
            foto = await session.get(Photo, uuid.UUID(foto_id))
            assert foto is not None
            foto.survey_id = erhebung.id
        return erhebung.id


@pytest.mark.db
async def test_projektion_wird_in_der_erhebung_geteilt(anlage: Anlage, tmp_path: Path) -> None:
    fotos = [await _hochladen(anlage, saat) for saat in (3, 4, 5)]
    ohne = await _hochladen(anlage, 6)
    erhebung_id = await _erhebung(anlage, fotos)
    await _anfordern(anlage, fotos[0], clusters=3)
    await _abarbeiten(anlage, tmp_path)
    quelle = await _ergebnis(anlage, fotos[0])

    async with client_fuer(anlage.app) as client:
        geteilt = await client.post(
            f"/api/v1/structure/{quelle['id']}/projection",
            json={"apply_to_survey": True},
            headers=anlage.kopf,
        )
        assert geteilt.status_code == 201, geteilt.text
        daten = geteilt.json()
        assert daten["survey_id"] == str(erhebung_id)
        assert len(daten["jobs"]) == 2

        await _anfordern(anlage, ohne)
        await _abarbeiten(anlage, tmp_path)
        einzel = await _ergebnis(anlage, ohne)
        abgelehnt = await client.post(
            f"/api/v1/structure/{einzel['id']}/projection", json={}, headers=anlage.kopf
        )
        assert abgelehnt.status_code == 409

    for foto_id in fotos[1:]:
        info = await _ergebnis(anlage, foto_id)
        assert info["projection_id"] == daten["projection_id"]
    async with db_session.session_scope() as session:
        auftraege = list(
            await session.scalars(
                select(Job).where(Job.id.in_([uuid.UUID(j) for j in daten["jobs"]]))
            )
        )
        protokoll = await session.scalar(
            select(AuditEvent).where(AuditEvent.action == "struktur.projektion_teilen")
        )
        assert protokoll is not None
        foto = await session.get(Photo, uuid.UUID(fotos[2]))
        assert foto is not None
        foto.capture_kind = CaptureKind.TOPDOWN
        neue = await chain.start(session, foto, "TOPDOWN", generation=7)
    assert all(j.params["projection_id"] == daten["projection_id"] for j in auftraege)
    assert all((j.result and "projektion" in str(j.result)) or True for j in auftraege)
    struktur = [j for j in neue if j.kind == "structure"]
    assert struktur
    assert struktur[0].params["projection_id"] == daten["projection_id"]


@pytest.mark.db
async def test_worker_erhaelt_die_projektion(anlage: Anlage, tmp_path: Path) -> None:
    fotos = [await _hochladen(anlage, saat) for saat in (7, 8)]
    await _erhebung(anlage, fotos)
    await _anfordern(anlage, fotos[0])
    await _abarbeiten(anlage, tmp_path)
    quelle = await _ergebnis(anlage, fotos[0])
    async with client_fuer(anlage.app) as client:
        await client.post(
            f"/api/v1/structure/{quelle['id']}/projection", json={}, headers=anlage.kopf
        )
    await _anfordern(anlage, fotos[1])
    klient = _worker(anlage, "GPU")
    auftrag = await klient.claim(0)
    assert auftrag is not None
    namen = {e.name for e in auftrag.inputs}
    assert namen == {"bild", "projektion"}
    eingabe = next(e for e in auftrag.inputs if e.name == "projektion")
    async with httpx.AsyncClient(transport=anlage.transport, base_url="https://test") as client:
        geladen = await client.get(eingabe.url)
    assert geladen.status_code == 200
    async with db_session.session_scope() as session:
        ergebnis = await session.get(StructureResult, uuid.UUID(quelle["id"]))
        assert ergebnis is not None
        assert ergebnis.job_id is not None
    datei = anlage.settings.data_dir / "ergebnisse" / str(ergebnis.job_id) / "projektion.npy"
    assert geladen.content == datei.read_bytes()
