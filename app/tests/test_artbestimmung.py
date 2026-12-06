"""Artbestimmung: Kalibrierung, konforme Mengen, Rangstufen, Prüfliste und Durchlauf."""

from __future__ import annotations

import math
import shutil
from pathlib import Path

import httpx
import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import select, text

from analyse_simulator.worker import Simulator
from feldblick.analysis import species, uncertainty
from feldblick.analysis.species import (
    Calibration,
    Candidate,
    activate_calibration,
    coverage,
    evaluate,
    in_sample,
)
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import Job, Role, SpeciesPrediction
from feldblick.instance import ReviewThresholds
from feldblick.taxa import candidates as candidate_lists
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

from .bilder import _bild
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage

KLEIN = Path(__file__).parent / "daten" / "kandidaten" / "klein"
STANDARD = ReviewThresholds()
GELIEFERT = Path(__file__).resolve().parents[2] / species.SHIPPED_CALIBRATION


def _kandidat(key: int, genus: str, family: str = "Familie", protected: bool = False) -> Candidate:
    return Candidate(
        key, key, f"{genus} art{key}", f"{genus} art{key}", None, None, genus, family, protected
    )


# --- Kalibrierung und Mengen -------------------------------------------------------


@settings(max_examples=60, deadline=None)
@given(
    logits=st.lists(st.floats(-30, 30, allow_nan=False), min_size=2, max_size=25),
    temperature=st.floats(0.05, 20),
)
def test_kalibrierung_aendert_die_rangfolge_nicht(logits: list[float], temperature: float) -> None:
    werte = np.asarray(logits)
    kalibriert = uncertainty.softmax(werte, temperature)
    assert sum(kalibriert) == pytest.approx(1.0)
    # Für jedes Paar bleibt die Ordnung erhalten. Gleichstände sind erlaubt, weil sehr
    # kleine Unterschiede der Rohwerte in der Gleitkommarechnung verschwinden können.
    for i in range(len(werte)):
        for j in range(len(werte)):
            if werte[i] > werte[j]:
                assert kalibriert[i] >= kalibriert[j]
    staerker = np.argsort(-werte, kind="stable")[0]
    assert kalibriert[staerker] == kalibriert.max()


def test_temperatur_wird_wiedergefunden() -> None:
    rng = np.random.default_rng(1)
    wahr = 2.5
    logits = [rng.normal(0, 4, 15) for _ in range(3000)]
    labels = [int(rng.choice(15, p=uncertainty.softmax(z, wahr))) for z in logits]
    geschaetzt = uncertainty.fit_temperature(logits, labels)
    assert geschaetzt == pytest.approx(wahr, rel=0.1)
    assert uncertainty.negative_log_likelihood(logits, labels, geschaetzt) <= (
        uncertainty.negative_log_likelihood(logits, labels, 1.0)
    )


def test_menge_waechst_bei_flacher_verteilung() -> None:
    kandidaten = [_kandidat(i, f"G{i}") for i in range(10)]
    eindeutig = [9.0, 2.0, 1.5, 1.0, 0.8, 0.5, 0.3, 0.2, 0.1, 0.0]
    flach = [1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.65, 0.6, 0.55]
    kalibrierung = Calibration(1.0, tuple(np.linspace(0.3, 0.99, 200)), version=1)
    klar = evaluate(eindeutig, kandidaten, kalibrierung, STANDARD, job_id="a")
    unklar = evaluate(flach, kandidaten, kalibrierung, STANDARD, job_id="a")
    assert len(klar.prediction_set) == 1
    assert len(unklar.prediction_set) > 3
    assert set(klar.prediction_set) <= set(unklar.prediction_set) | {0}
    waermer = Calibration(4.0, kalibrierung.scores, version=1)
    breiter = evaluate(eindeutig, kandidaten, waermer, STANDARD, job_id="a")
    assert len(breiter.prediction_set) > len(klar.prediction_set)
    assert breiter.order == klar.order


def test_menge_folgt_dem_verfahren_der_kalibrierung() -> None:
    """LAC nimmt jede Art ab der Grenze auf, ältere Fassungen ohne Angabe rechnen nach APS."""
    kandidaten = [_kandidat(i, f"G{i}") for i in range(4)]
    # Wahrscheinlichkeiten 0,6, 0,3, 0,07 und 0,03 bei Temperatur 1.
    werte = [math.log(p) for p in (0.6, 0.3, 0.07, 0.03)]
    lac = Calibration(1.0, (0.5,) * 50, version=1, method="lac")
    aps = Calibration(1.0, (0.95,) * 50, version=1, method="aps")
    # LAC mit Schwelle 0,5 verlangt mindestens 0,5. APS nimmt jede Art, bis zu der die Summe
    # höchstens 0,95 ist, also 0,6 und 0,9.
    assert evaluate(werte, kandidaten, lac, STANDARD, job_id="a").prediction_set == [0]
    assert evaluate(werte, kandidaten, aps, STANDARD, job_id="a").prediction_set == [0, 1]


