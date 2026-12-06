"""Vorwissen aus Standort und Jahreszeit gegen die GBIF-Attrappe und aufgezeichnete Antworten."""

from __future__ import annotations

import json
import math
import uuid
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from sqlalchemy import func, select, text

from dienst_attrappen import GbifVorwissen
from feldblick import external, worker
from feldblick.analysis import prior
from feldblick.analysis.species import Calibration, Candidate, PriorInput, evaluate
from feldblick.db import session as db_session
from feldblick.db.models import (
    AuditEvent,
    Evidence,
    ExternalCache,
    Job,
    JobStatus,
    SpeciesPrediction,
)
from feldblick.external import gbif
from feldblick.external.gbif import Cell, facet_counts, state_gid
from feldblick.instance import ReviewThresholds

from .hilfen import client_fuer, einstellungen
from .test_artbestimmung import _bestimmen, _foto_mit_auftrag, arten
from .worker_hilfen import Anlage

__all__ = ["arten"]

DATEN = Path(__file__).parent / "daten" / "gbif"
GENAU = (52.51234, 13.38765)
ZELLE = "52.525000,13.375000"


def _json(name: str) -> Any:
    return json.loads((DATEN / name).read_text(encoding="utf-8"))


# --- Bausteine ohne Datenbank ------------------------------------------------------


def test_zellmitte_verallgemeinert_die_koordinate() -> None:
    zelle = Cell.around(*GENAU, 0.05)
    assert zelle.label() == ZELLE
    assert Cell.around(52.5, 13.35, 0.05).label() == "52.525000,13.375000"
    assert Cell.around(-0.01, -0.01, 0.05).label() == "-0.025000,-0.025000"
    grob = Cell.around(*GENAU, 0.1)
    assert grob.label() == "52.550000,13.350000"
    for lat, lon in [(47.3, 5.9), (55.05, 15.04), (50.123456, 8.654321)]:
        z = Cell.around(lat, lon, 0.05)
        assert abs(z.lat - lat) <= 0.025 + 1e-9
        assert abs(z.lon - lon) <= 0.025 + 1e-9


def test_aufgezeichnete_antworten_werden_gelesen() -> None:
    zaehlung = facet_counts(_json("umkreis-10km.json"))
    assert zaehlung[5376075] == 1863
    assert state_gid(_json("geokodierung.json")) == ("DEU.3_1", "Berlin")
    monate = {int(k): v for k, v in facet_counts(_json("monate-5376075.json")).items()}
    assert prior.month_hint(5376075, 4, monate) is None
    hinweis = prior.month_hint(5376075, 12, monate)
    assert hinweis is not None
    assert hinweis["code"] == "ausserhalb_beobachtungsmonate"
    assert hinweis["anteil"] < prior.MONTH_MIN_SHARE
    assert prior.month_hint(1, 12, {12: 0, 5: 10}) is None, "zu wenige Beobachtungen"


def test_widerspruechlicher_weiter_umkreis_gilt_als_fehlend() -> None:
    nah = prior.Counts({1: 8, 2: 13}, 21)
    assert prior.consistent_far(nah, prior.Counts({}, 0)) is None
    assert prior.consistent_far(nah, prior.Counts({1: 10}, 10)) is None
    weit = prior.Counts({1: 40, 2: 13, 3: 2}, 55)
    assert prior.consistent_far(nah, weit) is weit
    assert prior.consistent_far(None, prior.Counts({}, 0)) == prior.Counts({}, 0)


def test_fundpunkte_nur_mit_offener_lizenz() -> None:
    by = "http://creativecommons.org/licenses/by/4.0/legalcode"
    nc = "http://creativecommons.org/licenses/by-nc/4.0/legalcode"
    antwort = {
        "count": 3,
        "results": [
            {
                "speciesKey": 7,
                "decimalLatitude": 52.123456,
                "decimalLongitude": 11.4,
                "year": 2024,
                "license": by,
                "datasetKey": "a",
            },
            {
                "speciesKey": 7,
                "decimalLatitude": 52.2,
                "decimalLongitude": 11.5,
                "year": 2025,
                "license": nc,
                "datasetKey": "b",
            },
            {
                "speciesKey": 8,
                "decimalLatitude": 52.3,
                "decimalLongitude": 11.6,
                "year": 2025,
                "license": by,
                "datasetKey": "c",
            },
        ],
    }
    gesamt, punkte, datensaetze = gbif.occurrence_points(antwort, 7)
    assert gesamt == 3
    assert punkte == [[52.1235, 11.4, 2024]]
    assert datensaetze == ["a"]


