"""Lernen aus der Begutachtung: Nachtest nach geänderter Modellkonfiguration, Fehleranalyse
und Beobachtung im Betrieb."""

from __future__ import annotations

import csv
import io
import uuid
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import select

from feldblick.db import session as db_session
from feldblick.db.models import (
    CandidateList,
    ModelRegistry,
    Photo,
    Project,
    ResultStatus,
    ReviewTarget,
    Role,
    RunStatus,
    SpeciesPrediction,
    Taxon,
    ValidationRun,
)
from feldblick.photos.storage import Storage
from feldblick.review import service as review_service
from feldblick.validation import report, retest

from .hilfen import client_fuer, konto, sitzung
from .test_validierung import Umgebung, baue_umgebung

FOTOS = 8


@pytest.fixture
async def umgebung(db: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Umgebung:
    return await baue_umgebung(tmp_path, monkeypatch)


async def _projekt_mit_begutachtungen(umgebung: Umgebung) -> uuid.UUID:
    """Ein Projekt mit Bestimmungen in der Zufallsstichprobe. Jede zweite hat das Modell falsch
    vorgeschlagen, die Fachleute haben sie korrigiert, eine hat es verworfen."""
    rng = np.random.default_rng(7)
    storage = Storage(umgebung.settings.data_dir)
    async with db_session.session_scope() as db:
        projekt = Project(name="Nachtest", default_license="CC-BY-4.0")
        db.add(projekt)
        await db.flush()
        liste = await db.scalar(select(CandidateList).where(CandidateList.slug == "klein"))
        assert liste is not None
        taxa = list(
            await db.scalars(
                select(Taxon).where(Taxon.gbif_key.is_not(None)).order_by(Taxon.gbif_key).limit(4)
            )
        )
        for i in range(FOTOS):
            puffer = io.BytesIO()
            pixel = rng.integers(0, 255, size=(32, 32, 3), dtype=np.uint8)
            Image.fromarray(pixel, "RGB").save(puffer, "PNG")
            datei = umgebung.arbeit / f"foto-{i}.png"
            datei.write_bytes(puffer.getvalue())
            schluessel = storage.store_original(datei)
            foto = Photo(
                project_id=projekt.id,
                sha256=schluessel,
                storage_key=schluessel,
                file_name=f"wiese-{i}.png",
                media_type="image/png",
                width=32,
                height=32,
                size_bytes=len(puffer.getvalue()),
                license="CC0-1.0",
                quality_findings=[{"code": "unscharf"}] if i == 1 else [],
            )
            db.add(foto)
            await db.flush()
            richtig = taxa[i % len(taxa)]
            vorschlag = richtig if i % 2 == 0 else taxa[(i + 1) % len(taxa)]
            bestimmung = SpeciesPrediction(
                photo_id=foto.id,
                candidate_list_id=liste.id,
                model="bioclip-2",
                model_revision="alt",
                code_version="test",
                prediction_set=[vorschlag.gbif_key, richtig.gbif_key],
                set_level=0.9,
                temperature=1.0,
                prior_used=False,
                needs_review=True,
                top_taxon_id=vorschlag.id,
                top_probability=round(0.5 + 0.05 * i, 2),
                random_sample=True,
            )
            db.add(bestimmung)
            await db.flush()
            verworfen = i == FOTOS - 1
            nachher = {
                "status": (
                    ResultStatus.REJECTED
                    if verworfen
                    else ResultStatus.CONFIRMED
                    if vorschlag is richtig
                    else ResultStatus.CORRECTED
                ).value,
                "final_taxon_id": None if verworfen else richtig.id,
                "final_rank": None if verworfen else "SPECIES",
            }
            await review_service.record(
                db,
                actor=None,
                photo=foto,
                target=ReviewTarget.SPECIES,
                target_id=bestimmung.id,
                action="verwerfen" if verworfen else "bestaetigen" if i % 2 == 0 else "anderes",
                before=review_service.state(bestimmung),
                after=nachher,
                model_snapshot=review_service.snapshot(bestimmung),
                random_sample=True,
            )
        db.add(
            ModelRegistry(
                task="species",
                name="bioclip-2",
                source="imageomics/bioclip-2",
                revision="alt",
                license="MIT",
                config_version=1,
                reason="Erste Fassung",
                active=True,
            )
        )
        return projekt.id


@pytest.mark.db
async def test_nachtest_nach_neuer_modellkonfiguration_mit_vergleich(
    umgebung: Umgebung, monkeypatch: pytest.MonkeyPatch
) -> None:
    projekt_id = await _projekt_mit_begutachtungen(umgebung)

    # Erster Stand: ein Lauf als Bezug auf dem Prüfteil der Begutachtung.
    async with db_session.session_scope() as db:
        (erster,) = await retest.plan(db, umgebung.settings)
        assert erster.context[retest.KEY]["vorher"] is None
        assert erster.context[retest.KEY]["projekt"] == str(projekt_id)
        erster_id = erster.id
    await umgebung.abarbeiten()
    async with db_session.session_scope() as db:
        assert await retest.plan(db, umgebung.settings) == []
        lauf = await db.get(ValidationRun, erster_id)
        assert lauf is not None
        assert lauf.status is RunStatus.SUCCEEDED
        # Nur Begutachtungen mit Taxon gehen in den Lauf, die verworfene nicht.
        assert lauf.metrics["kennzahlen"]["anzahl"]["pruefteil"] == FOTOS - 1
        assert lauf.config["species"]["candidate_list"] == "klein"

    # Neue Fassung im Modellregister: der Takt legt einen Nachtest mit Vorgänger an.
    async with db_session.session_scope() as db:
        alt = await db.scalar(select(ModelRegistry).where(ModelRegistry.active))
        assert alt is not None
        alt.active = False
        await db.flush()
        db.add(
            ModelRegistry(
                task="species",
                name="bioclip-2",
                source="imageomics/bioclip-2",
                revision="neu",
                license="MIT",
                config_version=2,
                reason="Neue Revision",
                active=True,
            )
        )
    monkeypatch.setattr(retest, "_last_tick", 0.0)
    await retest.retest_tick(umgebung.settings)
    await umgebung.abarbeiten()
    async with db_session.session_scope() as db:
        zweiter = await retest.latest(db, lauf.dataset_id)  # type: ignore[arg-type]
        assert zweiter is not None
        assert zweiter.id != erster_id
        assert zweiter.status is RunStatus.SUCCEEDED
        info = zweiter.context[retest.KEY]
        assert info["vorher"] == str(erster_id)
        assert {"modell": "bioclip-2", "revision": "neu", "fassung": 2} in info["angaben"][
            "modelle"
        ]
        vorher = await db.get(ValidationRun, erster_id)
        assert vorher is not None
        vergleich = report.compare([(vorher, None), (zweiter, None)])
        assert "Top-1" in vergleich

    # Die Schnittstelle zeigt Nachtest, Vorgänger und Unterschied, Fehler und Beobachtung.
    app = umgebung.transport.app  # type: ignore[attr-defined]
    admin = await konto("admin-nachtest@example.org", [Role.CONTRIBUTOR, Role.ADMIN])
    kopf = await sitzung(app, admin)
    async with client_fuer(app) as client:
        antwort = await client.get("/api/v1/quality/retests", headers=kopf)
        assert antwort.status_code == 200, antwort.text
        (neu, alt_lauf) = antwort.json()
        assert neu["previous"]["id"] == str(erster_id)
        assert alt_lauf["previous"] is None
        assert set(neu["deltas"]) == {"top1", "top5", "ece_nachher"}
        assert neu["deltas"]["top1"] is not None

        fehler = await client.get(
            "/api/v1/quality/errors",
            params={"source": "begutachtung", "project_id": str(projekt_id)},
            headers=kopf,
        )
        assert fehler.status_code == 200, fehler.text
        seite = fehler.json()
        # Drei korrigierte und eine verworfene Bestimmung, sicherste zuerst.
        assert seite["total"] == 4
        werte = [c["probability"] for c in seite["cases"]]
        assert werte == sorted(werte, reverse=True)
        verworfen = [c for c in seite["cases"] if c["expected"] is None]
        assert len(verworfen) == 1
        assert all(c["in_set"] for c in seite["cases"] if c["expected"] is not None)
        unscharf = await client.get(
            "/api/v1/quality/errors",
            params={"source": "begutachtung", "quality": "unscharf"},
            headers=kopf,
        )
        assert unscharf.json()["total"] == 1
        bereich = await client.get(
            "/api/v1/quality/errors",
            params={"source": "begutachtung", "min_probability": 0.7},
            headers=kopf,
        )
        assert {c["probability"] for c in bereich.json()["cases"]} == {0.75, 0.85}
        paar = seite["cases"][0]
        gefiltert = await client.get(
            "/api/v1/quality/errors",
            params={"expected": paar["expected"] or "", "predicted": paar["predicted"]},
            headers=kopf,
        )
        assert all(c["predicted"] == paar["predicted"] for c in gefiltert.json()["cases"])

        export = await client.get(
            "/api/v1/quality/errors.csv", params={"source": "begutachtung"}, headers=kopf
        )
        assert export.status_code == 200
        assert export.headers["content-type"].startswith("text/csv")
        zeilen = list(csv.reader(io.StringIO(export.text)))
        assert zeilen[0][:3] == ["quelle", "kennung", "lauf"]
        assert len(zeilen) == 5

        beobachtung = await client.get(
            "/api/v1/quality/monitoring", params={"project_id": str(projekt_id)}, headers=kopf
        )
        assert beobachtung.status_code == 200, beobachtung.text
        wochen = beobachtung.json()["weeks"]
        assert sum(w["photos"] for w in wochen) == FOTOS
        assert wochen[-1]["set_size"] == 2


def test_beobachtung_warnt_bei_gesunkenem_median_und_wachsenden_mengen() -> None:
    from datetime import date, timedelta

    from feldblick.server.routes.learning import MonitoringWeek, _assess

    start = date(2026, 9, 7)

    def woche(i: int, median: float, menge: float, fotos: int = 40) -> MonitoringWeek:
        return MonitoringWeek(
            week=start + timedelta(weeks=i),
            photos=fotos,
            p10=median - 0.2,
            median=median,
            p90=median + 0.1,
            set_size=menge,
            review_share=0.2,
        )

    ruhig = [woche(i, 0.8, 3.0) for i in range(6)]
    assert _assess(ruhig)["warnings"] == []
    assert _assess(ruhig)["reference"].median == pytest.approx(0.8)
    gekippt = [*ruhig[:4], woche(4, 0.62, 3.1), woche(5, 0.8, 5.0)]
    codes = [(w.code, w.week) for w in _assess(gekippt)["warnings"]]
    assert codes == [("median_gesunken", gekippt[4].week), ("mengen_gewachsen", gekippt[5].week)]
    # Wochen mit zu wenigen Fotos tragen keine Warnung.
    wenig = [*ruhig[:4], woche(4, 0.3, 9.0, fotos=5)]
    assert _assess(wenig)["warnings"] == []
    assert _assess(ruhig[:2])["reference"] is None