def test_rangstufe_gattung_und_familie() -> None:
    kandidaten = [
        _kandidat(1, "Ranunculus", "Ranunculaceae"),
        _kandidat(2, "Ranunculus", "Ranunculaceae"),
        _kandidat(3, "Ranunculus", "Ranunculaceae"),
        _kandidat(4, "Trifolium", "Fabaceae"),
    ]
    werte = [math.log(0.33), math.log(0.32), math.log(0.32), math.log(0.03)]
    ergebnis = evaluate(werte, kandidaten, Calibration(), STANDARD, job_id="b")
    assert ergebnis.top_probability < STANDARD.min_probability
    assert ergebnis.higher_rank == {"rank": "GENUS", "name": "Ranunculus", "probability": 0.97}
    familie = [
        _kandidat(1, "Ranunculus", "Ranunculaceae"),
        _kandidat(2, "Ficaria", "Ranunculaceae"),
        _kandidat(3, "Anemone", "Ranunculaceae"),
        _kandidat(4, "Trifolium", "Fabaceae"),
    ]
    ergebnis = evaluate(werte, familie, Calibration(), STANDARD, job_id="b")
    assert ergebnis.higher_rank is not None
    assert ergebnis.higher_rank["rank"] == "FAMILY"
    sicher = evaluate([5.0, 0.0, 0.0, 0.0], kandidaten, Calibration(), STANDARD, job_id="b")
    assert sicher.higher_rank is None


def test_regel_fuer_die_pruefliste() -> None:
    kandidaten = [_kandidat(i, f"G{i}") for i in range(6)]
    kalibrierung = Calibration(1.0, tuple(np.linspace(0.5, 0.95, 100)), version=1)
    ohne_stichprobe = ReviewThresholds(random_sample_rate=0)
    eindeutig = evaluate([8, 0, 0, 0, 0, 0], kandidaten, kalibrierung, ohne_stichprobe, job_id=1)
    assert eindeutig.reasons == []
    flach = evaluate([1, 1, 1, 1, 1, 1], kandidaten, kalibrierung, ohne_stichprobe, job_id=1)
    assert flach.reasons == ["menge_gross", "wahrscheinlichkeit_gering"]
    hinweis = evaluate(
        [8, 0, 0, 0, 0, 0],
        kandidaten,
        kalibrierung,
        ohne_stichprobe,
        job_id=1,
        prior_hints=[{"code": "ausserhalb_verbreitung"}],
    )
    assert hinweis.reasons == ["hinweis_vorwissen"]
    geschuetzt = [_kandidat(0, "G0", protected=True), *kandidaten[1:]]
    schutz = evaluate([8, 0, 0, 0, 0, 0], geschuetzt, kalibrierung, ohne_stichprobe, job_id=1)
    assert schutz.reasons == ["schutzhinweis"]
    assert schutz.review_priority > eindeutig.review_priority
    streng = ReviewThresholds(random_sample_rate=0, max_set_size=10, min_probability=0.1)
    assert evaluate([1] * 6, kandidaten, kalibrierung, streng, job_id=1).reasons == []
    gezogen = sum(in_sample(i, 0.05) for i in range(4000)) / 4000
    assert gezogen == pytest.approx(0.05, abs=0.015)
    assert in_sample("fest", 0.5) == in_sample("fest", 0.5)


