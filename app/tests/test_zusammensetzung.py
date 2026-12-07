"""Vegetationszusammensetzung: feste Matrizen gegen Handrechnung und Durchlauf bis zur Erhebung."""

from __future__ import annotations

import importlib.util
import math
import shutil
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from PIL import Image
from sqlalchemy import select, text

import feldblick
from analyse_simulator.worker import Simulator
from dienst_attrappen import GbifVorwissen
from feldblick import external
from feldblick import worker as app_worker
from feldblick.analysis import composition
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import (
    AuditEvent,
    CaptureKind,
    Photo,
    Plot,
    PlotOrigin,
    Role,
    SamplingDesign,
    SpeciesPrediction,
    Survey,
    SurveyMethod,
)
from feldblick.taxa import candidates as candidate_lists
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

from .bilder import _bild
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage

KLEIN = Path(__file__).parent / "daten" / "kandidaten" / "klein"

# --- Rechnung gegen Handrechnung ------------------------------------------------------

MATRIX = np.array([[0.5, 0.3, 0.2], [0.1, 0.6, 0.3], [0.0, 0.0, 1.0]])


def test_bray_curtis_von_hand() -> None:
    d = composition.bray_curtis(MATRIX)
    # |0,5-0,1| + |0,3-0,6| + |0,2-0,3| = 0,8, Summe beider Zeilen 2,0
    assert d[0, 1] == pytest.approx(0.4)
    # 0,5 + 0,3 + 0,8 = 1,6 geteilt durch 2,0
    assert d[0, 2] == pytest.approx(0.8)
    # 0,1 + 0,6 + 0,7 = 1,4 geteilt durch 2,0
    assert d[1, 2] == pytest.approx(0.7)
    assert np.allclose(d, d.T)
    assert np.allclose(np.diag(d), 0)
    leer = composition.bray_curtis(np.zeros((2, 3)))
    assert leer[0, 1] == 0


def test_hellinger_von_hand() -> None:
    h = composition.hellinger(np.array([[0.5, 0.3, 0.2], [2.0, 2.0, 0.0], [0.0, 0.0, 0.0]]))
    assert h[0] == pytest.approx([math.sqrt(0.5), math.sqrt(0.3), math.sqrt(0.2)])
    assert h[1] == pytest.approx([math.sqrt(0.5), math.sqrt(0.5), 0.0])
    assert h[2] == pytest.approx([0.0, 0.0, 0.0])


def test_pca_von_hand() -> None:
    # Die Punkte liegen auf der Diagonale. Erste Achse (1, 1)/√2, Werte ±√2 und 0.
    ergebnis = composition.pca(np.array([[1.0, 1.0], [-1.0, -1.0], [0.0, 0.0]]))
    assert ergebnis.loadings[0] == pytest.approx([1 / math.sqrt(2), 1 / math.sqrt(2)])
    assert ergebnis.scores[:, 0] == pytest.approx([math.sqrt(2), -math.sqrt(2), 0.0])
    assert ergebnis.explained == pytest.approx([1.0, 0.0])
    # Verschiebung ändert nichts, das Vorzeichen bleibt gleich.
    verschoben = composition.pca(np.array([[3.0, 2.0], [1.0, 0.0], [2.0, 1.0]]))
    assert verschoben.scores[:, 0] == pytest.approx([math.sqrt(2), -math.sqrt(2), 0.0])
    # Zwei Achsen mit Varianz 8/3 und 2/3, also Anteile 0,8 und 0,2.
    rechteck = composition.pca(np.array([[2.0, 0.0], [-2.0, 0.0], [0.0, 1.0], [0.0, -1.0]]))
    assert rechteck.explained == pytest.approx([0.8, 0.2])
    assert rechteck.loadings[0] == pytest.approx([1.0, 0.0])
    assert rechteck.scores[:, 1] == pytest.approx([0.0, 0.0, 1.0, -1.0])


