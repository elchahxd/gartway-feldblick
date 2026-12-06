"""Weitere Artengruppen: Wahl der Kandidatenliste und Bestimmung einer Markierung als Ausschnitt.

Die Tests laufen gegen den Analyse-Simulator mit kleinen festen Listen je Gruppe. Die Regeln
sind die aus `config/analysewege.yaml`, nur die Kennungen der Listen zeigen auf die Testlisten.
"""

from __future__ import annotations

import io
import shutil
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
import yaml
from sqlalchemy import select, text

from analyse_simulator.worker import Simulator
from feldblick.analysis import pathways, species_lists
from feldblick.analysis.species import activate_calibration
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import (
    Detection,
    DetectionKind,
    Job,
    JobStatus,
    Provenance,
    Queue,
    ResultStatus,
    Role,
    SpeciesPrediction,
)
from feldblick.server.routes.species import MIN_REGION_PX, detection_region
from feldblick.taxa import candidates
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

from .bilder import _bild
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage

LISTEN = Path(__file__).parent / "daten" / "kandidaten"
# Testlisten statt der großen Listen, Kennungen je Artengruppe.
ERSATZ = {
    "gefaesspflanzen-de": "klein",
    "bestaeuber-de": "bestaeuber-klein",
    "grosspilze-de": "pilze-klein",
}
REGELN = pathways.load(pathways.default_path()).species_lists


def test_listenwahl_nach_vorrang() -> None:
    alle = {"gefaesspflanzen-de", "bestaeuber-de", "grosspilze-de", "moose-de"}
    pilz = {"pflanze": 0.05, "bestaeuber": 0.03, "pilz": 0.9, "moos": 0.02}

    def wahl(**werte: Any) -> species_lists.Choice:
        return species_lists.decide(REGELN, alle, **werte)

    nah = wahl(capture_kind="CLOSEUP", subjects=pilz)
    assert (nah.slug, nah.reason) == ("grosspilze-de", "bildzuordnung")
    assert nah.detail == {"motiv": "pilz", "wahrscheinlichkeit": 0.9}
    # Das Motiv wählt nur bei Nahaufnahmen, eine Draufsicht zeigt Vegetation.
    assert wahl(capture_kind="TOPDOWN", subjects=pilz).slug == "gefaesspflanzen-de"
    unsicher = {"pflanze": 0.3, "bestaeuber": 0.1, "pilz": 0.5, "moos": 0.1}
    assert wahl(capture_kind="CLOSEUP", subjects=unsicher).reason == "standard"
    assert wahl(capture_kind="CLOSEUP").reason == "standard"
    projekt_ = wahl(capture_kind="CLOSEUP", subjects=pilz, project_list="moose-de")
    assert (projekt_.slug, projekt_.reason) == ("moose-de", "projekt")
    insekt = wahl(capture_kind="CLOSEUP", project_list="moose-de", detection_group="insekt")
    assert (insekt.slug, insekt.reason) == ("bestaeuber-de", "markierung")
    assert insekt.detail == {"markierungsgruppe": "insekt"}
    bluete = wahl(project_list="bestaeuber-de", detection_group="bluete")
    assert bluete.slug == "gefaesspflanzen-de"
    # Gruppen ohne Regel fallen auf Projekt und Standard zurück.
    assert wahl(project_list="moose-de", detection_group="person").reason == "projekt"
    fehlt = species_lists.decide(
        REGELN, {"gefaesspflanzen-de"}, capture_kind="CLOSEUP", subjects=pilz
    )
    assert (fehlt.slug, fehlt.reason) == ("gefaesspflanzen-de", "standard")
    assert fehlt.detail == {"nicht_geladen": "grosspilze-de", "statt": "bildzuordnung"}
    assert insekt.params() == {
        "candidate_list": "bestaeuber-de",
        "kandidatenliste": {"grund": "markierung", "markierungsgruppe": "insekt"},
    }


