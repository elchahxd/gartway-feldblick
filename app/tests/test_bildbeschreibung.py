"""Bildbeschreibung durch ein Bild-Sprach-Modell als ungeprüfter Beleg."""

from __future__ import annotations

import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from analyse_simulator.worker import Simulator
from feldblick.analysis import description
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import Evidence, EvidenceKind, Queue, Role, SummaryScope
from feldblick.jobs import queue
from feldblick.summary import check
from feldblick.summary.package import IMAGE_DESCRIPTION, Item, Package
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

from .bilder import jpeg_mit_exif
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .test_bildzuordnung import hochladen
from .worker_hilfen import TOKEN, Anlage


def _paket() -> Package:
    paket = Package(scope=SummaryScope.SURVEY, scope_id=str(uuid.uuid4()), project_id="p")
    paket.add(
        Item(
            key="bellis",
            kind="taxon",
            de="Bellis perennis (Gänseblümchen) ist auf 4 Fotos bestimmt und von Fachleuten "
            "bestätigt.",
            en="Bellis perennis (daisy) is identified on 4 photos and confirmed by experts.",
            names=["Bellis perennis"],
            numbers=[4],
        )
    )
    paket.add(
        Item(
            key="bildbeschreibung:1",
            kind=IMAGE_DESCRIPTION,
            de="Die ungeprüfte automatische Bildbeschreibung von Foto wiese.jpg durch ein "
            "Bild-Sprach-Modell lautet „Dichte Wiese mit weißen Blüten von Achillea "
            "millefolium, etwa 30 Blütenstände.“",
            en="The unreviewed automatic image description of photo wiese.jpg by a vision "
            "language model reads “Dense meadow with white flowers of Achillea millefolium, "
            "about 30 flower heads.”",
        )
    )
    return paket


# Im Betrieb stammen die bekannten Gattungen aus der Kandidatenliste.
GATTUNGEN = {"Achillea", "Bellis"}


def _pruefe(text: str, marken: list[str], sprache: str = "de") -> list[str]:
    return check.check_sentence(text, marken, _paket(), sprache, GATTUNGEN).findings


def test_bildbeschreibung_stuetzt_nur_den_aufbau() -> None:
    gekennzeichnet = "Laut ungeprüfter Bildbeschreibung zeigt Foto wiese.jpg eine dichte Wiese."
    assert _pruefe(gekennzeichnet, ["B2"]) == []
    englisch = "According to the unreviewed image description, photo wiese.jpg shows a meadow."
    assert _pruefe(englisch, ["B2"], "en") == []

    als_tatsache = "Foto wiese.jpg zeigt eine dichte Wiese mit weißen Blüten."
    assert _pruefe(als_tatsache, ["B2"]) == ["bildbeschreibung_als_tatsache"]


def test_taxon_allein_aus_der_bildbeschreibung_wird_abgewiesen() -> None:
    satz = "Laut ungeprüfter Bildbeschreibung blüht Achillea millefolium auf der Wiese."
    assert "taxon_nur_bildbeschreibung" in _pruefe(satz, ["B2"])
    englisch = "The unreviewed image description shows Achillea millefolium in the meadow."
    assert "taxon_nur_bildbeschreibung" in _pruefe(englisch, ["B2"], "en")
    # Auch die Gattung allein zählt als Taxon.
    gattung = "Laut ungeprüfter Bildbeschreibung blüht Achillea auf der dichten Wiese."
    assert "taxon_nur_bildbeschreibung" in _pruefe(gattung, ["B2"])
    # Mit einem Beleg, der das Taxon trägt, ist der Name gedeckt.
    belegt = "Bellis perennis ist auf vier Fotos von Fachleuten bestätigt."
    assert _pruefe(belegt, ["B1", "B2"]) == []


def test_zahl_allein_aus_der_bildbeschreibung_wird_abgewiesen() -> None:
    satz = "Laut ungeprüfter Bildbeschreibung zeigt die Wiese etwa 30 Blütenstände."
    assert "zahl_nur_bildbeschreibung" in _pruefe(satz, ["B2"])
    for code in ("taxon_nur_bildbeschreibung", "zahl_nur_bildbeschreibung"):
        assert check.finding_texts([code], "de")[0].endswith(".")
        assert check.finding_texts([code], "en")[0].endswith(".")


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings)
    person = await konto("beschreibung@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Bildbeschreibung", [person])
    kopf = await sitzung(app, person)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings, kopf, eigenes.id, transport)


def _gpu_worker(anlage: Anlage) -> WorkerClient:
    faehigkeiten = Capabilities(
        worker_id="sim-gpu",
        queues=["GPU"],
        kinds=["image_description"],
        models={"qwen3-vl-2b-instruct": "sim"},
        device="cuda",
        code_version="test",
    )
    return WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)


@pytest.mark.db
async def test_beschreibung_aus_dem_simulator_ist_ungeprueft(
    anlage: Anlage, tmp_path: Path
) -> None:
    foto_id = await hochladen(anlage, jpeg_mit_exif(), "wiese.jpg")
    async with client_fuer(anlage.app) as client:
        leer = await client.get(f"/api/v1/photos/{foto_id}/image-description", headers=anlage.kopf)
    assert leer.status_code == 200
    assert leer.json() is None

    async with db_session.session_scope() as db:
        await queue.enqueue(
            db, queue=Queue.GPU, kind="image_description", photo_id=uuid.UUID(foto_id)
        )
    simulator = Simulator("sim-gpu", tmp_path, cold_start_seconds=0)
    assert (
        await run(_gpu_worker(anlage), simulator.analyse, tmp_path, wait_seconds=0, max_jobs=1) == 1
    )

    async with db_session.session_scope() as db:
        belege = list(
            await db.scalars(
                select(Evidence).where(
                    Evidence.kind == EvidenceKind.IMAGE_DESCRIPTION,
                    Evidence.photo_id == uuid.UUID(foto_id),
                )
            )
        )
    assert len(belege) == 1
    beleg = belege[0]
    assert beleg.title == description.TITLE == "Bildbeschreibung durch Modell, ungeprüft"
    assert beleg.content["automatisch"] is True
    assert beleg.content["geprueft"] is False
    assert beleg.content["revision"]
    assert "ungeprüft" in beleg.citation

    async with client_fuer(anlage.app) as client:
        antwort = await client.get(
            f"/api/v1/photos/{foto_id}/image-description", headers=anlage.kopf
        )
    assert antwort.status_code == 200
    daten = antwort.json()
    assert daten["beleg_id"] == str(beleg.id)
    assert daten["de"]
    assert daten["en"]
    assert daten["automatisch"] is True
    assert daten["geprueft"] is False
    assert daten["modell"] == beleg.content["modell"]