def test_indizes_von_hand() -> None:
    werte = composition.indices([0.5, 0.3, 0.2])
    shannon = -(0.5 * math.log(0.5) + 0.3 * math.log(0.3) + 0.2 * math.log(0.2))
    assert werte["richness"] == 3
    assert werte["shannon"] == pytest.approx(shannon, abs=1e-6)
    assert werte["shannon"] == pytest.approx(1.029653, abs=1e-6)
    assert werte["simpson"] == pytest.approx(0.62)
    assert werte["evenness"] == pytest.approx(shannon / math.log(3), abs=1e-6)
    # Unnormierte Anteile ergeben dieselben Werte.
    assert composition.indices([0.25, 0.15, 0.1, 0.0]) == werte
    eins = composition.indices([0.7])
    assert eins == {"richness": 1, "shannon": 0.0, "simpson": 0.0, "evenness": None}
    assert composition.indices([])["shannon"] is None


def test_repraesentative_ausschnitte() -> None:
    karte = np.zeros((100, 100), dtype=np.int64)
    karte[:, 50:] = 1
    karte[10:20, 80:90] = 2
    karte[60:80, 60:66] = 3
    links = composition.representative_windows(karte, 0, 20)
    assert len(links) == 3
    assert all(f[2] <= 50 and f[4] == 1.0 for f in links)
    for i, a in enumerate(links):
        for b in links[i + 1 :]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
    rechts = composition.representative_windows(karte, 1, 20)
    assert all(f[0] >= 50 for f in rechts)
    # Ohne Mehrheit nur das beste Fenster ab einem Viertel Anteil.
    (klein,) = composition.representative_windows(karte, 2, 20)
    assert klein[4] == 0.25
    assert composition.representative_windows(karte, 3, 20) == [(50, 60, 70, 80, 0.3)]
    assert composition.representative_windows(karte, 7, 20) == []


def test_deckungsklassen() -> None:
    assert composition.counts_as_vegetation("graeser")
    assert composition.counts_as_vegetation("offener_boden")
    assert composition.counts_as_vegetation("taxon:12")
    assert not composition.counts_as_vegetation("schatten")
    assert not composition.counts_as_vegetation(composition.UNNAMED)


# --- Durchlauf mit Simulator --------------------------------------------------------


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    daten = tmp_path / "daten"
    settings_ = einstellungen(DATA_DIR=str(daten), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings_)
    person = await konto("zusammensetzung@example.org", [Role.CONTRIBUTOR, Role.REVIEWER])
    eigenes = await projekt("Zusammensetzung", [person])
    kopf = await sitzung(app, person)
    ordner = tmp_path / "klein"
    shutil.copytree(KLEIN, ordner)
    async with db_session.session_scope() as session:
        await candidate_lists.load(session, ordner, daten)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings_, kopf, eigenes.id, transport)


async def _simulieren(anlage: Anlage, tmp_path: Path, queue: str, kind: str) -> int:
    faehigkeiten = Capabilities(
        worker_id=f"sim-{kind}", queues=[queue], kinds=[kind], device="cpu", code_version="t"
    )
    client = WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)
    simulator = Simulator(f"sim-{kind}", tmp_path, scenario="normal")
    return await run(client, simulator.analyse, tmp_path, wait_seconds=0, idle_exit_seconds=0)


async def _app_aufgaben(anlage: Anlage) -> int:
    anzahl = 0
    while await app_worker.run_one(anlage.settings, "app-test"):
        anzahl += 1
    return anzahl