def test_glaettung_mit_rueckgriff() -> None:
    keys = [1, 2, 3]
    land = prior.Counts({1: 900, 2: 90, 3: 10}, 1000)
    nur_land = prior.smooth(keys, land, 3, [], prior.PSEUDO_COUNT)
    assert sum(nur_land) == pytest.approx(1.0)
    assert nur_land[0] > nur_land[1] > nur_land[2]
    umkreis = prior.Counts({3: 5000}, 5000)
    mit_umkreis = prior.smooth(keys, land, 3, [umkreis], prior.PSEUDO_COUNT)
    assert mit_umkreis[2] > 0.95, "viele Nachweise im Umkreis überwiegen"
    duenn = prior.Counts({3: 2}, 2)
    wenig = prior.smooth(keys, land, 3, [duenn], prior.PSEUDO_COUNT)
    assert wenig[0] > wenig[2], "wenige Nachweise im Umkreis verschieben kaum"
    leer = prior.smooth(keys, prior.Counts({}, 0), 0, [], prior.PSEUDO_COUNT)
    assert leer == pytest.approx([1 / 3] * 3)


def _kandidaten(n: int) -> list[Candidate]:
    return [
        Candidate(None, k, f"Art {k}", f"Art {k}", None, None, f"G{k}", "F", False)
        for k in range(n)
    ]


def test_verknuepfung_als_gewichtete_summe_der_logarithmen() -> None:
    werte = [3.0, 2.0, 1.0, 0.0]
    kandidaten = _kandidaten(4)
    schwellen = ReviewThresholds(random_sample_rate=0)
    ohne = evaluate(werte, kandidaten, Calibration(), schwellen, job_id="a")
    vorwissen = [0.01, 0.01, 0.97, 0.01]
    null = PriorInput(tuple(math.log(v) for v in vorwissen), weight=0.0)
    gleich = evaluate(werte, kandidaten, Calibration(), schwellen, job_id="a", prior=null)
    assert gleich.probabilities == pytest.approx(ohne.probabilities, abs=1e-6)
    stark = PriorInput(tuple(math.log(v) for v in vorwissen), weight=1.0)
    mit = evaluate(werte, kandidaten, Calibration(), schwellen, job_id="a", prior=stark)
    erwartet = np.asarray(ohne.probabilities) * np.asarray(vorwissen)
    erwartet /= erwartet.sum()
    assert mit.probabilities == pytest.approx(list(erwartet), abs=1e-5)
    assert mit.top == 2
    assert mit.calibrated is False


def test_hinweise_erhoehen_die_pruefprioritaet() -> None:
    werte = [5.0, 0.0, 0.0]
    kandidaten = _kandidaten(3)
    schwellen = ReviewThresholds(random_sample_rate=0)
    ohne = evaluate(werte, kandidaten, Calibration(), schwellen, job_id="b")
    hinweise = [
        {"code": "kein_nachweis_50km", "taxon_key": 0},
        {"code": "ausserhalb_beobachtungsmonate", "taxon_key": 0},
    ]
    mit = evaluate(werte, kandidaten, Calibration(), schwellen, job_id="b", prior_hints=hinweise)
    assert "hinweis_vorwissen" in mit.reasons
    assert mit.review_priority == pytest.approx(ohne.review_priority + 0.5)
    fremd = [{"code": "kein_nachweis_50km", "taxon_key": 2}]
    andere = evaluate(werte, kandidaten, Calibration(), schwellen, job_id="b", prior_hints=fremd)
    assert andere.review_priority == pytest.approx(ohne.review_priority)


# --- Durchlauf mit Simulator und Attrappe -----------------------------------------


@pytest.fixture
def attrappe() -> Iterator[GbifVorwissen]:
    dienst = GbifVorwissen()
    vorher = external.TRANSPORT
    external.TRANSPORT = dienst.transport()
    yield dienst
    external.TRANSPORT = vorher


async def _verorten(foto_id: str, aufnahme: str = "2026-07-15T10:00:00+02:00") -> None:
    zeit = datetime.fromisoformat(aufnahme)
    async with db_session.session_scope() as session:
        await session.execute(
            text(
                "UPDATE photo SET location = ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), "
                "captured_at = :zeit WHERE id = CAST(:id AS uuid)"
            ),
            {"lat": GENAU[0], "lon": GENAU[1], "zeit": zeit, "id": foto_id},
        )


async def _vorschlag(foto_id: str) -> SpeciesPrediction:
    async with db_session.session_scope() as session:
        row = await session.scalar(
            select(SpeciesPrediction).where(
                SpeciesPrediction.photo_id == uuid.UUID(foto_id), SpeciesPrediction.current
            )
        )
        assert row is not None
        return row


async def _app_worker(anlage: Anlage, **abweichungen: str) -> int:
    settings = einstellungen(**abweichungen) if abweichungen else anlage.settings
    erledigt = 0
    while await worker.run_one(settings, "app-test"):
        erledigt += 1
    return erledigt


async def _api(anlage: Anlage, foto_id: str) -> dict[str, Any]:
    async with client_fuer(anlage.app) as client:
        (vorschlag,) = (
            await client.get(f"/api/v1/photos/{foto_id}/species", headers=anlage.kopf)
        ).json()
    return dict(vorschlag)


async def _vorbereiten(anlage: Anlage, tmp_path: Path) -> tuple[str, list[int]]:
    foto_id = await _foto_mit_auftrag(anlage)
    await _verorten(foto_id)
    await _bestimmen(anlage, tmp_path)
    vorschlag = await _vorschlag(foto_id)
    assert vorschlag.params["vorwissen"] == {"status": "ausstehend"}
    return foto_id, [int(c["taxon_key"]) for c in vorschlag.candidates_without_prior]


@pytest.mark.db
async def test_vorwissen_mit_hinweisen_belegen_und_zellmitte(
    arten: Anlage, tmp_path: Path, attrappe: GbifVorwissen
) -> None:
    foto_id, schluessel = await _vorbereiten(arten, tmp_path)
    erster = schluessel[0]
    attrappe.nah = {k: 100 for k in schluessel if k != erster}
    attrappe.land = dict.fromkeys(schluessel, 1000)
    # Die Antwort für 50 km fehlt auch für eine Art mit Meldungen im engen Umkreis. Für sie darf
    # kein Hinweis entstehen, denn der weite Umkreis enthält den engen.
    attrappe.weit = {k: 300 for k in schluessel if k not in (erster, schluessel[1])}
    attrappe.monate = {erster: {4: 500, 5: 400, 6: 100, 7: 1}}
    assert await _app_worker(arten) == 1

    for anfrage in attrappe.anfragen:
        adresse = str(anfrage.url)
        assert "52.51234" not in adresse
        assert "13.38765" not in adresse
        assert anfrage.url.host == "api.gbif.org"
    assert set(attrappe.koordinaten()) == {ZELLE}

    info = await _api(arten, foto_id)
    assert info["prior"]["used"] is True
    assert info["prior"]["status"] == "angewandt"
    assert info["prior"]["level"] == "umkreis"
    assert info["prior"]["weight_source"] == "voreinstellung"
    assert info["prior"]["cell"] == {"lat": 52.525, "lon": 13.375, "groesse_grad": 0.05}
    assert info["prior"]["state"] == "Berlin"
    assert info["prior"]["month"] == 7
    jahre = info["prior"]["years"]
    assert jahre[1] - jahre[0] == 24
    assert info["top"]["taxon_key"] == erster, "Vorwissen kippt den klaren Vorschlag nicht"
    codes = {(h["code"], h.get("taxon_key")) for h in info["hints"]}
    assert ("kein_nachweis_50km", erster) in codes
    assert all(
        attrappe.nah.get(int(h["taxon_key"]), 0) == 0
        for h in info["hints"]
        if h["code"] == "kein_nachweis_50km"
    )
    assert ("ausserhalb_beobachtungsmonate", erster) in codes
    assert ("vorwissen_nicht_kalibriert", None) in codes
    assert "hinweis_vorwissen" in info["review_reasons"]
    assert info["needs_review"] is True
    assert set(info["top"]["hinweise"]) == {"kein_nachweis_50km", "ausserhalb_beobachtungsmonate"}
    assert info["without_prior"]["top"]["taxon_key"] == erster
    assert "hinweis_vorwissen" not in info["without_prior"]["review_reasons"]

    async with db_session.session_scope() as session:
        belege = list(
            await session.scalars(select(Evidence).where(Evidence.photo_id == uuid.UUID(foto_id)))
        )
        vorschlag = await session.scalar(
            select(SpeciesPrediction).where(SpeciesPrediction.photo_id == uuid.UUID(foto_id))
        )
        assert vorschlag is not None
        prioritaet = vorschlag.review_priority
    assert {str(b.id) for b in belege} >= set(info["prior"]["evidence"])
    assert len(info["prior"]["evidence"]) == 3
    for beleg in belege:
        assert beleg.url is not None
        assert beleg.url.startswith("https://api.gbif.org/v1/")
        assert beleg.citation.startswith("GBIF.org (")
        assert beleg.source == "GBIF"
        assert len(beleg.sha256) == 64
    assert prioritaet >= 0.5