def test_artengruppen_sind_abgegrenzt_und_mitgeliefert() -> None:
    wurzel = Path(__file__).resolve().parents[2] / "daten" / "kandidaten"
    for gruppe in candidates.GROUPS.values():
        manifest, taxa = candidates.read(wurzel / gruppe.slug)
        assert manifest["group"] == gruppe.group
        assert len({t["canonical_name"] for t in taxa}) == len(taxa) == manifest["size"]
        assert manifest["size"] <= gruppe.size
        zahlen = [t["occurrences"] for t in taxa]
        assert zahlen == sorted(zahlen, reverse=True)
        if gruppe.group == candidates.DEFAULT_GROUP:
            continue
        schluessel = [r.key for r in gruppe.roots]
        assert manifest["query"]["params"]["taxon_key"] == schluessel
        assert [r["taxon_key"] for r in manifest["roots"]] == schluessel
        assert manifest["sources"][1]["license"] == "CC-BY-4.0"
        namen = {r.name for r in gruppe.roots}
        stufe = {"FAMILY": "family", "CLASS": "class", "PHYLUM": "phylum"}
        for taxon in taxa:
            assert {taxon[stufe[r.rank]] for r in gruppe.roots} & namen, taxon["canonical_name"]
    regeln = {s.candidate_list for s in REGELN.subjects.values()}
    assert regeln | set(REGELN.detection_groups.values()) <= {
        g.slug for g in candidates.GROUPS.values()
    }


async def test_liste_einer_gruppe_fragt_alle_wurzeltaxa_ab(tmp_path: Path) -> None:
    anfragen: list[httpx.Request] = []

    def antwort(request: httpx.Request) -> httpx.Response:
        anfragen.append(request)
        if request.url.path == "/v1/occurrence/search":
            counts = [{"name": "1340503", "count": 90}, {"name": "1898286", "count": 80}]
            return httpx.Response(200, json={"facets": [{"counts": counts}]})
        if request.url.path.endswith("/vernacularNames"):
            return httpx.Response(200, json={"results": []})
        key = int(request.url.path.split("/")[3])
        return httpx.Response(
            200,
            json={
                "key": key,
                "scientificName": f"Art {key}",
                "canonicalName": f"Art {key}",
                "kingdom": "Animalia",
                "family": "Apidae",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(antwort)) as http:
        manifest = await candidates.build(
            tmp_path, size=2, group="bestaeuber", http=http, now=datetime(2026, 12, 3, tzinfo=UTC)
        )
    facette = anfragen[0].url.params
    assert facette.get_list("taxon_key") == [
        str(r.key) for r in candidates.GROUPS["bestaeuber"].roots
    ]
    assert (manifest["id"], manifest["group"], manifest["size"]) == (
        "bestaeuber-de",
        "bestaeuber",
        2,
    )
    assert manifest["name"] == "Bestäuber Deutschland"
    assert "Syrphidae" in manifest["scope"]
    assert candidates.root_keys(manifest["query"]) == [
        r.key for r in candidates.GROUPS["bestaeuber"].roots
    ]


# --- Durchlauf mit dem Simulator ------------------------------------------------------


def _regeldatei(ziel: Path) -> Path:
    """Analysewege mit den Regeln der Auslieferung, die Listen zeigen auf die Testlisten."""
    daten = yaml.safe_load(pathways.default_path().read_text(encoding="utf-8"))
    listen = daten["species_lists"]
    listen["default"] = ERSATZ[listen["default"]]
    for motiv in listen["subjects"].values():
        motiv["candidate_list"] = ERSATZ.get(motiv["candidate_list"], motiv["candidate_list"])
    listen["detection_groups"] = {k: ERSATZ[v] for k, v in listen["detection_groups"].items()}
    datei = ziel / "analysewege.yaml"
    datei.write_text(yaml.safe_dump(daten, allow_unicode=True), encoding="utf-8")
    return datei


@pytest.fixture
async def gruppen(db: None, tmp_path: Path) -> AsyncIterator[Anlage]:
    daten = tmp_path / "daten"
    settings_ = einstellungen(
        DATA_DIR=str(daten),
        WORKER_TOKENS=hash_token(TOKEN),
        ANALYSIS_PATHWAYS_FILE=str(_regeldatei(tmp_path)),
    )
    app = baue_app(settings_)
    person = await konto("gruppen@example.org", [Role.CONTRIBUTOR, Role.REVIEWER, Role.MANAGER])
    eigenes = await projekt("Artengruppen", [person])
    kopf = await sitzung(app, person)
    for name in ("klein", "bestaeuber-klein", "pilze-klein"):
        ordner = tmp_path / name
        shutil.copytree(LISTEN / name, ordner)
        async with db_session.session_scope() as session:
            await candidates.load(session, ordner, daten)
    # Eine aktive Kalibrierung aus dem Prüfsatz der Gefäßpflanzen.
    async with db_session.session_scope() as session:
        await activate_calibration(
            session,
            model="feldblick-simulator",
            revision="sim-1",
            source="simulator",
            license="Apache-2.0",
            temperature=1.5,
            conformal_scores=list(np.linspace(0.4, 0.98, 120)),
            dataset={"pruefsatz": "pflanzen-de-2026"},
            reason="Test",
        )
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    yield Anlage(app, settings_, kopf, eigenes.id, transport)
    pathways.configure(einstellungen())


def _worker(anlage: Anlage) -> WorkerClient:
    faehigkeiten = Capabilities(
        worker_id="sim-gruppen",
        queues=["CPU", "GPU"],
        kinds=["capture_kind", "species"],
        device="cpu",
        code_version="t",
    )
    return WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)