async def _erhebung(anlage: Anlage) -> tuple[uuid.UUID, list[tuple[str, str]]]:
    """Erhebung mit drei Probeflächen und je einer Draufsicht."""
    fotos = []
    async with client_fuer(anlage.app) as client:
        for saat in (21, 22, 23):
            puffer = BytesIO()
            _bild(640, 480, saat=saat).save(puffer, "PNG")
            antwort = await client.post(
                f"/api/v1/projects/{anlage.projekt_id}/photos",
                files=[("files", (f"draufsicht-{saat}.png", puffer.getvalue()))],
                headers=anlage.kopf,
            )
            fotos.append(str(antwort.json()["results"][0]["photo_id"]))
    flaechen = []
    async with db_session.session_scope() as session:
        erhebung = Survey(
            project_id=anlage.projekt_id,
            name="Grünland",
            method=SurveyMethod.QUADRAT,
            sampling_design=SamplingDesign.SYSTEMATIC,
        )
        session.add(erhebung)
        await session.flush()
        for nummer, foto_id in enumerate(fotos):
            x = 13 + nummer * 0.001
            flaeche = Plot(
                survey_id=erhebung.id,
                code=f"P{nummer + 1}",
                geom=f"SRID=4326;POLYGON(({x} 52,{x + 0.0001} 52,{x + 0.0001} 52.0001,"
                f"{x} 52.0001,{x} 52))",
                area_m2=1.0,
                origin=PlotOrigin.MANUAL,
            )
            session.add(flaeche)
            await session.flush()
            foto = await session.get(Photo, uuid.UUID(foto_id))
            assert foto is not None
            foto.plot_id = flaeche.id
            foto.survey_id = erhebung.id
            foto.capture_kind = CaptureKind.TOPDOWN
            flaechen.append((str(flaeche.id), foto_id))
        # Die Aufnahmeart steht fest, die Bildzuordnung soll nicht dazwischenkommen.
        await session.execute(text("DELETE FROM job WHERE kind = 'capture_kind'"))
        return erhebung.id, flaechen


async def _get(anlage: Anlage, pfad: str) -> Any:
    async with client_fuer(anlage.app) as client:
        antwort = await client.get(pfad, headers=anlage.kopf)
        assert antwort.status_code == 200, antwort.text
        return antwort.json()


async def _artbestimmungen(anlage: Anlage, tmp_path: Path) -> int:
    async with db_session.session_scope() as session:
        await session.execute(
            text(
                'UPDATE job SET params = params || \'{"candidate_list": "klein"}\' '
                "WHERE kind = 'species'"
            )
        )
    return await _simulieren(anlage, tmp_path, "GPU", "species")