@settings(max_examples=25, deadline=None)
@given(
    klassen=st.integers(3, 20),
    niveau=st.sampled_from([0.8, 0.85, 0.9, 0.95]),
    konzentration=st.floats(0.2, 3.0),
    rauschen=st.floats(0.0, 2.0),
    saat=st.integers(0, 2**31),
)
def test_konforme_mengen_halten_die_sollabdeckung(
    klassen: int, niveau: float, konzentration: float, rauschen: float, saat: int
) -> None:
    """Auf künstlichen Daten liegt die Abdeckung im Mittel mindestens beim Niveau,
    auch wenn das Modell die wahren Wahrscheinlichkeiten nur verrauscht kennt.

    Die Abdeckung schwankt mit dem Prüfteil und mit dem Kalibrierteil, aus dem die Schwelle
    stammt. Die Toleranz von vier Standardabweichungen berücksichtigt beide Anteile."""
    rng = np.random.default_rng(saat)

    def ziehen(anzahl: int) -> tuple[list[np.ndarray], list[int]]:
        wahr = rng.dirichlet([konzentration] * klassen, size=anzahl)
        labels = [int(rng.choice(klassen, p=p)) for p in wahr]
        modell = [np.log(p + 1e-9) + rng.normal(0, rauschen, klassen) for p in wahr]
        return [uncertainty.softmax(m) for m in modell], labels

    kal_p, kal_y = ziehen(2000)
    werte = [uncertainty.aps_score(p, y) for p, y in zip(kal_p, kal_y, strict=True)]
    schwelle = uncertainty.conformal_threshold(werte, niveau)
    test_p, test_y = ziehen(3000)
    mengen = [uncertainty.prediction_set(p, schwelle) for p in test_p]
    abdeckung = coverage(mengen, test_y)
    streuung = math.sqrt(niveau * (1 - niveau) * (1 / 2000 + 1 / 3000))
    assert abdeckung >= niveau - 4 * streuung - 0.01


def test_menge_ohne_kalibrierung_reicht_bis_zum_niveau() -> None:
    werte = np.array([0.5, 0.3, 0.15, 0.05])
    assert uncertainty.mass_set(werte, 0.9) == [0, 1, 2]
    assert uncertainty.mass_set(werte, 0.8) == [0, 1]
    assert uncertainty.mass_set(werte, 0.0) == [0]
    assert uncertainty.mass_set(werte, 1.0) == [0, 1, 2, 3]
    assert uncertainty.mass_set(np.array([0.97, 0.02, 0.01]), 0.9) == [0]


def test_schwelle_bei_zu_wenigen_werten() -> None:
    assert uncertainty.conformal_threshold([0.5] * 5, 0.9) == math.inf
    alle = uncertainty.prediction_set(np.asarray([0.5, 0.3, 0.2]), math.inf)
    assert alle == [0, 1, 2]
    assert uncertainty.aps_score(np.asarray([0.5, 0.3, 0.2]), -1) == math.inf
    assert uncertainty.aps_score(np.asarray([0.5, 0.3, 0.2]), 1) == pytest.approx(0.8)


# --- Durchlauf mit Simulator -------------------------------------------------------


@pytest.fixture
async def arten(db: None, tmp_path: Path) -> Anlage:
    daten = tmp_path / "daten"
    settings_ = einstellungen(DATA_DIR=str(daten), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings_)
    person = await konto("arten@example.org", [Role.CONTRIBUTOR, Role.REVIEWER])
    eigenes = await projekt("Arten", [person])
    kopf = await sitzung(app, person)
    ordner = tmp_path / "klein"
    shutil.copytree(KLEIN, ordner)
    async with db_session.session_scope() as session:
        await candidate_lists.load(session, ordner, daten)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings_, kopf, eigenes.id, transport)


def _gpu(anlage: Anlage) -> WorkerClient:
    faehigkeiten = Capabilities(
        worker_id="sim-arten", queues=["GPU"], kinds=["species"], device="cpu", code_version="t"
    )
    return WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)


async def _bestimmen(anlage: Anlage, tmp_path: Path, szenario: str = "normal") -> None:
    simulator = Simulator("sim-arten", tmp_path, scenario=szenario)
    assert await run(_gpu(anlage), simulator.analyse, tmp_path, wait_seconds=0, max_jobs=1) == 1


async def _foto_mit_auftrag(
    anlage: Anlage, region: dict[str, float] | None = None, saat: int = 5
) -> str:
    from io import BytesIO

    puffer = BytesIO()
    _bild(1000, 800, saat=saat).save(puffer, "PNG")
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", ("nah.png", puffer.getvalue()))],
            headers=anlage.kopf,
        )
        foto_id = str(antwort.json()["results"][0]["photo_id"])
        anfrage = await client.post(
            f"/api/v1/photos/{foto_id}/species",
            json={"region": region} if region else {},
            headers=anlage.kopf,
        )
        assert anfrage.status_code == 202, anfrage.text
    async with db_session.session_scope() as session:
        await session.execute(
            text(
                'UPDATE job SET params = params || \'{"candidate_list": "klein"}\' '
                "WHERE kind = 'species'"
            )
        )
    return foto_id