async def _rechnen(anlage: Anlage, tmp_path: Path, art: str) -> None:
    """Rechnet einen wartenden Auftrag mit dem Simulator. Es wartet nur einer dieser Art."""
    async with db_session.session_scope() as db:
        offen = await db.scalars(
            select(Job.kind).where(Job.status == JobStatus.QUEUED, Job.queue != Queue.APP)
        )
        assert list(offen) == [art]
    simulator = Simulator("sim-gruppen", tmp_path)
    assert await run(_worker(anlage), simulator.analyse, tmp_path, wait_seconds=0, max_jobs=1)


async def _hochladen(anlage: Anlage, saat: int) -> str:
    puffer = io.BytesIO()
    _bild(1000, 800, saat=saat).save(puffer, "PNG")
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", ("nah.png", puffer.getvalue()))],
            headers=anlage.kopf,
        )
    assert antwort.status_code == 201, antwort.text
    return str(antwort.json()["results"][0]["photo_id"])


async def _artauftraege(foto_id: str) -> list[Job]:
    async with db_session.session_scope() as db:
        return list(
            await db.scalars(
                select(Job)
                .where(Job.photo_id == uuid.UUID(foto_id), Job.kind == "species")
                .order_by(Job.created_at)
            )
        )


@pytest.mark.db
async def test_listenwahl_aus_bildzuordnung_und_projekt(gruppen: Anlage, tmp_path: Path) -> None:
    foto_id = await _hochladen(gruppen, saat=51)
    async with db_session.session_scope() as db:
        await db.execute(
            text(
                "UPDATE job SET params = params || CAST(:p AS jsonb) "
                "WHERE photo_id = :f AND kind = 'capture_kind'"
            ),
            {"p": '{"sim_capture_kind": "CLOSEUP", "sim_motiv": "pilz"}', "f": uuid.UUID(foto_id)},
        )
    await _rechnen(gruppen, tmp_path, "capture_kind")
    (auftrag,) = await _artauftraege(foto_id)
    assert auftrag.params["candidate_list"] == "pilze-klein"
    assert auftrag.params["kandidatenliste"]["grund"] == "bildzuordnung"
    assert auftrag.params["kandidatenliste"]["motiv"] == "pilz"
    await _rechnen(gruppen, tmp_path, "species")
    async with client_fuer(gruppen.app) as client:
        foto = (await client.get(f"/api/v1/photos/{foto_id}", headers=gruppen.kopf)).json()
        assert max(foto["capture_kind_scores"]["motiv"].items(), key=lambda m: m[1])[0] == "pilz"
        (vorschlag,) = (
            await client.get(f"/api/v1/photos/{foto_id}/species", headers=gruppen.kopf)
        ).json()
        pilze = {t["canonical_name"] for t in candidates.read(LISTEN / "pilze-klein")[1]}
        assert vorschlag["top"]["canonical_name"] in pilze
        liste = vorschlag["candidate_list"]
        assert (liste["slug"], liste["group"], liste["reason"]) == (
            "pilze-klein",
            "pilze",
            "bildzuordnung",
        )
        # Die Kalibrierung stammt aus dem Prüfsatz der Gefäßpflanzen und gilt hier nicht.
        assert vorschlag["calibrated"] is False
        assert {"code": "nicht_kalibriert"} in vorschlag["hints"]

        # Ein Projekt legt die Liste fest. Sie gilt vor dem Motiv der Bildzuordnung.
        adresse = f"/api/v1/projects/{gruppen.projekt_id}"
        gesetzt = await client.patch(
            adresse, json={"candidate_list": "bestaeuber-klein"}, headers=gruppen.kopf
        )
        assert gesetzt.status_code == 200, gesetzt.text
        assert gesetzt.json()["project"]["candidate_list"] == "bestaeuber-klein"
        unbekannt = await client.patch(
            adresse, json={"candidate_list": "gibt-es-nicht"}, headers=gruppen.kopf
        )
        assert unbekannt.status_code == 422
        neu = await client.post(f"/api/v1/photos/{foto_id}/species", json={}, headers=gruppen.kopf)
        assert neu.json()["candidate_list"] == "bestaeuber-klein"
        frei = await client.patch(adresse, json={"candidate_list": None}, headers=gruppen.kopf)
        assert frei.json()["project"]["candidate_list"] is None
        wieder = await client.post(
            f"/api/v1/photos/{foto_id}/species", json={}, headers=gruppen.kopf
        )
        assert wieder.json()["candidate_list"] == "pilze-klein"
        # Ein frei gezogener Ausschnitt folgt nicht dem Motiv des ganzen Fotos.
        rahmen = {"x0": 10.0, "y0": 10.0, "x1": 300.0, "y1": 300.0}
        ausschnitt = await client.post(
            f"/api/v1/photos/{foto_id}/species", json={"region": rahmen}, headers=gruppen.kopf
        )
        assert ausschnitt.json()["candidate_list"] == "klein"
    grunde = [j.params["kandidatenliste"]["grund"] for j in await _artauftraege(foto_id)]
    assert grunde == ["bildzuordnung", "projekt", "bildzuordnung", "standard"]