@pytest.mark.db
async def test_von_der_draufsicht_bis_zur_matrix_der_erhebung(
    anlage: Anlage, tmp_path: Path
) -> None:
    erhebung_id, flaechen = await _erhebung(anlage)
    erstes_foto = flaechen[0][1]
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/photos/{erstes_foto}/structure",
            json={"quality": "vorschau", "clusters": 3},
            headers=anlage.kopf,
        )
        assert antwort.status_code == 202, antwort.text
    assert await _simulieren(anlage, tmp_path, "CPU", "structure") == 1
    (quelle,) = await _get(anlage, f"/api/v1/photos/{erstes_foto}/structure")
    assert quelle["shared_clusters"] is False
    assert len(quelle["clusters"]) == 3

    # Projektion und Cluster für die ganze Erhebung teilen, übrige Fotos neu analysieren.
    async with client_fuer(anlage.app) as client:
        geteilt = await client.post(
            f"/api/v1/structure/{quelle['id']}/projection",
            json={"apply_to_survey": True, "share_clusters": True},
            headers=anlage.kopf,
        )
        assert geteilt.status_code == 201, geteilt.text
        assert len(geteilt.json()["jobs"]) == 2
    assert await _simulieren(anlage, tmp_path, "CPU", "structure") == 2
    for _, foto_id in flaechen[1:]:
        (weitere,) = await _get(anlage, f"/api/v1/photos/{foto_id}/structure")
        assert weitere["shared_clusters"] is True
        assert [c["index"] for c in weitere["clusters"]] == [0, 1, 2]
        assert [c["color"] for c in weitere["clusters"]] == [c["color"] for c in quelle["clusters"]]

    # Ausschnitte je Cluster und Artbestimmung dafür.
    assert await _app_aufgaben(anlage) == 3
    ausschnitte = await _artbestimmungen(anlage, tmp_path)
    assert ausschnitte >= 3
    async with db_session.session_scope() as session:
        vorhersagen = list(
            await session.scalars(
                select(SpeciesPrediction).where(SpeciesPrediction.params.has_key("cluster"))
            )
        )
        assert len(vorhersagen) == ausschnitte
        assert not any(v.needs_review for v in vorhersagen)
        assert all(v.region is not None for v in vorhersagen)
    assert await _get(anlage, f"/api/v1/photos/{erstes_foto}/species") == []
    mit = await _get(anlage, f"/api/v1/photos/{erstes_foto}/species?clusters=true")
    assert mit
    (quelle,) = await _get(anlage, f"/api/v1/photos/{erstes_foto}/structure")
    vorgeschlagen = [c for c in quelle["clusters"] if c["suggestions"]]
    assert vorgeschlagen
    vorschlag = vorgeschlagen[0]["suggestions"][0]
    assert vorschlag["origin"] == "automatisch"
    assert vorschlag["calibrated"] is False
    assert 0 < vorschlag["probability"] <= 1
    assert vorschlag["crops"] >= 1
    assert "Vorschläge" in quelle["suggestion_note"]["de"]

    # Benennung durch Fachleute gilt für denselben Cluster in allen Bildern der Erhebung.
    taxon_id = int(vorschlag["taxon_id"])
    async with client_fuer(anlage.app) as client:
        for index, angabe in (
            (0, {"cover_class": "graeser"}),
            (1, {"taxon_id": taxon_id}),
            (2, {"cover_class": "schatten"}),
        ):
            antwort = await client.put(
                f"/api/v1/structure/{quelle['id']}/clusters/{index}",
                json=angabe,
                headers=anlage.kopf,
            )
            assert antwort.status_code == 200, antwort.text
            assert antwort.json()["applied_to"] == 3
        for falsch in ({"cover_class": "wiese"}, {"cover_class": "moos", "taxon_id": taxon_id}):
            antwort = await client.put(
                f"/api/v1/structure/{quelle['id']}/clusters/0", json=falsch, headers=anlage.kopf
            )
            assert antwort.status_code == 422
        fehlt = await client.put(
            f"/api/v1/structure/{quelle['id']}/clusters/9",
            json={"cover_class": "moos"},
            headers=anlage.kopf,
        )
        assert fehlt.status_code == 404
        # Nummern und Kennungen jenseits des Zahlenbereichs der Datenbank sind ungültig.
        index = await client.put(
            f"/api/v1/structure/{quelle['id']}/clusters/{2**31}",
            json={"cover_class": "moos"},
            headers=anlage.kopf,
        )
        assert (index.status_code, index.json()["error"]["fields"]) == (422, ["index"])
        taxon = await client.put(
            f"/api/v1/structure/{quelle['id']}/clusters/0",
            json={"taxon_id": 2**63},
            headers=anlage.kopf,
        )
        assert (taxon.status_code, taxon.json()["error"]["fields"]) == (422, ["taxon_id"])
    (zweites,) = await _get(anlage, f"/api/v1/photos/{flaechen[1][1]}/structure")
    assert zweites["clusters"][0]["label"] == "graeser"
    assert zweites["clusters"][1]["label_taxon_id"] == taxon_id

    klassen = await _get(anlage, "/api/v1/cover-classes")
    assert {
        "key": "graeser",
        "label": {"de": "Gräser", "en": "Grasses"},
        "vegetation": True,
    } in klassen

    # Zusammensetzung je Probefläche und Matrix der Erhebung.
    flaeche = await _get(anlage, f"/api/v1/plots/{flaechen[0][0]}/composition")
    anteile = {c["index"]: c["area_fraction"] for c in quelle["clusters"]}
    schluessel = f"taxon:{taxon_id}"
    assert flaeche["shares"] == {
        schluessel: pytest.approx(anteile[1], abs=1e-6),
        "graeser": pytest.approx(anteile[0], abs=1e-6),
    }
    assert flaeche["excluded"] == {"schatten": pytest.approx(anteile[2], abs=1e-6)}
    assert flaeche["indices"]["richness"] == 2
    assert "keine Artenvielfalt" in flaeche["index_note"]["de"]

    matrix = await _get(anlage, f"/api/v1/surveys/{erhebung_id}/composition")
    assert [k["key"] for k in matrix["classes"]] == [schluessel, "graeser"]
    assert matrix["classes"][0]["kind"] == "taxon"
    assert [p["code"] for p in matrix["plots"]] == ["P1", "P2", "P3"]
    werte = np.asarray(matrix["matrix"])
    assert werte.shape == (3, 2)
    assert all(werte[i].sum() > 0 for i in range(3))
    erwartet = composition.bray_curtis(werte)
    assert np.asarray(matrix["bray_curtis"]["dissimilarity"]) == pytest.approx(erwartet, abs=1e-6)
    assert np.asarray(matrix["bray_curtis"]["similarity"]) == pytest.approx(1 - erwartet, abs=1e-6)
    ordination = matrix["ordination"]
    assert ordination["method"] == "PCA auf Hellinger-transformierten Anteilen"
    assert sum(ordination["explained"]) == pytest.approx(1.0, abs=1e-6)
    assert [p["code"] for p in ordination["plots"]] == ["P1", "P2", "P3"]
    achsen = composition.pca(composition.hellinger(werte)).scores
    assert np.asarray([p["axes"] for p in ordination["plots"]]) == pytest.approx(achsen, abs=1e-5)
    for zeile, plot in zip(werte, matrix["plots"], strict=True):
        assert plot["indices"] == composition.indices(zeile)
    assert matrix["gamma"]["richness"] == 2

    async with db_session.session_scope() as session:
        aktionen = list(
            await session.scalars(
                select(AuditEvent.action).where(AuditEvent.action == "cluster.benennen")
            )
        )
        assert len(aktionen) == 3


