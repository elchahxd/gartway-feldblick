"""Vorlagen nach Beispielen: markieren, speichern, anwenden und zählen, mit dem Simulator."""

from __future__ import annotations

import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image, ImageDraw
from sqlalchemy import select

from analyse_simulator.worker import Simulator
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import Job, ProjectMember, Role
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .test_erhebungen import GEBIET
from .worker_hilfen import TOKEN, Anlage

RADIUS = 18
GELB = [(150, 150), (420, 210), (700, 120), (1000, 300), (210, 600), (520, 700), (830, 640)]
BLAU = [(300, 420), (900, 480)]


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings_ = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings_)
    person = await konto("vorlagen@example.org", [Role.CONTRIBUTOR, Role.REVIEWER, Role.MANAGER])
    eigenes = await projekt("Vorlagen", [person])
    kopf = await sitzung(app, person)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings_, kopf, eigenes.id, transport)


def wiese(versatz: int = 0, gelb: list[tuple[int, int]] = GELB) -> bytes:
    """Grüne Fläche mit gelben und blauen Blüten. Der Versatz macht jedes Foto eindeutig."""
    bild = Image.new("RGB", (1200, 900), (70, 125 + versatz, 55))
    zeichnen = ImageDraw.Draw(bild)
    for punkte, farbe in ((gelb, (240, 205, 35)), (BLAU, (50, 70, 210))):
        for cx, cy in punkte:
            x, y = cx + versatz, cy + versatz
            zeichnen.ellipse((x - RADIUS, y - RADIUS, x + RADIUS, y + RADIUS), fill=farbe)
    puffer = BytesIO()
    bild.save(puffer, "PNG")
    return puffer.getvalue()


async def hochladen(anlage: Anlage, daten: bytes, name: str, **felder: str) -> str:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", (name, daten))],
            data=felder,
            headers=anlage.kopf,
        )
    assert antwort.status_code in (200, 201, 207), antwort.text
    return str(antwort.json()["results"][0]["photo_id"])


async def anfrage(anlage: Anlage, methode: str, pfad: str, status: int, **werte: Any) -> Any:
    async with client_fuer(anlage.app) as client:
        antwort = await client.request(methode, f"/api/v1{pfad}", headers=anlage.kopf, **werte)
    assert antwort.status_code == status, antwort.text
    return antwort.json() if antwort.content else None


def beispiel(foto_id: str, mitte: tuple[int, int], versatz: int = 0) -> dict[str, Any]:
    x, y = mitte[0] + versatz, mitte[1] + versatz
    return {"photo_id": foto_id, "box": [x - RADIUS, y - RADIUS, x + RADIUS, y + RADIUS]}


async def abarbeiten(anlage: Anlage, tmp_path: Path) -> int:
    faehigkeiten = Capabilities(
        worker_id="sim-vorlagen",
        queues=["GPU"],
        kinds=["detection"],
        device="cpu",
        code_version="t",
    )
    client = WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)
    simulator = Simulator("sim-vorlagen", tmp_path, scenario="normal")
    return await run(client, simulator.analyse, tmp_path, wait_seconds=0, idle_exit_seconds=0)


@pytest.mark.db
async def test_vom_markieren_bis_zur_zaehlung(anlage: Anlage, tmp_path: Path) -> None:
    quelle = await hochladen(anlage, wiese(), "quelle.png")
    weniger = GELB[:4]
    ziel = await hochladen(anlage, wiese(4, weniger), "ziel.png")
    vorlage = await anfrage(
        anlage,
        "POST",
        f"/projects/{anlage.projekt_id}/templates",
        201,
        json={
            "name": "  Gelbe  Blüte ",
            "examples": [beispiel(quelle, GELB[0]), beispiel(quelle, GELB[1])],
        },
    )
    assert vorlage["name"] == "Gelbe Blüte"
    assert vorlage["object_set"] == f"vorlage:{uuid.UUID(vorlage['id']).hex}"
    liste = await anfrage(anlage, "GET", f"/projects/{anlage.projekt_id}/templates", 200)
    assert [v["id"] for v in liste] == [vorlage["id"]]

    angewendet = await anfrage(
        anlage,
        "POST",
        f"/templates/{vorlage['id']}/apply",
        202,
        json={"photo_ids": [quelle, ziel]},
    )
    assert len(angewendet["job_ids"]) == 2
    async with db_session.session_scope() as db:
        job = await db.get(Job, uuid.UUID(angewendet["job_ids"][0]))
        assert job is not None
        assert job.params["model"] == "owlv2-base-ensemble"
        # Beide Beispiele stammen aus demselben Foto und teilen sich eine Eingabe.
        assert {b["eingabe"] for b in job.params["beispiele"]} == {"beispiel-0"}
    assert await abarbeiten(anlage, tmp_path) == 2

    for foto, gelbe in ((quelle, GELB), (ziel, weniger)):
        (zaehlung,) = [
            z
            for z in await anfrage(anlage, "GET", f"/photos/{foto}/counts", 200)
            if z["object_set"] == vorlage["object_set"]
        ]
        assert zaehlung["group"] == "Gelbe Blüte"
        assert zaehlung["label"]["de"] == "Gelbe Blüte"
        assert zaehlung["calibrated"] is False
        assert "Beispielen der Vorlage" in zaehlung["calibration_note"]["de"]
        assert zaehlung["automatic"]["detections"] == len(gelbe)
        markierungen = await anfrage(
            anlage,
            "GET",
            f"/photos/{foto}/detections",
            200,
            params={"object_set": vorlage["object_set"]},
        )
        assert len(markierungen) == len(gelbe)
        assert {m["label"] for m in markierungen} == {"Gelbe Blüte"}
        # Blaue Blüten haben eine andere Farbe und zählen nicht.
        for cx, cy in BLAU:
            assert not any(
                m["bbox"][0] <= cx <= m["bbox"][2] and m["bbox"][1] <= cy <= m["bbox"][3]
                for m in markierungen
            )


