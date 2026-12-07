"""Begutachtung: Priorität, Stichprobe, Vier-Augen-Regel, Prüfsatz und Kennzahl."""

from __future__ import annotations

import random
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select

from feldblick.analysis.species import in_sample
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import (
    Dataset,
    DatasetItem,
    Detection,
    DetectionKind,
    InstanceSettingsRow,
    Job,
    Photo,
    Provenance,
    Review,
    Role,
    SpeciesPrediction,
    Split,
    Taxon,
)
from feldblick.instance import InstanceSettings
from feldblick.review import service

from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, schluessel, sitzung
from .worker_hilfen import TOKEN, Anlage

ARTEN = [
    (3117424, "Bellis perennis", "Bellis", "Asteraceae"),
    (5358748, "Trifolium pratense", "Trifolium", "Fabaceae"),
    (5358500, "Trifolium repens", "Trifolium", "Fabaceae"),
]


def test_wilson_intervall_von_hand() -> None:
    # 8 von 10, Wilson-Intervall bei 95 Prozent laut Lehrbuch 0,490 bis 0,943.
    untere, obere = service.wilson(8, 10) or (0.0, 0.0)
    assert untere == pytest.approx(0.4902, abs=1e-4)
    assert obere == pytest.approx(0.9433, abs=1e-4)
    assert service.wilson(0, 0) is None
    null_untere, null_obere = service.wilson(0, 20) or (1.0, 1.0)
    assert null_untere == 0.0
    assert null_obere == pytest.approx(0.1611, abs=1e-4)


def test_zufallsstichprobe_ist_wiederholbar() -> None:
    quelle = random.Random(42)
    kennungen = [uuid.UUID(int=quelle.getrandbits(128)) for _ in range(4000)]
    gezogen = [k for k in kennungen if in_sample(k, 0.05)]
    assert gezogen == [k for k in kennungen if in_sample(k, 0.05)]
    assert 0.04 < len(gezogen) / len(kennungen) < 0.06
    assert not any(in_sample(k, 0.0) for k in kennungen[:100])


# --- Durchlauf mit Datenbank --------------------------------------------------------------


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings)
    erste = await konto("erste@example.org", [Role.CONTRIBUTOR, Role.REVIEWER])
    zweite = await konto("zweite@example.org", [Role.CONTRIBUTOR, Role.REVIEWER])
    eigenes = await projekt("Begutachtung", [erste, zweite])
    kopf = await sitzung(app, erste)
    anlage = Anlage(app, settings, kopf, eigenes.id, httpx.ASGITransport(app=app))
    anlage.zweitkopf = await sitzung(app, zweite)  # type: ignore[attr-defined]
    return anlage


async def _taxa() -> dict[int, int]:
    async with db_session.session_scope() as db:
        ids = {}
        for key, name, gattung, familie in ARTEN:
            taxon = Taxon(
                gbif_key=key,
                scientific_name=name,
                canonical_name=name,
                rank="SPECIES",
                genus=gattung,
                family=familie,
            )
            db.add(taxon)
            await db.flush()
            ids[key] = taxon.id
        return ids


async def _bestimmung(
    anlage: Anlage,
    taxa: dict[int, int],
    *,
    prioritaet: float,
    stichprobe: bool = False,
    pruefen: bool = True,
) -> uuid.UUID:
    keys = [k for k, *_ in ARTEN]
    kandidaten = [
        {
            "taxon_id": taxa[key],
            "taxon_key": key,
            "canonical_name": name,
            "probability": p,
            "genus": gattung,
        }
        for (key, name, gattung, _), p in zip(ARTEN, (0.55, 0.3, 0.15), strict=True)
    ]
    async with db_session.session_scope() as db:
        foto = Photo(
            project_id=anlage.projekt_id,
            sha256=uuid.uuid4().hex * 2,
            storage_key=uuid.uuid4().hex * 2,
            file_name="art.jpg",
            media_type="image/jpeg",
            width=10,
            height=10,
            size_bytes=100,
            license="CC-BY-4.0",
            creator="Feldteam",
        )
        db.add(foto)
        await db.flush()
        zeile = SpeciesPrediction(
            photo_id=foto.id,
            model="bioclip-2",
            model_revision="abc",
            code_version="test",
            candidates=kandidaten,
            prediction_set=keys[:2],
            set_level=0.9,
            temperature=1.2,
            prior_used=False,
            top_taxon_id=taxa[keys[0]],
            top_probability=0.55,
            higher_rank={"rank": "GENUS", "name": "Trifolium", "probability": 0.45},
            needs_review=pruefen,
            review_reasons=["wahrscheinlichkeit_gering"] if pruefen else ["stichprobe"],
            review_priority=prioritaet,
            random_sample=stichprobe,
        )
        db.add(zeile)
        await db.flush()
        return zeile.id