@pytest.mark.db
async def test_manuelle_neuanalyse_legt_neue_zusammensetzung_an(
    anlage: Anlage, tmp_path: Path
) -> None:
    _, flaechen = await _erhebung(anlage)
    foto_id = flaechen[0][1]
    async with client_fuer(anlage.app) as client:
        for _ in range(2):
            antwort = await client.post(
                f"/api/v1/photos/{foto_id}/structure",
                json={"quality": "vorschau", "clusters": 3},
                headers=anlage.kopf,
            )
            assert antwort.status_code == 202
            assert await _simulieren(anlage, tmp_path, "CPU", "structure") == 1
    async with db_session.session_scope() as session:
        anzahl = await session.scalar(text("SELECT count(*) FROM job WHERE kind = 'composition'"))
    assert anzahl == 2


# --- Ausschnitte je Cluster und Vorwissen ---------------------------------------------

AUSSCHNITT_OHNE_VORWISSEN = {"status": "aus", "grund": "clusterausschnitt"}


async def _strukturanalyse(anlage: Anlage, tmp_path: Path, foto_id: str) -> None:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/photos/{foto_id}/structure",
            json={"quality": "vorschau", "clusters": 3},
            headers=anlage.kopf,
        )
        assert antwort.status_code == 202, antwort.text
    assert await _simulieren(anlage, tmp_path, "CPU", "structure") == 1


async def _ausschnitte(foto_id: str) -> list[SpeciesPrediction]:
    async with db_session.session_scope() as session:
        return list(
            await session.scalars(
                select(SpeciesPrediction)
                .where(
                    SpeciesPrediction.photo_id == uuid.UUID(foto_id),
                    SpeciesPrediction.current,
                    SpeciesPrediction.params.has_key("cluster"),
                )
                .order_by(SpeciesPrediction.id)
            )
        )


async def _vorschlaege(anlage: Anlage, foto_id: str) -> dict[int, Any]:
    (ergebnis,) = await _get(anlage, f"/api/v1/photos/{foto_id}/structure")
    return {c["index"]: c["suggestions"] for c in ergebnis["clusters"]}


async def _projektleitung(anlage: Anlage) -> dict[str, str]:
    leitung = await konto("leitung-zusammensetzung@example.org", [Role.MANAGER])
    async with db_session.session_scope() as session:
        await session.execute(
            text("INSERT INTO project_member (project_id, account_id) VALUES (:p, :a)"),
            {"p": anlage.projekt_id, "a": leitung.id},
        )
    return await sitzung(anlage.app, leitung)