@pytest.mark.db
async def test_insekt_auf_bluete_als_ausschnitt_mit_bestaeuberliste(
    gruppen: Anlage, tmp_path: Path
) -> None:
    foto_id = await _hochladen(gruppen, saat=52)
    async with db_session.session_scope() as db:
        insekt = Detection(
            photo_id=uuid.UUID(foto_id),
            kind=DetectionKind.FLOWER,
            label="insekt",
            object_set="blueten",
            group_name="insekt",
            score=0.8,
            probability=0.8,
            bbox=[600.0, 400.0, 630.0, 420.0],
            origin=Provenance.MODEL,
        )
        verworfen = Detection(
            photo_id=uuid.UUID(foto_id),
            kind=DetectionKind.FLOWER,
            label="insekt",
            object_set="blueten",
            group_name="insekt",
            bbox=[100.0, 100.0, 200.0, 200.0],
            origin=Provenance.MODEL,
            status=ResultStatus.REJECTED,
        )
        db.add_all([insekt, verworfen])
        await db.flush()
        insekt_id, verworfen_id = str(insekt.id), str(verworfen.id)
    async with client_fuer(gruppen.app) as client:
        # Die Markierung wählt die Bestäuber auch gegen die Liste des Projekts.
        await client.patch(
            f"/api/v1/projects/{gruppen.projekt_id}",
            json={"candidate_list": "pilze-klein"},
            headers=gruppen.kopf,
        )
        adresse = f"/api/v1/photos/{foto_id}/species"
        antwort = await client.post(adresse, json={"detection_id": insekt_id}, headers=gruppen.kopf)
        assert antwort.status_code == 202, antwort.text
        angefordert = antwort.json()
        assert angefordert["candidate_list"] == "bestaeuber-klein"
        # Rand von 10 Prozent, auf mindestens 32 Pixel erweitert.
        assert angefordert["region"] == {"x0": 597.0, "y0": 394.0, "x1": 633.0, "y1": 426.0}
        abgelehnt = await client.post(
            adresse, json={"detection_id": verworfen_id}, headers=gruppen.kopf
        )
        assert abgelehnt.status_code == 422
        fremd = await client.post(
            adresse, json={"detection_id": str(uuid.uuid4())}, headers=gruppen.kopf
        )
        assert fremd.status_code == 404
        beides = await client.post(
            adresse,
            json={"detection_id": insekt_id, "region": {"x0": 0, "y0": 0, "x1": 64, "y1": 64}},
            headers=gruppen.kopf,
        )
        assert beides.status_code == 422
    async with db_session.session_scope() as db:
        # Die Bildzuordnung bleibt liegen, der Auftrag der Markierung rechnet zuerst.
        await db.execute(text("DELETE FROM job WHERE kind = 'capture_kind'"))
    await _rechnen(gruppen, tmp_path, "species")
    async with client_fuer(gruppen.app) as client:
        (vorschlag,) = (await client.get(adresse, headers=gruppen.kopf)).json()
        listen = (await client.get("/api/v1/candidate-lists", headers=gruppen.kopf)).json()
    assert vorschlag["region"] == angefordert["region"]
    bestaeuber = {t["canonical_name"] for t in candidates.read(LISTEN / "bestaeuber-klein")[1]}
    assert vorschlag["top"]["canonical_name"] in bestaeuber
    liste = vorschlag["candidate_list"]
    assert (liste["slug"], liste["group"], liste["reason"]) == (
        "bestaeuber-klein",
        "bestaeuber",
        "markierung",
    )
    assert liste["detection"] == {
        "id": insekt_id,
        "gruppe": "insekt",
        "klasse": "insekt",
        "objektsatz": "blueten",
    }
    assert vorschlag["calibrated"] is False
    async with db_session.session_scope() as db:
        zeile = await db.scalar(select(SpeciesPrediction))
        assert zeile is not None
        assert zeile.params["kalibrierung"]["kalibriert"] is False
    nach_slug = {eintrag["slug"]: eintrag for eintrag in listen}
    assert nach_slug["bestaeuber-klein"]["detection_groups"] == ["insekt"]
    assert nach_slug["bestaeuber-klein"]["group"] == "bestaeuber"
    assert nach_slug["klein"]["default"] is True
    assert nach_slug["pilze-klein"]["subjects"] == ["pilz"]


def test_rahmen_einer_markierung_bleibt_im_bild() -> None:
    eck = detection_region([0.0, 0.0, 10.0, 8.0], 1000, 800)
    assert (eck.x0, eck.y0) == (0.0, 0.0)
    assert eck.x1 - eck.x0 >= MIN_REGION_PX
    assert eck.y1 - eck.y0 >= MIN_REGION_PX
    rand = detection_region([990.0, 790.0, 1000.0, 800.0], 1000, 800)
    assert (rand.x1, rand.y1) == (1000.0, 800.0)
    assert rand.x1 - rand.x0 >= MIN_REGION_PX
    assert rand.y1 - rand.y0 >= MIN_REGION_PX
    gross = detection_region([100.0, 100.0, 300.0, 200.0], 1000, 800)
    assert (gross.x0, gross.y0, gross.x1, gross.y1) == (80.0, 90.0, 320.0, 210.0)