async def _anfrage(
    anlage: Anlage,
    methode: str,
    pfad: str,
    status: int,
    kopf: dict[str, str] | None = None,
    **w: Any,
) -> Any:
    async with client_fuer(anlage.app) as client:
        antwort = await client.request(methode, f"/api/v1{pfad}", headers=kopf or anlage.kopf, **w)
    assert antwort.status_code == status, antwort.text
    return antwort.json() if antwort.content else None


async def _vier_augen(an: bool) -> None:
    async with db_session.session_scope() as db:
        werte = InstanceSettings().model_dump()
        werte["review"]["four_eyes"] = an
        zeile = await db.get(InstanceSettingsRow, 1)
        if zeile is None:
            db.add(InstanceSettingsRow(id=1, values=werte))
        else:
            zeile.values = werte


@pytest.mark.db
async def test_pruefliste_nach_prioritaet_mit_stichprobe(anlage: Anlage) -> None:
    taxa = await _taxa()
    niedrig = await _bestimmung(anlage, taxa, prioritaet=0.1)
    hoch = await _bestimmung(anlage, taxa, prioritaet=0.9)
    stichprobe = await _bestimmung(anlage, taxa, prioritaet=0.02, stichprobe=True, pruefen=False)
    await _bestimmung(anlage, taxa, prioritaet=0.5, pruefen=False)
    liste = await _anfrage(anlage, "GET", f"/projects/{anlage.projekt_id}/review/species", 200)
    assert liste["total"] == 3
    # Die Liste nennt die aktuellen Grenzen, damit die Oberfläche Gründe mit Zahl zeigen kann.
    grenzen = InstanceSettings().review
    assert (liste["max_set_size"], liste["min_probability"]) == (
        grenzen.max_set_size,
        grenzen.min_probability,
    )
    reihenfolge = [i["prediction"]["id"] for i in liste["items"]]
    assert reihenfolge == [str(hoch), str(stichprobe), str(niedrig)]
    assert [i["priority"] for i in liste["items"]] == [0.9, service.SAMPLE_PRIORITY, 0.1]
    assert liste["items"][1]["random_sample"] is True
    assert liste["four_eyes"] is False


@pytest.mark.db
async def test_filter_der_pruefliste(anlage: Anlage) -> None:
    taxa = await _taxa()
    unsicher = await _bestimmung(anlage, taxa, prioritaet=0.4)
    stichprobe = await _bestimmung(anlage, taxa, prioritaet=0.02, stichprobe=True, pruefen=False)
    async with db_session.session_scope() as db:
        zeile = await db.get(SpeciesPrediction, unsicher)
        assert zeile is not None
        zeile.review_reasons = ["wahrscheinlichkeit_gering", "schutzhinweis"]
    pfad = f"/projects/{anlage.projekt_id}/review/species"

    async def ids(**filter: str) -> list[str]:
        liste = await _anfrage(anlage, "GET", pfad, 200, params=filter)
        return [i["prediction"]["id"] for i in liste["items"]]

    assert await ids(reason="unsicher") == [str(unsicher)]
    assert await ids(reason="schutzhinweis") == [str(unsicher)]
    assert await ids(reason="stichprobe") == [str(stichprobe)]
    assert await ids(reason="hinweis") == []
    assert len(await ids(taxon=ARTEN[0][1][:6])) == 2
    assert await ids(taxon="Quercus") == []
    await _anfrage(anlage, "GET", pfad, 422, params={"reason": "anderes"})
    eintrag = (await _anfrage(anlage, "GET", pfad, 200))["items"][0]
    assert eintrag["file_name"] == "art.jpg"
    assert eintrag["capture_kind"] is None


@pytest.mark.db
async def test_aktionen_pruefsatz_und_taxoninformationen(anlage: Anlage) -> None:
    taxa = await _taxa()
    keys = [k for k, *_ in ARTEN]
    pfad = "/species/{}/review"

    bestaetigt = await _bestimmung(anlage, taxa, prioritaet=0.5)
    antwort = await _anfrage(
        anlage,
        "POST",
        pfad.format(bestaetigt),
        200,
        json={"action": "bestaetigen", "comment": "Zungenblüten gut erkennbar."},
    )
    assert antwort["prediction"]["status"] == "CONFIRMED"
    assert antwort["review"]["status"] == "FINAL"
    assert antwort["review"]["comment"] == "Zungenblüten gut erkennbar."

    gewaehlt = await _bestimmung(anlage, taxa, prioritaet=0.5)
    antwort = await _anfrage(
        anlage, "POST", pfad.format(gewaehlt), 200, json={"action": "waehlen", "taxon_key": keys[1]}
    )
    assert antwort["prediction"]["status"] == "CORRECTED"
    await _anfrage(
        anlage,
        "POST",
        pfad.format(await _bestimmung(anlage, taxa, prioritaet=0.5)),
        422,
        json={"action": "waehlen", "taxon_key": keys[2]},
    )

    anders = await _bestimmung(anlage, taxa, prioritaet=0.5)
    antwort = await _anfrage(
        anlage,
        "POST",
        pfad.format(anders),
        200,
        json={"action": "anderes", "taxon_id": taxa[keys[2]]},
    )
    assert antwort["prediction"]["status"] == "CORRECTED"

    rang = await _bestimmung(anlage, taxa, prioritaet=0.5)
    antwort = await _anfrage(anlage, "POST", pfad.format(rang), 200, json={"action": "rang"})
    assert antwort["review"]["after"]["final_rank"] == "GENUS"
    assert antwort["review"]["after"]["name"] == "Trifolium"

    verworfen = await _bestimmung(anlage, taxa, prioritaet=0.5)
    antwort = await _anfrage(
        anlage, "POST", pfad.format(verworfen), 200, json={"action": "verwerfen"}
    )
    assert antwort["prediction"]["status"] == "REJECTED"
    await _anfrage(anlage, "POST", pfad.format(verworfen), 422, json={})
    # Kennungen jenseits des Zahlenbereichs der Datenbank sind eine ungültige Eingabe.
    offen = await _bestimmung(anlage, taxa, prioritaet=0.5)
    for feld in ("taxon_id", "taxon_key"):
        zu_gross = await _anfrage(
            anlage, "POST", pfad.format(offen), 422, json={"action": "anderes", feld: 2**63}
        )
        assert zu_gross["error"]["fields"] == [feld]

    async with db_session.session_scope() as db:
        eintraege = list(await db.scalars(select(DatasetItem)))
        satz = await db.scalar(select(Dataset))
        jobs = list(await db.scalars(select(Job).where(Job.kind == "taxon_info")))
        gattung = await db.scalar(select(Taxon).where(Taxon.rank == "GENUS"))
    assert satz is not None
    assert satz.slug == f"begutachtung-{anlage.projekt_id}"
    assert satz.item_count == len(eintraege) == 5
    assert satz.licenses == {"CC-BY-4.0": 5}
    erster = next(e for e in eintraege if e.labels["aktion"] == "bestaetigen")
    assert erster.labels["modell"]["modell"] == "bioclip-2"
    assert erster.labels["modell"]["revision"] == "abc"
    assert erster.labels["modell"]["wahrscheinlichkeit"] == 0.55
    assert erster.labels["vorher"]["status"] == "PROPOSED"
    assert erster.split is Split.CALIBRATION
    assert erster.creator == "Feldteam"
    # Je bestätigtem Taxon ein Auftrag für die Biodiversitätsinformationen, kein doppelter.
    assert sorted(j.params["taxon_id"] for j in jobs) == sorted(
        {taxa[keys[0]], taxa[keys[1]], taxa[keys[2]], gattung.id if gattung else -1}
    )