@pytest.mark.db
async def test_vorwissen_des_projekts_wirkt_nicht_auf_ausschnitte_der_cluster(
    anlage: Anlage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Karte, Prüfliste und Vorschläge bleiben gleich, wenn die Projektleitung das Vorwissen
    aus- und wieder einschaltet."""
    erhebung_id, flaechen = await _erhebung(anlage)
    foto_id = flaechen[0][1]
    async with db_session.session_scope() as session:
        await session.execute(
            text(
                "UPDATE photo SET location = ST_SetSRID(ST_MakePoint(13.38765, 52.51234), 4326),"
                " captured_at = '2026-07-15T10:00:00+02:00' WHERE id = CAST(:id AS uuid)"
            ),
            {"id": foto_id},
        )
    await _strukturanalyse(anlage, tmp_path, foto_id)
    assert await _app_aufgaben(anlage) == 1
    assert await _artbestimmungen(anlage, tmp_path) >= 3
    vorher = await _ausschnitte(foto_id)
    assert vorher
    assert all(v.params["vorwissen"] == AUSSCHNITT_OHNE_VORWISSEN for v in vorher)
    vorschlaege = await _vorschlaege(anlage, foto_id)

    dienst = GbifVorwissen()
    schluessel = {int(c["taxon_key"]) for v in vorher for c in v.candidates}
    dienst.nah = {k: 100 for k in schluessel}
    dienst.land = dict.fromkeys(schluessel, 1000)
    monkeypatch.setattr(external, "TRANSPORT", dienst.transport())
    kopf = await _projektleitung(anlage)
    for eingeschaltet in (False, True):
        async with client_fuer(anlage.app) as client:
            antwort = await client.patch(
                f"/api/v1/projects/{anlage.projekt_id}",
                json={"prior_enabled": eingeschaltet},
                headers=kopf,
            )
            assert antwort.status_code == 200, antwort.text
            assert antwort.json()["job_id"]
        assert await _app_aufgaben(anlage) == 1

    nachher = await _ausschnitte(foto_id)
    assert [v.id for v in nachher] == [v.id for v in vorher]
    for alt, neu in zip(vorher, nachher, strict=True):
        assert neu.params["vorwissen"] == AUSSCHNITT_OHNE_VORWISSEN
        assert neu.prior_used is False
        assert neu.needs_review is False
        assert neu.review_reasons == []
        assert neu.candidates == alt.candidates
    assert await _vorschlaege(anlage, foto_id) == vorschlaege
    karte = await _get(anlage, f"/api/v1/surveys/{erhebung_id}/map")
    assert [f["properties"]["uncertain"] for f in karte["photos"]["features"]] == [False]
    pruefliste = await _get(anlage, f"/api/v1/projects/{anlage.projekt_id}/review/species")
    assert pruefliste["items"] == []


@pytest.mark.db
async def test_cluster_mit_gleichem_ausschnitt_behalten_beide_bestimmungen(
    anlage: Anlage, tmp_path: Path
) -> None:
    """Haben zwei Cluster in denselben Quadraten je die Hälfte, bleiben beide Bestimmungen
    aktuell, und jeder Cluster rechnet seine Vorschläge über alle seine Ausschnitte."""
    _, flaechen = await _erhebung(anlage)
    foto_id = flaechen[0][1]
    await _strukturanalyse(anlage, tmp_path, foto_id)
    async with db_session.session_scope() as session:
        ergebnis = await composition.current_structure(session, uuid.UUID(foto_id))
        assert ergebnis is not None
        pfad = composition.cluster_map_path(anlage.settings, ergebnis)
        assert pfad is not None
    # Feines Mosaik aus zwei Clustern. Jedes Quadrat zeigt beide zu gleichen Teilen.
    mosaik = (np.indices((40, 60)).sum(0) % 2).astype(np.uint8)
    karte = Image.frombytes("P", (60, 40), mosaik.tobytes())
    karte.putpalette([0, 0, 0, 255, 255, 255])
    karte.save(pfad)
    assert composition.representative_windows(
        mosaik.astype(np.int64), 0, 6
    ) == composition.representative_windows(mosaik.astype(np.int64), 1, 6)

    assert await _app_aufgaben(anlage) == 1
    assert await _artbestimmungen(anlage, tmp_path) == 6
    ausschnitte = await _ausschnitte(foto_id)
    assert len(ausschnitte) == 6
    je_cluster: dict[int, list[Any]] = {}
    for vorhersage in ausschnitte:
        je_cluster.setdefault(vorhersage.params["cluster"]["index"], []).append(vorhersage.region)
    assert sorted(je_cluster) == [0, 1]
    assert sorted(map(str, je_cluster[0])) == sorted(map(str, je_cluster[1]))
    vorschlaege = await _vorschlaege(anlage, foto_id)
    for index in (0, 1):
        assert {v["crops"] for v in vorschlaege[index]} == {3}


@pytest.mark.db
async def test_ausschnitte_frueherer_strukturergebnisse_gelten_nicht_mehr(
    anlage: Anlage, tmp_path: Path
) -> None:
    _, flaechen = await _erhebung(anlage)
    foto_id = flaechen[0][1]
    for _ in range(2):
        await _strukturanalyse(anlage, tmp_path, foto_id)
        assert await _app_aufgaben(anlage) == 1
        assert await _artbestimmungen(anlage, tmp_path) >= 3
    async with db_session.session_scope() as session:
        ergebnis = await composition.current_structure(session, uuid.UUID(foto_id))
        assert ergebnis is not None
    ausschnitte = await _ausschnitte(foto_id)
    assert ausschnitte
    assert {v.params["cluster"]["result_id"] for v in ausschnitte} == {str(ergebnis.id)}


@pytest.mark.db
async def test_aktualisierung_setzt_ausschnitte_mit_vorwissen_zurueck(
    anlage: Anlage, tmp_path: Path
) -> None:
    """Bestimmungen von Ausschnitten, die mit Vorwissen gerechnet wurden, gelten nach der
    Aktualisierung wieder aus dem Bild allein, und die Vorschläge des Clusters stimmen."""
    _, flaechen = await _erhebung(anlage)
    foto_id = flaechen[0][1]
    await _strukturanalyse(anlage, tmp_path, foto_id)
    assert await _app_aufgaben(anlage) == 1
    assert await _artbestimmungen(anlage, tmp_path) >= 3
    (erster, *_) = vorher = await _ausschnitte(foto_id)
    vorschlaege = await _vorschlaege(anlage, foto_id)
    async with db_session.session_scope() as session:
        vorhersage = await session.get(SpeciesPrediction, erster.id)
        assert vorhersage is not None
        umgestellt = [
            {**c, "probability": 1.0 / (rang + 2), "prior": 0.5}
            for rang, c in enumerate(reversed(vorhersage.candidates))
        ]
        vorhersage.candidates = umgestellt
        vorhersage.params = {
            **vorhersage.params,
            "vorwissen": {"status": "angewandt", "stufe": "umkreis"},
        }
        vorhersage.prior_used = True
        vorhersage.prior_weight = 0.5
        vorhersage.needs_review = True
        vorhersage.review_reasons = ["wahrscheinlichkeit_gering"]
        cluster = vorhersage.params["cluster"]
        await composition.update_suggestions(session, cluster["result_id"], cluster["index"])
    assert await _vorschlaege(anlage, foto_id) != vorschlaege

    migration = _migration("0010_clusterausschnitte_ohne_vorwissen")
    async with db_session.engine().begin() as conn:
        assert await conn.run_sync(migration.requeue) == 1
    assert await _app_aufgaben(anlage) == 1
    nachher = await _ausschnitte(foto_id)
    for alt, neu in zip(vorher, nachher, strict=True):
        assert neu.params["vorwissen"] == AUSSCHNITT_OHNE_VORWISSEN
        assert neu.prior_used is False
        assert neu.needs_review is False
        assert neu.review_reasons == []
        assert neu.candidates == alt.candidates
    assert await _vorschlaege(anlage, foto_id) == vorschlaege
    async with db_session.engine().begin() as conn:
        assert await conn.run_sync(migration.requeue) == 0


def _migration(name: str) -> Any:
    pfad = Path(feldblick.__file__).parent / "migrations" / "versions" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"migration_{name}", pfad)
    assert spec is not None
    assert spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul
