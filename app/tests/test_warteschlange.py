"""Warteschlange und Worker-Protokoll über die HTTP-Schnittstelle."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text

from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.db.models import Job, JobStatus, Photo, PhotoStatus, Queue, Worker
from feldblick.jobs import events, queue, results, signing
from feldblick.worker import APP_TASKS, run_one
from feldblick_protokoll import (
    ClaimedJob,
    ResultEnvelope,
    SpeciesPayload,
)
from feldblick_protokoll.client import ProtocolError
from feldblick_protokoll.loop import JobControl, process
from feldblick_protokoll.payloads import TaxonScore

from .bilder import jpeg_mit_exif
from .hilfen import client_fuer
from .worker_hilfen import TOKEN, Anlage, auftraege, ergebnis, foto_hochladen, zustand


@pytest.mark.db
async def test_zwei_worker_holen_gleichzeitig_verschiedene_auftraege(anlage: Anlage) -> None:
    angelegt = set(await auftraege(anlage, 10))
    erster, zweiter = anlage.worker("w1"), anlage.worker("w2")
    abgeholt = await asyncio.gather(
        *[erster.claim() for _ in range(6)], *[zweiter.claim() for _ in range(6)]
    )
    jobs = [j for j in abgeholt if j is not None]
    assert len(jobs) == 10
    assert {uuid.UUID(j.job_id) for j in jobs} == angelegt
    assert abgeholt.count(None) == 2
    async with db_session.session_scope() as db:
        gemeldet = set((await db.scalars(select(Worker.id))).all())
    assert gemeldet == {"w1", "w2"}


@pytest.mark.db
async def test_prioritaet_und_position(anlage: Anlage) -> None:
    spaet = await auftraege(anlage, 1, priority=200)
    frueh = await auftraege(anlage, 2, priority=10)
    async with client_fuer(anlage.app) as client:
        info = (await client.get(f"/api/v1/jobs/{spaet[0]}", headers=anlage.kopf)).json()
    assert (info["phase"], info["position"]) == ("wartend", 3)
    job = await anlage.worker().claim()
    assert job is not None
    assert uuid.UUID(job.job_id) == frueh[0]


@pytest.mark.db
async def test_abgelaufener_lease_wird_neu_vergeben(anlage: Anlage) -> None:
    (job_id,) = await auftraege(anlage, 1)
    erster, zweiter = anlage.worker("w1"), anlage.worker("w2")
    job = await erster.claim()
    assert job is not None
    assert await zweiter.claim() is None
    async with db_session.session_scope() as db:
        await db.execute(
            text("UPDATE job SET lease_until = now() - interval '1 second' WHERE id = :id"),
            {"id": job_id},
        )
    neu = await zweiter.claim()
    assert neu is not None
    assert neu.job_id == str(job_id)
    assert neu.attempt == 2
    with pytest.raises(ProtocolError) as fehler:
        await erster.heartbeat(job.job_id)
    assert (fehler.value.status, fehler.value.code) == (409, "lease_verloren")
    with pytest.raises(ProtocolError) as fehler:
        await erster.submit(job.job_id, ergebnis("w1"), {})
    assert fehler.value.code == "lease_verloren"
    antwort = await zweiter.submit(neu.job_id, ergebnis("w2"), {})
    assert antwort.status == "uebernommen"
    gespeichert = await zustand(job_id)
    assert gespeichert.status is JobStatus.SUCCEEDED
    assert gespeichert.worker_id == "w2"


@pytest.mark.db
async def test_lease_ohne_versuche_scheitert(anlage: Anlage) -> None:
    (job_id,) = await auftraege(anlage, 1)
    async with db_session.session_scope() as db:
        await db.execute(
            text(
                "UPDATE job SET status = 'RUNNING', attempts = 3, worker_id = 'w9',"
                " lease_until = now() - interval '1 second' WHERE id = :id"
            ),
            {"id": job_id},
        )
        assert await queue.reap_expired(db) == 1
    gespeichert = await zustand(job_id)
    assert gespeichert.status is JobStatus.FAILED
    assert gespeichert.error_class == "zeitueberschreitung"


@pytest.mark.db
async def test_doppelt_gemeldetes_ergebnis_wird_einmal_uebernommen(
    anlage: Anlage, monkeypatch: pytest.MonkeyPatch
) -> None:
    aufrufe: list[str] = []

    async def uebernahme(_db: Any, job: Job, _e: ResultEnvelope, _f: dict[str, Any]) -> None:
        aufrufe.append(str(job.id))

    monkeypatch.setitem(results.HANDLERS, "capture_kind", uebernahme)
    await auftraege(anlage, 1)
    worker = anlage.worker()
    job = await worker.claim()
    assert job is not None
    erstes = ergebnis("w1")
    karte = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    erstes = erstes.model_copy(update={"files": ["karte.png"]})
    assert (await worker.submit(job.job_id, erstes, {"karte.png": karte})).status == "uebernommen"
    wieder = await worker.submit(job.job_id, erstes, {"karte.png": karte})
    assert wieder.status == "bereits_uebernommen"
    assert aufrufe == [job.job_id]
    with pytest.raises(ProtocolError) as fehler:
        await worker.submit(job.job_id, ergebnis("w1", seed=7), {})
    assert (fehler.value.status, fehler.value.code) == (409, "ergebnis_doppelt")
    gespeichert = await zustand(job.job_id)
    assert gespeichert.seed == 0
    assert gespeichert.result["seed"] == 0
    assert gespeichert.model_versions == {"siglip2-test": "abc"}
    assert gespeichert.code_version == "test"
    ablage = anlage.settings.data_dir / "ergebnisse" / job.job_id / "karte.png"
    assert ablage.read_bytes() == karte


@pytest.mark.db
@pytest.mark.parametrize("fall", ["schema", "art", "datei", "dateityp"])
async def test_ungueltiges_ergebnis(
    anlage: Anlage, monkeypatch: pytest.MonkeyPatch, fall: str
) -> None:
    aufrufe: list[str] = []

    async def uebernahme(_db: Any, job: Job, _e: ResultEnvelope, _f: dict[str, Any]) -> None:
        aufrufe.append(str(job.id))

    monkeypatch.setitem(results.HANDLERS, "capture_kind", uebernahme)
    await auftraege(anlage, 1)
    worker = anlage.worker()
    job = await worker.claim()
    assert job is not None
    async with httpx.AsyncClient(transport=anlage.transport, base_url="https://test") as http:
        kopf = {"Authorization": f"Bearer {TOKEN}"}
        gueltig = json.loads(ergebnis("w1").model_dump_json())
        teile: list[tuple[str, tuple[str, bytes, str]]] = []
        if fall == "schema":
            gueltig["payload"]["scores"]["AERIAL"] = 0.9
        elif fall == "art":
            gueltig["payload"] = json.loads(
                SpeciesPayload(
                    candidate_list="test", scores=[TaxonScore(taxon_key=1, score=2.0)]
                ).model_dump_json()
            )
        elif fall == "datei":
            gueltig["files"] = ["fehlt.png"]
        else:
            gueltig["files"] = ["karte.png"]
            teile.append(("files", ("karte.png", b"MZ\x90\x00 kein Bild", "image/png")))
        teile.insert(0, ("result", ("result.json", json.dumps(gueltig).encode(), "a/json")))
        antwort = await http.post(
            f"/api/intern/v1/worker/jobs/{job.job_id}/result", files=teile, headers=kopf
        )
    assert antwort.status_code == 422
    assert antwort.json()["error"]["code"] == "ergebnis_ungueltig"
    assert aufrufe == []
    gespeichert = await zustand(job.job_id)
    assert gespeichert.status is JobStatus.QUEUED
    assert gespeichert.error_class == "ergebnis_ungueltig"
    assert gespeichert.attempts == 1
    assert not (anlage.settings.data_dir / "ergebnisse" / job.job_id).exists()
    zwischen = anlage.settings.data_dir / "tmp"
    assert not zwischen.exists() or not list(zwischen.iterdir())


@pytest.mark.db
async def test_ungueltiges_ergebnis_eines_frueheren_workers_aendert_den_auftrag_nicht(
    anlage: Anlage,
) -> None:
    (auftrag,) = await auftraege(anlage, 1)
    frueher, jetzt = anlage.worker("w1"), anlage.worker("w2")
    assert await frueher.claim() is not None
    async with db_session.session_scope() as db:
        await db.execute(
            text("UPDATE job SET lease_until = now() - interval '1 second' WHERE id = :id"),
            {"id": auftrag},
        )
        assert await queue.reap_expired(db) == 1
    zweiter = await jetzt.claim()
    assert zweiter is not None
    assert zweiter.job_id == str(auftrag)
    async with httpx.AsyncClient(transport=anlage.transport, base_url="https://test") as http:
        kopf = {"Authorization": f"Bearer {TOKEN}"}
        for inhalt in (b'{"worker_id": "w1"}', b"kein JSON", b'{"worker_id": 2}', b"[]"):
            antwort = await http.post(
                f"/api/intern/v1/worker/jobs/{auftrag}/result",
                files=[("result", ("result.json", inhalt, "application/json"))],
                headers=kopf,
            )
            assert antwort.status_code == 422
    gespeichert = await zustand(auftrag)
    assert gespeichert.status is JobStatus.RUNNING
    assert gespeichert.worker_id == "w2"
    assert gespeichert.attempts == 2
    assert gespeichert.error_class != "ergebnis_ungueltig"
    assert (await jetzt.submit(zweiter.job_id, ergebnis("w2"), {})).status == "uebernommen"


@pytest.mark.db
async def test_wiederholung_mit_rueckstellung(anlage: Anlage) -> None:
    from feldblick_protokoll import Failure

    (job_id,) = await auftraege(anlage, 1)
    worker = anlage.worker()
    for versuch in (1, 2, 3):
        job = await worker.claim()
        assert job is not None
        assert job.attempt == versuch
        await worker.fail(
            job.job_id, Failure(worker_id="w1", error_class="speicher", message="voll")
        )
        gespeichert = await zustand(job_id)
        if versuch < 3:
            assert gespeichert.status is JobStatus.QUEUED
            assert await worker.claim() is None
            async with db_session.session_scope() as db:
                abstand = await db.scalar(
                    text("SELECT extract(epoch FROM run_after - now()) FROM job WHERE id = :id"),
                    {"id": job_id},
                )
                assert 30 * 2 ** (versuch - 1) - 5 < abstand <= 30 * 2 ** (versuch - 1)
                await db.execute(
                    text("UPDATE job SET run_after = now() WHERE id = :id"), {"id": job_id}
                )
    gespeichert = await zustand(job_id)
    assert gespeichert.status is JobStatus.FAILED
    assert gespeichert.error_class == "speicher"

    (endgueltig,) = await auftraege(anlage, 1)
    job = await worker.claim()
    assert job is not None
    await worker.fail(
        job.job_id,
        Failure(worker_id="w1", error_class="eingabe", message="defekt", retryable=False),
    )
    assert (await zustand(endgueltig)).status is JobStatus.FAILED


@pytest.mark.db
async def test_abbruch(anlage: Anlage, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(queue, "HEARTBEAT_SECONDS", 0.05)
    wartend, laufend = await auftraege(anlage, 2)
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(f"/api/v1/jobs/{wartend}/cancel", headers=anlage.kopf)
        assert antwort.json()["phase"] == "abgebrochen"
        worker = anlage.worker()
        job = await worker.claim()
        assert job is not None
        assert job.job_id == str(laufend)

        gestartet = asyncio.Event()

        async def endlos(
            _job: ClaimedJob, _inputs: dict[str, Path], _control: JobControl
        ) -> tuple[ResultEnvelope, dict[str, bytes]]:
            gestartet.set()
            await asyncio.Event().wait()
            raise AssertionError

        async def abbrechen() -> None:
            await gestartet.wait()
            antwort = await client.post(f"/api/v1/jobs/{laufend}/cancel", headers=anlage.kopf)
            assert antwort.status_code == 200

        ausgang, _ = await asyncio.gather(
            process(worker, job, endlos, anlage.settings.data_dir / "worker"), abbrechen()
        )
        assert ausgang == "abgebrochen"
        assert (await worker.heartbeat(job.job_id)).cancel is True
        with pytest.raises(ProtocolError) as fehler:
            await worker.submit(job.job_id, ergebnis("w1"), {})
        assert fehler.value.code == "auftrag_abgebrochen"
        assert await worker.claim() is None
        fertig = await client.post(f"/api/v1/jobs/{laufend}/cancel", headers=anlage.kopf)
        assert fertig.status_code == 200
    assert (await zustand(laufend)).status is JobStatus.CANCELLED


@pytest.mark.db
async def test_abgeschlossener_auftrag_laesst_sich_nicht_abbrechen(anlage: Anlage) -> None:
    await auftraege(anlage, 1)
    worker = anlage.worker()
    job = await worker.claim()
    assert job is not None
    await worker.submit(job.job_id, ergebnis("w1"), {})
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(f"/api/v1/jobs/{job.job_id}/cancel", headers=anlage.kopf)
    assert antwort.status_code == 409
    assert antwort.json()["error"]["code"] == "auftrag_zustand"


@pytest.mark.db
async def test_falsches_token_und_signierte_adressen(anlage: Anlage) -> None:
    await foto_hochladen(anlage)
    with pytest.raises(ProtocolError) as fehler:
        await anlage.worker(token="fbw_" + "x" * 43).claim()
    assert (fehler.value.status, fehler.value.code) == (401, "worker_token")
    async with httpx.AsyncClient(transport=anlage.transport, base_url="https://test") as http:
        ohne = await http.post("/api/intern/v1/worker/claim", json={})
        assert ohne.status_code == 401
        job = await anlage.worker().claim()
        assert job is not None
        adresse = job.inputs[0].url
        assert (await http.get(adresse)).status_code == 200
        verfaelscht = re.sub(
            r"sig=([0-9a-f])", lambda m: "sig=" + "0123"[m.group(1) == "0"], adresse
        )
        assert (await http.get(verfaelscht)).status_code == 403
        abgelaufen = signing.input_path(anlage.settings, job.job_id, "bild", now=0)
        antwort = await http.get(abgelaufen)
        assert antwort.status_code == 403
        assert antwort.json()["error"]["code"] == "adresse_ungueltig"
        anderer = adresse.replace(job.job_id, str(uuid.uuid4()))
        assert (await http.get(anderer)).status_code == 403
        await anlage.worker().submit(job.job_id, ergebnis("w1"), {})
        assert (await http.get(adresse)).status_code == 403


@pytest.mark.db
async def test_upload_legt_bildzuordnung_an(anlage: Anlage) -> None:
    foto_id = await foto_hochladen(anlage)
    async with client_fuer(anlage.app) as client:
        liste = (
            await client.get(f"/api/v1/projects/{anlage.projekt_id}/jobs", headers=anlage.kopf)
        ).json()
    assert [(j["kind"], j["queue"], j["photo_id"]) for j in liste] == [
        ("capture_kind", "CPU", foto_id)
    ]
    job = await anlage.worker().claim()
    assert job is not None
    assert job.context["width"] == 640
    assert job.inputs[0].name == "bild"


@pytest.mark.db
async def test_kennzahlen_je_auftrag(anlage: Anlage) -> None:
    await auftraege(anlage, 1, queue=Queue.GPU)
    worker = anlage.worker("gpu-1", queues=("GPU",))
    job = await worker.claim()
    assert job is not None
    await worker.submit(job.job_id, ergebnis("gpu-1", gpu_seconds=2.5), {})
    async with client_fuer(anlage.app) as client:
        info = (await client.get(f"/api/v1/jobs/{job.job_id}", headers=anlage.kopf)).json()
    assert info["phase"] == "fertig"
    assert info["gpu_seconds"] == 2.5
    assert info["wait_seconds"] >= 0
    assert info["run_seconds"] >= 0
    assert info["model_versions"] == {"siglip2-test": "abc"}


def _ereignisse(roh: str) -> list[dict[str, Any]]:
    return [
        json.loads(block.split("data: ", 1)[1])
        for block in roh.split("\n\n")
        if "event: auftrag" in block
    ]


@pytest.mark.db
async def test_ereignisse_als_server_sent_events(
    anlage: Anlage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(events, "POLL_SECONDS", 0.02)
    (job_id,) = await auftraege(anlage, 1)
    worker = anlage.worker()

    async def bearbeiten() -> None:
        await asyncio.sleep(0.15)
        job = await worker.claim()
        assert job is not None
        await asyncio.sleep(0.1)
        await worker.heartbeat(job.job_id, 0.5)
        await asyncio.sleep(0.1)
        await worker.submit(job.job_id, ergebnis("w1"), {})

    async with client_fuer(anlage.app) as client:
        antwort, _ = await asyncio.gather(
            client.get(f"/api/v1/jobs/{job_id}/events", headers=anlage.kopf), bearbeiten()
        )
    assert antwort.headers["content-type"].startswith("text/event-stream")
    verlauf = _ereignisse(antwort.text)
    assert verlauf[0]["phase"] == "wartend"
    assert verlauf[0]["position"] == 1
    assert ("laeuft", 0.5) in [(e["phase"], e["progress"]) for e in verlauf]
    assert verlauf[-1]["phase"] == "fertig"


@pytest.mark.db
async def test_app_worker(anlage: Anlage, monkeypatch: pytest.MonkeyPatch) -> None:
    async def aufgabe(_db: Any, _settings: Settings, job: Job) -> dict[str, Any]:
        if job.params.get("scheitern"):
            raise RuntimeError("geplant")
        return {"gezaehlt": 3}

    monkeypatch.setitem(APP_TASKS, "testaufgabe", aufgabe)
    async with db_session.session_scope() as db:
        gut = await queue.enqueue(db, queue=Queue.APP, kind="testaufgabe")
        schlecht = await queue.enqueue(
            db, queue=Queue.APP, kind="testaufgabe", params={"scheitern": True}, priority=200
        )
    assert await run_one(anlage.settings, "app-test") is True
    assert (await zustand(gut.id)).result == {"gezaehlt": 3}
    assert await run_one(anlage.settings, "app-test") is True
    fehlgeschlagen = await zustand(schlecht.id)
    assert fehlgeschlagen.status is JobStatus.QUEUED
    assert fehlgeschlagen.error_class == "intern"
    assert fehlgeschlagen.error_message == "RuntimeError"
    assert await run_one(anlage.settings, "app-test") is False


@pytest.mark.db
async def test_idempotente_anlage(anlage: Anlage) -> None:
    async with db_session.session_scope() as db:
        erster = await queue.enqueue(db, queue=Queue.CPU, kind="species", idempotency_key="k1")
        zweiter = await queue.enqueue(db, queue=Queue.CPU, kind="species", idempotency_key="k1")
    assert erster.id == zweiter.id


class Aufzeichnung(httpx.AsyncBaseTransport):
    """Hält Anfragen und Antworten des Workers in ihrer Reihenfolge fest."""

    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self.inner = inner
        self.paare: list[list[str]] = []
        self.herzschlag = asyncio.Event()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        pfad = re.sub(r"[0-9a-f-]{36}", "{job_id}", request.url.path)
        paar = [f"W->>A: {request.method} {pfad}"]
        self.paare.append(paar)
        response = await self.inner.handle_async_request(request)
        paar.append(f"A-->>W: {response.status_code}")
        if "heartbeat" in pfad:
            self.herzschlag.set()
        return response


WURZEL = Path(__file__).resolve().parents[2]


def _diagramm() -> list[str]:
    text_ = (WURZEL / "docs" / "architektur.md").read_text(encoding="utf-8")
    block = text_.split("<!-- worker-ablauf:anfang -->", 1)[1].split("<!-- worker-ablauf:ende -->")[
        0
    ]
    schritte = []
    for zeile in block.splitlines():
        anfrage = re.match(r"\s*W->>A: (GET|POST) (\S+)", zeile)
        antwort = re.match(r"\s*A-->>W: (\d{3})", zeile)
        if anfrage:
            schritte.append(f"W->>A: {anfrage.group(1)} {anfrage.group(2)}")
        elif antwort:
            schritte.append(f"A-->>W: {antwort.group(1)}")
    return schritte


@pytest.mark.db
async def test_ablauf_wie_im_sequenzdiagramm(
    anlage: Anlage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(queue, "HEARTBEAT_SECONDS", 0.05)
    await foto_hochladen(anlage)
    aufzeichnung = Aufzeichnung(anlage.transport)
    worker = anlage.worker(transport=aufzeichnung)

    async def analyse(
        job: ClaimedJob, inputs: dict[str, Path], _control: JobControl
    ) -> tuple[ResultEnvelope, dict[str, bytes]]:
        assert inputs["bild"].stat().st_size == job.inputs[0].size_bytes
        await aufzeichnung.herzschlag.wait()
        return ergebnis("w1"), {}

    job = await worker.claim()
    assert job is not None
    assert await process(worker, job, analyse, anlage.settings.data_dir / "worker") == "geliefert"
    # Herzschläge wiederholen sich, verglichen wird die Reihenfolge des ersten Auftretens.
    erste: list[str] = []
    for paar in aufzeichnung.paare:
        if paar[0] not in erste:
            erste.extend(paar)
    assert erste == _diagramm()


@pytest.mark.db
async def test_status_des_fotos_folgt_den_auftraegen(anlage: Anlage) -> None:
    foto_id = uuid.UUID(await foto_hochladen(anlage))

    async def status() -> PhotoStatus:
        async with db_session.session_scope() as db:
            foto = await db.get(Photo, foto_id)
            assert foto is not None
            return foto.status

    assert await status() is PhotoStatus.UPLOADED
    async with db_session.session_scope() as db:
        zuordnung = await db.scalar(select(Job).where(Job.photo_id == foto_id))
        assert zuordnung is not None
        await db.execute(
            text("UPDATE photo SET status = 'PROCESSING' WHERE id = :id"), {"id": foto_id}
        )
        zweiter = await queue.enqueue(
            db, queue=Queue.GPU, kind="species", photo_id=foto_id, project_id=anlage.projekt_id
        )
        zuordnung.status = JobStatus.SUCCEEDED
        await db.flush()
        await queue.settle_photo(db, zuordnung)
    assert await status() is PhotoStatus.PROCESSING
    async with db_session.session_scope() as db:
        await queue.cancel(db, zweiter.id)
    assert await status() is PhotoStatus.ANALYSED

    async with db_session.session_scope() as db:
        neu = await queue.enqueue(
            db, queue=Queue.CPU, kind="structure", photo_id=foto_id, project_id=anlage.projekt_id
        )
    assert await status() is PhotoStatus.PROCESSING
    async with db_session.session_scope() as db:
        job = await db.get(Job, neu.id)
        assert job is not None
        job.attempts = job.max_attempts
        await queue.record_failure(db, job, error_class="x", message="Test", retryable=True)
    assert await status() is PhotoStatus.ANALYSED

    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", ("zweites.jpg", jpeg_mit_exif(saat=3)))],
            headers=anlage.kopf,
        )
    zweites = uuid.UUID(antwort.json()["results"][0]["photo_id"])
    async with db_session.session_scope() as db:
        zuordnung = await db.scalar(select(Job).where(Job.photo_id == zweites))
        assert zuordnung is not None
        zuordnung.attempts = zuordnung.max_attempts
        await queue.record_failure(db, zuordnung, error_class="x", message="Test", retryable=True)
        foto = await db.get(Photo, zweites)
        assert foto is not None
        assert foto.status is PhotoStatus.FAILED


async def test_gleichzeitig_endende_auftraege_schliessen_das_foto_ab(anlage: Anlage) -> None:
    """Zwei Worker melden die letzten Aufträge eines Fotos im selben Augenblick."""
    foto_id = uuid.UUID(await foto_hochladen(anlage))
    async with db_session.session_scope() as db:
        await db.execute(
            text("UPDATE job SET status = 'SUCCEEDED' WHERE photo_id = :id"), {"id": foto_id}
        )
        await db.execute(
            text("UPDATE photo SET status = 'PROCESSING' WHERE id = :id"), {"id": foto_id}
        )
        offen = [
            (
                await queue.enqueue(
                    db, queue=q, kind=k, photo_id=foto_id, project_id=anlage.projekt_id
                )
            ).id
            for q, k in ((Queue.GPU, "detection"), (Queue.APP, "species_prior"))
        ]
        await db.execute(
            text("UPDATE job SET status = 'RUNNING' WHERE id = ANY(:ids)"), {"ids": offen}
        )

    async def abschliessen(db: Any, job_id: uuid.UUID) -> None:
        job = await db.get(Job, job_id)
        job.status = JobStatus.SUCCEEDED
        await db.flush()
        await queue.settle_photo(db, job)

    erste = db_session.factory()()
    zweite = db_session.factory()()
    try:
        # Die erste Transaktion schließt ab, ohne schon festzuschreiben. Die zweite beginnt
        # gleichzeitig und wartet an der Sperre, bis die erste festgeschrieben ist.
        await abschliessen(erste, offen[0])
        zweiter_abschluss = asyncio.create_task(abschliessen(zweite, offen[1]))
        await asyncio.sleep(0.3)
        assert not zweiter_abschluss.done()
        await erste.commit()
        await asyncio.wait_for(zweiter_abschluss, timeout=10)
        await zweite.commit()
    finally:
        await erste.close()
        await zweite.close()

    async with db_session.session_scope() as db:
        foto = await db.get(Photo, foto_id)
        assert foto is not None
        assert foto.status is PhotoStatus.ANALYSED