@pytest.mark.db
async def test_artbestimmung_ohne_kalibrierung_ist_gekennzeichnet(
    arten: Anlage, tmp_path: Path
) -> None:
    foto_id = await _foto_mit_auftrag(arten)
    await _bestimmen(arten, tmp_path)
    async with client_fuer(arten.app) as client:
        (vorschlag,) = (
            await client.get(f"/api/v1/photos/{foto_id}/species", headers=arten.kopf)
        ).json()
    assert vorschlag["calibrated"] is False
    assert vorschlag["temperature"] == 1.0
    assert {"code": "nicht_kalibriert"} in vorschlag["hints"]
    assert "nicht kalibriert" in vorschlag["set_sentence"]["de"]
    assert vorschlag["automatic"] is True
    assert len(vorschlag["candidates"]) == 20
    wahrscheinlichkeiten = [c["probability"] for c in vorschlag["candidates"]]
    assert wahrscheinlichkeiten == sorted(wahrscheinlichkeiten, reverse=True)
    assert sum(wahrscheinlichkeiten) == pytest.approx(1.0, abs=1e-4)
    assert vorschlag["top"]["name_de"]
    assert vorschlag["prediction_set"][0] == vorschlag["top"]
    assert vorschlag["explanation_path"] == "/hilfe/unsicherheit"


@pytest.mark.db
async def test_kalibrierte_artbestimmung_mit_ausschnitt(arten: Anlage, tmp_path: Path) -> None:
    async with db_session.session_scope() as session:
        eintrag = await activate_calibration(
            session,
            model="feldblick-simulator",
            revision="sim-1",
            source="simulator",
            license="Apache-2.0",
            temperature=2.0,
            conformal_scores=list(np.linspace(0.4, 0.98, 120)),
            dataset={"name": "kuenstlich", "teil": "CALIBRATION", "n": 120},
            reason="Test",
        )
        assert eintrag.config_version == 1
    async with db_session.session_scope() as session:
        zweite = await activate_calibration(
            session,
            model="feldblick-simulator",
            revision="sim-1",
            source="simulator",
            license="Apache-2.0",
            temperature=2.0,
            conformal_scores=list(np.linspace(0.4, 0.98, 120)),
            dataset={"name": "kuenstlich", "teil": "CALIBRATION", "n": 120},
            reason="Test",
        )
        assert zweite.config_version == 2
    ausschnitt = {"x0": 100.0, "y0": 100.0, "x1": 400.0, "y1": 350.0}
    foto_id = await _foto_mit_auftrag(arten, ausschnitt)
    await _bestimmen(arten, tmp_path)
    async with client_fuer(arten.app) as client:
        (vorschlag,) = (
            await client.get(f"/api/v1/photos/{foto_id}/species", headers=arten.kopf)
        ).json()
        zu_klein = await client.post(
            f"/api/v1/photos/{foto_id}/species",
            json={"region": {"x0": 0, "y0": 0, "x1": 10, "y1": 10}},
            headers=arten.kopf,
        )
        ausserhalb = await client.post(
            f"/api/v1/photos/{foto_id}/species",
            json={"region": {"x0": 900, "y0": 0, "x1": 1200, "y1": 300}},
            headers=arten.kopf,
        )
    assert (zu_klein.status_code, ausserhalb.status_code) == (422, 422)
    assert vorschlag["calibrated"] is True
    assert vorschlag["temperature"] == 2.0
    assert vorschlag["set_sentence"]["de"].startswith(
        "Mit 90 Prozent Abdeckung liegt die Art in dieser Menge. "
    )
    assert "keine Gewissheit" in vorschlag["set_sentence"]["de"]
    assert vorschlag["region"] == ausschnitt
    async with db_session.session_scope() as session:
        zeile = await session.scalar(select(SpeciesPrediction))
        assert zeile is not None
        assert zeile.params["kalibrierung"]["version"] == 2
        assert zeile.model == "feldblick-simulator"
        auftrag = await session.get(Job, zeile.job_id)
        assert auftrag is not None
        assert auftrag.params["region"] == ausschnitt


@pytest.mark.db
async def test_unsichere_bestimmung_landet_auf_der_pruefliste(
    arten: Anlage, tmp_path: Path
) -> None:
    async with db_session.session_scope() as session:
        await activate_calibration(
            session,
            model="feldblick-simulator",
            revision="sim-1",
            source="simulator",
            license="Apache-2.0",
            temperature=1.0,
            # Nach LAC kommt jede Art mit mindestens 1 minus Schwelle in die Menge. Werte nahe 1
            # ergeben bei einer unsicheren Bestimmung eine große Menge.
            conformal_scores=list(np.linspace(0.9, 0.999, 200)),
            dataset={"name": "kuenstlich"},
            reason="Test",
        )
    foto_id = await _foto_mit_auftrag(arten)
    await _bestimmen(arten, tmp_path, szenario="unsicher")
    async with client_fuer(arten.app) as client:
        (vorschlag,) = (
            await client.get(f"/api/v1/photos/{foto_id}/species", headers=arten.kopf)
        ).json()
    assert vorschlag["needs_review"] is True
    assert "wahrscheinlichkeit_gering" in vorschlag["review_reasons"]
    assert len(vorschlag["prediction_set"]) > 3
    assert "menge_gross" in vorschlag["review_reasons"]