@pytest.mark.db
async def test_anwenden_auf_eine_erhebung(anlage: Anlage, tmp_path: Path) -> None:
    erhebung = await anfrage(
        anlage,
        "POST",
        f"/projects/{anlage.projekt_id}/surveys",
        201,
        json={
            "name": "Blühstreifen",
            "method": "QUADRAT",
            "sampling_design": "SYSTEMATIC",
            "start_date": "2026-05-01",
            "end_date": "2026-06-30",
            "area": GEBIET,
        },
    )
    fotos = [
        await hochladen(anlage, wiese(v), f"wiese-{v}.png", survey_id=erhebung["id"])
        for v in (0, 2, 6)
    ]
    ausserhalb = await hochladen(anlage, wiese(8), "ausserhalb.png")
    vorlage = await anfrage(
        anlage,
        "POST",
        f"/projects/{anlage.projekt_id}/templates",
        201,
        json={
            "name": "Blau",
            "examples": [beispiel(fotos[0], BLAU[0]), beispiel(fotos[1], BLAU[1], 2)],
        },
    )
    angewendet = await anfrage(
        anlage, "POST", f"/templates/{vorlage['id']}/apply", 202, json={"survey_id": erhebung["id"]}
    )
    assert len(angewendet["job_ids"]) == len(fotos)
    async with db_session.session_scope() as db:
        jobs = list(
            await db.scalars(select(Job).where(Job.id.in_(map(uuid.UUID, angewendet["job_ids"]))))
        )
    assert {str(j.photo_id) for j in jobs} == set(fotos)
    assert ausserhalb not in {str(j.photo_id) for j in jobs}
    assert {b["eingabe"] for b in jobs[0].params["beispiele"]} == {"beispiel-0", "beispiel-1"}
    assert await abarbeiten(anlage, tmp_path) == len(fotos)
    for foto in fotos:
        markierungen = await anfrage(
            anlage,
            "GET",
            f"/photos/{foto}/detections",
            200,
            params={"object_set": vorlage["object_set"]},
        )
        assert len(markierungen) == len(BLAU)


@pytest.mark.db
async def test_vorlagen_pruefen_eingaben_und_rechte(anlage: Anlage) -> None:
    foto = await hochladen(anlage, wiese(), "wiese.png")
    pfad = f"/projects/{anlage.projekt_id}/templates"
    zwei = [beispiel(foto, GELB[0]), beispiel(foto, GELB[1])]
    await anfrage(anlage, "POST", pfad, 422, json={"name": "Eins", "examples": zwei[:1]})
    draussen = {"photo_id": foto, "box": [1100, 800, 1300, 950]}
    await anfrage(anlage, "POST", pfad, 422, json={"name": "Rand", "examples": [zwei[0], draussen]})
    fremd = {"photo_id": str(uuid.uuid4()), "box": [1, 1, 20, 20]}
    await anfrage(anlage, "POST", pfad, 422, json={"name": "Fremd", "examples": [zwei[0], fremd]})
    vorlage = await anfrage(anlage, "POST", pfad, 201, json={"name": "Gelb", "examples": zwei})
    doppelt = await anfrage(anlage, "POST", pfad, 409, json={"name": "Gelb", "examples": zwei})
    assert doppelt["error"]["code"] == "vorlagenname_vergeben"
    anwenden = f"/templates/{vorlage['id']}/apply"
    await anfrage(anlage, "POST", anwenden, 422, json={})
    await anfrage(
        anlage, "POST", anwenden, 422, json={"photo_ids": [foto], "survey_id": str(uuid.uuid4())}
    )
    await anfrage(anlage, "POST", anwenden, 422, json={"photo_ids": [str(uuid.uuid4())]})

    erfasser = await konto("erfassung@example.org", [Role.CONTRIBUTOR])
    async with db_session.session_scope() as db:
        db.add(ProjectMember(project_id=anlage.projekt_id, account_id=erfasser.id))
    kopf = await sitzung(anlage.app, erfasser)
    async with client_fuer(anlage.app) as client:
        lesen = await client.get(f"/api/v1{pfad}", headers=kopf)
        assert lesen.status_code == 200
        anlegen = await client.post(
            f"/api/v1{pfad}", json={"name": "Neu", "examples": zwei}, headers=kopf
        )
        assert anlegen.status_code == 403

    await anfrage(anlage, "DELETE", f"/templates/{vorlage['id']}", 204)
    await anfrage(anlage, "POST", anwenden, 404, json={"photo_ids": [foto]})