@pytest.mark.db
async def test_vier_augen_regel(anlage: Anlage) -> None:
    await _vier_augen(True)
    taxa = await _taxa()
    zweitkopf: dict[str, str] = anlage.zweitkopf  # type: ignore[attr-defined]
    zeile = await _bestimmung(anlage, taxa, prioritaet=0.7)
    erste = await _anfrage(
        anlage, "POST", f"/species/{zeile}/review", 200, json={"action": "bestaetigen"}
    )
    assert erste["review"]["status"] == "PENDING_SECOND"
    assert erste["prediction"]["status"] == "PROPOSED"
    liste = await _anfrage(anlage, "GET", f"/projects/{anlage.projekt_id}/review/species", 200)
    assert liste["total"] == 0
    assert [r["id"] for r in liste["pending_second"]] == [erste["review"]["id"]]
    fehler = await _anfrage(
        anlage, "POST", f"/species/{zeile}/review", 409, json={"action": "verwerfen"}
    )
    assert fehler["error"]["code"] == "zweitpruefung_offen"

    zweit = f"/reviews/{erste['review']['id']}/second"
    selbst = await _anfrage(anlage, "POST", zweit, 409, json={"agree": True})
    assert selbst["error"]["code"] == "vier_augen"
    zugestimmt = await _anfrage(anlage, "POST", zweit, 200, zweitkopf, json={"agree": True})
    assert zugestimmt["prediction"]["status"] == "CONFIRMED"
    assert zugestimmt["review"]["status"] == "FINAL"
    assert zugestimmt["review"]["second_reviewer_id"] is not None
    await _anfrage(anlage, "POST", zweit, 409, zweitkopf, json={"agree": True})

    abgelehnt = await _bestimmung(anlage, taxa, prioritaet=0.7)
    offen = await _anfrage(
        anlage, "POST", f"/species/{abgelehnt}/review", 200, json={"action": "verwerfen"}
    )
    antwort = await _anfrage(
        anlage,
        "POST",
        f"/reviews/{offen['review']['id']}/second",
        200,
        zweitkopf,
        json={"agree": False, "comment": "Die Blüte ist verdeckt, bitte neu fotografieren."},
    )
    assert antwort["prediction"]["status"] == "PROPOSED"
    assert antwort["review"]["after"]["zweitpruefung"]["zustimmung"] is False
    liste = await _anfrage(anlage, "GET", f"/projects/{anlage.projekt_id}/review/species", 200)
    assert [i["prediction"]["id"] for i in liste["items"]] == [str(abgelehnt)]
    async with db_session.session_scope() as db:
        eintraege = list(await db.scalars(select(DatasetItem)))
    # Die abgelehnte Entscheidung ist keine Wahrheit und fehlt im Prüfsatz.
    assert len(eintraege) == 1
    assert eintraege[0].external_id == zugestimmt["review"]["id"]
    assert eintraege[0].labels["zweitpruefung"]


@pytest.mark.db
async def test_kennzahl_aus_der_zufallsstichprobe(anlage: Anlage) -> None:
    taxa = await _taxa()
    keys = [k for k, *_ in ARTEN]
    aktionen = [
        {"action": "bestaetigen"},
        {"action": "bestaetigen"},
        {"action": "bestaetigen"},
        {"action": "waehlen", "taxon_key": keys[1]},
    ]
    for aktion in aktionen:
        zeile = await _bestimmung(anlage, taxa, prioritaet=0.0, stichprobe=True, pruefen=False)
        await _anfrage(anlage, "POST", f"/species/{zeile}/review", 200, json=aktion)
    # Eine zweite Begutachtung derselben Bestimmung zählt nicht noch einmal.
    await _anfrage(anlage, "POST", f"/species/{zeile}/review", 200, json={"action": "bestaetigen"})
    # Außerhalb der Stichprobe zählt nicht.
    andere = await _bestimmung(anlage, taxa, prioritaet=0.9)
    await _anfrage(anlage, "POST", f"/species/{andere}/review", 200, json={"action": "verwerfen"})

    kennzahl = await _anfrage(anlage, "GET", f"/projects/{anlage.projekt_id}/review/metrics", 200)
    stichprobe = kennzahl["stichprobe"]
    assert (stichprobe["stichprobe"], stichprobe["bestaetigt"]) == (4, 3)
    assert stichprobe["anteil"] == 0.75
    untere, obere = service.wilson(3, 4) or (0.0, 0.0)
    assert stichprobe["intervall_95"] == [round(untere, 4), round(obere, 4)]
    assert kennzahl["stichprobenanteil"] == 0.05
    async with db_session.session_scope() as db:
        pruefteil = list(
            await db.scalars(select(DatasetItem).where(DatasetItem.split == Split.TEST))
        )
    assert len(pruefteil) == 5