@pytest.mark.db
async def test_neue_bestimmung_ersetzt_die_alte_als_aktuell(arten: Anlage, tmp_path: Path) -> None:
    foto_id = await _foto_mit_auftrag(arten)
    await _bestimmen(arten, tmp_path)
    async with client_fuer(arten.app) as client:
        await client.post(f"/api/v1/photos/{foto_id}/species", json={}, headers=arten.kopf)
        async with db_session.session_scope() as session:
            await session.execute(
                text(
                    'UPDATE job SET params = params || \'{"candidate_list": "klein"}\' '
                    "WHERE kind = 'species' AND status = 'QUEUED'"
                )
            )
        await _bestimmen(arten, tmp_path)
        aktuell = (await client.get(f"/api/v1/photos/{foto_id}/species", headers=arten.kopf)).json()
        alle = (
            await client.get(f"/api/v1/photos/{foto_id}/species?all=true", headers=arten.kopf)
        ).json()
    assert len(aktuell) == 1
    assert len(alle) == 2
    assert aktuell[0]["id"] == alle[0]["id"]


@pytest.mark.db
async def test_jedes_modell_rechnet_mit_seiner_eigenen_temperatur(
    arten: Anlage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BioCLIP 2 auf der CPU und BioCLIP 2.5 auf der GPU liefern Rohwerte. Die Anwendung
    teilt sie durch die Temperatur des Modells, das sie geliefert hat (E-290)."""
    datei = GELIEFERT
    geliefert = {m["name"]: m for m in species.shipped_calibrations(datei)}
    assert set(geliefert) == {"bioclip-2", "bioclip-2.5-vith14"}
    for eintrag in geliefert.values():
        angaben = eintrag["config"]["dataset"]
        assert angaben["pruefsatz"] == "pflanzen-de-2026"
        assert angaben["version"]
        assert angaben["lauf"]
        assert angaben["kalibrierteil"] > 0
        assert eintrag["config"]["schwellen"]["0.90"] > 0
    temperatur = {n: e["config"]["temperature"] for n, e in geliefert.items()}
    assert temperatur["bioclip-2"] != temperatur["bioclip-2.5-vith14"]

    async with db_session.session_scope() as session:
        assert sorted(await species.seed_calibrations(session, datei)) == sorted(geliefert)
    async with db_session.session_scope() as session:
        # Ein zweiter Start spielt nichts mehr ein.
        assert await species.seed_calibrations(session, datei) == []
        for name in geliefert:
            kalibrierung = await species.calibration_for(session, name, "gefaesspflanzen")
            assert kalibrierung.calibrated
            assert kalibrierung.temperature == temperatur[name]

    gesehen: dict[str, float] = {}
    for saat, name in enumerate(sorted(geliefert), start=11):
        monkeypatch.setattr("analyse_simulator.worker.MODEL_NAME", name)
        foto_id = await _foto_mit_auftrag(arten, saat=saat)
        await _bestimmen(arten, tmp_path)
        async with client_fuer(arten.app) as client:
            (vorschlag,) = (
                await client.get(f"/api/v1/photos/{foto_id}/species", headers=arten.kopf)
            ).json()
        assert vorschlag["calibrated"] is True
        gesehen[name] = vorschlag["temperature"]
    assert gesehen == pytest.approx(temperatur)

    # Eine neue Fassung für BioCLIP 2 lässt die Kalibrierung von BioCLIP 2.5 aktiv.
    async with db_session.session_scope() as session:
        await activate_calibration(
            session,
            model="bioclip-2",
            revision=geliefert["bioclip-2"]["revision"],
            source="imageomics/bioclip-2",
            license="MIT",
            temperature=0.9,
            conformal_scores=list(np.linspace(0.4, 0.98, 120)),
            dataset={"pruefsatz": "pflanzen-de-2026", "artengruppe": "gefaesspflanzen"},
            reason="Test",
        )
    async with db_session.session_scope() as session:
        neu = await species.calibration_for(session, "bioclip-2", "gefaesspflanzen")
        bleibt = await species.calibration_for(session, "bioclip-2.5-vith14", "gefaesspflanzen")
    assert (neu.temperature, neu.version) == (0.9, 2)
    assert (bleibt.temperature, bleibt.version) == (temperatur["bioclip-2.5-vith14"], 1)