@pytest.mark.db
async def test_vorwissen_verschiebt_den_vorschlag_und_zeigt_beide_ergebnisse(
    arten: Anlage, tmp_path: Path, attrappe: GbifVorwissen
) -> None:
    foto_id, schluessel = await _vorbereiten(arten, tmp_path)
    erster, zweiter = schluessel[0], schluessel[1]
    attrappe.nah = {zweiter: 200000} | {k: 1 for k in schluessel if k != zweiter}
    attrappe.land = {zweiter: 500000}
    await _app_worker(arten)
    info = await _api(arten, foto_id)
    assert info["top"]["taxon_key"] == zweiter
    assert info["without_prior"]["top"]["taxon_key"] == erster
    assert info["top"]["prior"] > 0.9
    assert sum(c["probability"] for c in info["candidates"]) == pytest.approx(1.0, abs=1e-4)
    ohne = [c["taxon_key"] for c in info["without_prior"]["candidates"]]
    assert ohne == schluessel
    # Verdrängt das Vorwissen den ersten Kandidaten des Bildes, geht das Foto in die Prüfung.
    verdraengt = [h for h in info["hints"] if h["code"] == "vorwissen_verdraengt_bild"]
    assert verdraengt == [
        {"code": "vorwissen_verdraengt_bild", "taxon_key": zweiter, "bild_taxon_key": erster}
    ]
    assert "hinweis_vorwissen" in info["review_reasons"]
    assert info["needs_review"] is True