@pytest.mark.db
async def test_markierung_aufnahmeart_und_suche(anlage: Anlage) -> None:
    taxa = await _taxa()
    zeile = await _bestimmung(anlage, taxa, prioritaet=0.5)
    async with db_session.session_scope() as db:
        bestimmung = await db.get(SpeciesPrediction, zeile)
        assert bestimmung is not None
        markierung = Detection(
            photo_id=bestimmung.photo_id,
            kind=DetectionKind.FLOWER,
            label="gelb",
            object_set="blueten",
            group_name="bluete",
            bbox=[1, 1, 5, 5],
            origin=Provenance.MODEL,
            model="owlv2",
            model_revision="x",
            probability=0.4,
        )
        db.add(markierung)
        await db.flush()
        foto_id, markierung_id = bestimmung.photo_id, markierung.id
    await _anfrage(
        anlage,
        "PATCH",
        f"/detections/{markierung_id}",
        200,
        json={"status": "REJECTED", "comment": "Schatten, keine Blüte."},
    )
    await _anfrage(
        anlage,
        "PUT",
        f"/photos/{foto_id}/capture-kind",
        200,
        json={"capture_kind": "TOPDOWN", "comment": "Senkrecht von oben."},
    )
    verlauf = await _anfrage(anlage, "GET", f"/photos/{foto_id}/reviews", 200)
    assert [(r["target"], r["action"]) for r in verlauf] == [
        ("DETECTION", "verwerfen"),
        ("CAPTURE_KIND", "korrigieren"),
    ]
    assert verlauf[0]["comment"] == "Schatten, keine Blüte."
    async with db_session.session_scope() as db:
        eintrag = await db.scalar(
            select(DatasetItem).where(DatasetItem.external_id == verlauf[0]["id"])
        )
        reviews = list(await db.scalars(select(Review)))
    assert eintrag is not None
    assert eintrag.labels["modell"]["wahrscheinlichkeit"] == 0.4
    assert {r.status.value for r in reviews} == {"FINAL"}

    treffer = await _anfrage(anlage, "GET", "/taxa", 200, params={"q": "trifol"})
    assert [t["canonical_name"] for t in treffer] == ["Trifolium pratense", "Trifolium repens"]
    assert all(t["source"] == "lokal" for t in treffer)

    klassen = await _anfrage(anlage, "GET", "/marking-classes", 200)
    paare = {(k["object_set"], k["label"]) for k in klassen}
    assert ("blueten", "gelb") in paare
    assert ("kronen", "krone") in paare
    assert all(k["label_text"]["de"] and k["label_text"]["en"] for k in klassen)


@pytest.mark.db
async def test_schluessel_zum_lesen_legt_keine_taxa_an(anlage: Anlage) -> None:
    await _taxa()
    person = await konto("lesen@example.org", [Role.REVIEWER])
    kopf = await schluessel(person, [anlage.projekt_id], ["lesen"])
    treffer = await _anfrage(anlage, "GET", "/taxa", 200, kopf, params={"q": "trifol"})
    assert len(treffer) == 2
    # Der Abgleich mit GBIF legt Taxa an, das darf ein Schlüssel zum Lesen nicht.
    fehler = await _anfrage(
        anlage, "GET", "/taxa", 403, kopf, params={"q": "Bellis perennis", "gbif": "true"}
    )
    assert fehler["error"]["code"] == "berechtigung"
    async with db_session.session_scope() as db:
        assert await db.scalar(select(func.count()).select_from(Taxon)) == len(ARTEN)