@pytest.mark.db
async def test_fundmeldungen_der_wahrscheinlichsten_arten_fuer_die_minikarte(
    arten: Anlage, tmp_path: Path, attrappe: GbifVorwissen
) -> None:
    foto_id, schluessel = await _vorbereiten(arten, tmp_path)
    attrappe.nah = {k: max(150 - 10 * i, 1) for i, k in enumerate(schluessel)}
    await _app_worker(arten)
    info = await _api(arten, foto_id)
    fund = info["prior"]["occurrences"]
    reihenfolge = [int(k["taxon_key"]) for k in info["candidates"]]
    # Die drei wahrscheinlichsten Arten, höchstens 100 Punkte je Art, alle im Umkreis.
    assert [a["taxon_key"] for a in fund["arten"]] == reihenfolge[: prior.POINT_SPECIES]
    assert all(a["gezeigt"] == min(a["gesamt"], gbif.POINT_LIMIT) for a in fund["arten"])
    assert len(fund["punkte"]) == sum(a["gezeigt"] for a in fund["arten"])
    assert fund["vollstaendig"] is True
    zelle = info["prior"]["cell"]
    for breite, laenge, jahr, art in fund["punkte"]:
        assert art in reihenfolge[: prior.POINT_SPECIES]
        assert abs(breite - zelle["lat"]) < 0.2
        assert abs(laenge - zelle["lon"]) < 0.3
        assert jahr > 2000
    # Die Abfragen nennen nur die Zellmitte und eine Art, nie den Fotostandort.
    punktabfragen = [
        a.url.params
        for a in attrappe.anfragen
        if "geoDistance" in a.url.params and "facet" not in a.url.params
    ]
    assert len(punktabfragen) == prior.POINT_SPECIES
    mitte = f"{zelle['lat']:.6f},{zelle['lon']:.6f},"
    assert all(p["geoDistance"].startswith(mitte) for p in punktabfragen)
    # Einzelne Meldungen erscheinen in der Oberfläche, deshalb nur Datensätze ohne NC.
    assert all(p.get_list("license") == ["CC0_1_0", "CC_BY_4_0"] for p in punktabfragen)
    async with db_session.session_scope() as session:
        titel = list(
            await session.scalars(
                select(Evidence.title).where(Evidence.photo_id == uuid.UUID(foto_id))
            )
        )
    assert sum(t.startswith("Fundmeldungen von Art") for t in titel) == prior.POINT_SPECIES


@pytest.mark.db
async def test_zwischenspeicher_je_zelle(
    arten: Anlage, tmp_path: Path, attrappe: GbifVorwissen
) -> None:
    _, schluessel = await _vorbereiten(arten, tmp_path)
    attrappe.nah = dict.fromkeys(schluessel, 3)
    await _app_worker(arten)
    erste_runde = len(attrappe.anfragen)
    assert erste_runde >= 4

    zweites = await _foto_mit_auftrag(arten, saat=6)
    await _verorten(zweites)
    await _bestimmen(arten, tmp_path)
    await _app_worker(arten)
    neue = attrappe.anfragen[erste_runde:]
    # Ort und Umkreis kommen aus dem Speicher. Neu sind nur Abfragen je Art, also Monate und
    # die Fundmeldungen der wahrscheinlichsten Kandidaten.
    je_art = [
        a
        for a in neue
        if a.url.params.get("facet") == "month"
        or ("geoDistance" in a.url.params and "facet" not in a.url.params)
    ]
    assert neue == je_art, "Ort und Umkreis kommen aus dem Speicher"
    async with db_session.session_scope() as session:
        eintraege = list(await session.scalars(select(ExternalCache)))
    assert all(e.service == "gbif" for e in eintraege)
    assert all(e.expires_at > e.retrieved_at for e in eintraege)
    assert {e.url for e in eintraege} == {str(a.url) for a in attrappe.anfragen}
    info = await _api(arten, zweites)
    assert info["prior"]["level"] == "umkreis"


@pytest.mark.db
async def test_rueckfall_ohne_netz_und_offline(
    arten: Anlage, tmp_path: Path, attrappe: GbifVorwissen
) -> None:
    foto_id, _ = await _vorbereiten(arten, tmp_path)
    attrappe.offline = True
    await _app_worker(arten)
    info = await _api(arten, foto_id)
    assert info["prior"]["used"] is True
    assert info["prior"]["level"] == "deutschland"
    einschraenkung = next(h for h in info["hints"] if h["code"] == "vorwissen_eingeschraenkt")
    assert einschraenkung["fehlt"] == ["bundesland", "monate", "umkreis", "umkreis_50km"]
    assert info["prior"]["evidence"] == []

    zweites = await _foto_mit_auftrag(arten, saat=6)
    await _verorten(zweites)
    await _bestimmen(arten, tmp_path)
    vorher = len(attrappe.anfragen)
    attrappe.offline = False
    await _app_worker(arten, OFFLINE_MODE="true")
    assert len(attrappe.anfragen) == vorher, "im Offline-Betrieb geht keine Anfrage hinaus"
    info = await _api(arten, zweites)
    assert info["prior"]["level"] == "deutschland"


@pytest.mark.db
async def test_offline_mit_abgelaufenem_speicher(
    arten: Anlage, tmp_path: Path, attrappe: GbifVorwissen
) -> None:
    _, schluessel = await _vorbereiten(arten, tmp_path)
    attrappe.nah = dict.fromkeys(schluessel, 7)
    await _app_worker(arten)
    async with db_session.session_scope() as session:
        await session.execute(
            text("UPDATE external_cache SET expires_at = retrieved_at - interval '1 day'")
        )
    zweites = await _foto_mit_auftrag(arten, saat=6)
    await _verorten(zweites)
    await _bestimmen(arten, tmp_path)
    vorher = len(attrappe.anfragen)
    await _app_worker(arten, EXTERNAL_SERVICES="basemap")
    assert len(attrappe.anfragen) == vorher
    info = await _api(arten, zweites)
    assert info["prior"]["level"] == "umkreis", "abgelaufene Antworten dienen als Rückfall"


@pytest.mark.db
async def test_vorwissen_je_projekt_abschaltbar(
    arten: Anlage, tmp_path: Path, attrappe: GbifVorwissen
) -> None:
    from feldblick.db.models import Role

    from .hilfen import konto, sitzung

    foto_id, schluessel = await _vorbereiten(arten, tmp_path)
    attrappe.nah = {schluessel[1]: 200000}
    await _app_worker(arten)
    leitung = await konto("leitung@example.org", [Role.MANAGER])
    async with db_session.session_scope() as session:
        await session.execute(
            text(
                "INSERT INTO project_member (project_id, account_id) VALUES (:p, :a) "
                "ON CONFLICT DO NOTHING"
            ),
            {"p": arten.projekt_id, "a": leitung.id},
        )
    kopf = await sitzung(arten.app, leitung)
    async with client_fuer(arten.app) as client:
        abgelehnt = await client.patch(
            f"/api/v1/projects/{arten.projekt_id}",
            json={"prior_enabled": False},
            headers=arten.kopf,
        )
        assert abgelehnt.status_code == 403
        antwort = await client.patch(
            f"/api/v1/projects/{arten.projekt_id}", json={"prior_enabled": False}, headers=kopf
        )
        assert antwort.status_code == 200, antwort.text
        assert antwort.json()["project"]["prior_enabled"] is False
        assert antwort.json()["job_id"]
        gleich = await client.patch(
            f"/api/v1/projects/{arten.projekt_id}", json={"prior_enabled": False}, headers=kopf
        )
        assert gleich.json()["job_id"] is None
    await _app_worker(arten)
    info = await _api(arten, foto_id)
    assert info["prior"] == info["prior"] | {"used": False, "status": "aus", "reason": "projekt"}
    assert info["without_prior"] is None
    assert info["top"]["taxon_key"] == schluessel[0]
    assert not any(h["code"] == "kein_nachweis_50km" for h in info["hints"])

    zweites = await _foto_mit_auftrag(arten, saat=6)
    await _verorten(zweites)
    await _bestimmen(arten, tmp_path)
    async with db_session.session_scope() as session:
        offen = await session.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.kind == "species_prior", Job.status == JobStatus.QUEUED)
        )
        protokoll = await session.scalar(
            select(AuditEvent).where(AuditEvent.action == "projekt.vorwissen_schalten")
        )
    assert offen == 0
    assert protokoll is not None

    async with client_fuer(arten.app) as client:
        await client.patch(
            f"/api/v1/projects/{arten.projekt_id}", json={"prior_enabled": True}, headers=kopf
        )
    await _app_worker(arten)
    assert (await _api(arten, foto_id))["top"]["taxon_key"] == schluessel[1]
    assert (await _api(arten, zweites))["prior"]["used"] is True


@pytest.mark.db
async def test_ohne_fundort_kein_vorwissen(arten: Anlage, tmp_path: Path) -> None:
    foto_id = await _foto_mit_auftrag(arten)
    await _bestimmen(arten, tmp_path)
    info = await _api(arten, foto_id)
    assert info["prior"]["status"] == "aus"
    assert info["prior"]["reason"] == "kein_fundort"
    async with db_session.session_scope() as session:
        anzahl = await session.scalar(
            select(func.count()).select_from(Job).where(Job.kind == "species_prior")
        )
    assert anzahl == 0
