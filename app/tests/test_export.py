"""Export als CSV, GeoJSON und Darwin Core Archive.

Das Archiv wird mit python-dwca-reader zurückgelesen, `meta.xml` gegen das Schema des
Darwin Core Text Guide geprüft und mit Sollwerten aus dem Testbestand verglichen.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import time
import uuid
import warnings
import zipfile
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import xmlschema
from dwca.read import DwCAReader
from PIL import Image
from sqlalchemy import select, update

from feldblick import spreadsheet
from feldblick import worker as app_worker
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import (
    Account,
    AuditEvent,
    CaptureKind,
    CountResult,
    Detection,
    DetectionKind,
    Job,
    Photo,
    Plot,
    PlotOrigin,
    Project,
    Provenance,
    Queue,
    ResultStatus,
    Review,
    ReviewStatus,
    ReviewTarget,
    Role,
    SamplingDesign,
    SpeciesPrediction,
    StructureCluster,
    StructureResult,
    Survey,
    SurveyMethod,
    Taxon,
)
from feldblick.export import run as export_run
from feldblick.export.collect import Place
from feldblick.photos.storage import Storage
from feldblick.server.routes.counts import group_texts

from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage

DWC = "http://rs.tdwg.org/dwc/terms/"
DC = "http://purl.org/dc/terms/"
SCHEMA = Path(__file__).parent / "daten" / "dwc" / "tdwg_dwc_text.xsd"
EMAIL = "export@example.org"


def _schema() -> xmlschema.XMLSchema:
    """Schema nur aus lokalen Dateien. Den Import über das Netz braucht meta.xml nicht."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", xmlschema.XMLSchemaImportWarning)
        return xmlschema.XMLSchema(str(SCHEMA), allow="local")


def test_schema_lehnt_fehlerhafte_beschreibung_ab() -> None:
    """Gegenprobe, damit die Schemaprüfung im Durchlauf etwas bedeutet."""
    schema = _schema()
    gut = (
        '<archive xmlns="http://rs.tdwg.org/dwc/text/"><core rowType="x">'
        '<files><location>a.txt</location></files><id index="0"/>'
        '<field index="0" term="http://rs.tdwg.org/dwc/terms/eventID"/></core></archive>'
    )
    assert schema.is_valid(gut)
    assert not schema.is_valid(gut.replace(' rowType="x"', ""))
    assert not schema.is_valid(gut.replace("<files><location>a.txt</location></files>", ""))


def test_verallgemeinerung_auf_rasterzelle() -> None:
    ort = Place(11.97005, 51.48005, 5.0).generalize(0.1)
    assert (ort.lon, ort.lat) == (11.95, 51.45)
    # Halbe Diagonale einer Zelle von 0,1 Grad bei 51,45 Grad Breite plus eigene Genauigkeit.
    assert 6_000 < ort.uncertainty_m < 7_000
    assert ort.generalized


def test_alte_archive_werden_geloescht(tmp_path: Path) -> None:
    settings = einstellungen(DATA_DIR=str(tmp_path))
    alt = export_run.archive_path(settings, uuid.uuid4())
    neu = export_run.archive_path(settings, uuid.uuid4())
    for pfad in (alt, neu):
        pfad.write_bytes(b"PK")
    vor_40_tagen = time.time() - 40 * 86_400
    os.utime(alt, (vor_40_tagen, vor_40_tagen))
    assert export_run.prune(settings, 30) == [alt.stem]
    assert not alt.exists()
    assert neu.exists()


def test_abgebrochenes_archiv_hinterlaesst_keine_reste(tmp_path: Path) -> None:
    settings = einstellungen(DATA_DIR=str(tmp_path))
    ziel = export_run.archive_path(settings, uuid.uuid4())
    with pytest.raises(FileNotFoundError):
        export_run.write_archive(
            ziel,
            datetime.now(UTC),
            [("a.txt", b"x" * 10)],
            [("fotos/fehlt.webp", tmp_path / "fehlt.webp")],
        )
    assert list(export_run.directory(settings).iterdir()) == []

    # Reste aus der Zeit vor dieser Regel räumt die Frist ab.
    rest = ziel.with_suffix(".teil")
    rest.write_bytes(b"PK")
    vor_40_tagen = time.time() - 40 * 86_400
    os.utime(rest, (vor_40_tagen, vor_40_tagen))
    assert export_run.prune(settings, 30) == [rest.stem]
    assert not rest.exists()


@pytest.mark.parametrize(
    ("wert", "zelle"),
    [
        ("=1+1", "'=1+1"),
        ("+49", "'+49"),
        ("-3,5", "'-3,5"),
        ("@a", "'@a"),
        ("\tTab", "'\tTab"),
        ("Erika Beispiel", "Erika Beispiel"),
        (-3.5, -3.5),
        (-12, -12),
        (True, True),
        (None, ""),
        ({"a": "=b"}, '{"a":"=b"}'),
    ],
)
def test_zellen_fuer_tabellenprogramme(wert: Any, zelle: Any) -> None:
    assert spreadsheet.cell(wert) == zelle


# --- Durchlauf mit Datenbank --------------------------------------------------------------


@dataclass
class Bestand:
    erhebung_id: uuid.UUID
    flaechen: dict[str, uuid.UUID]
    fotos: dict[str, Photo]
    bestimmungen: dict[str, uuid.UUID]
    bellis_id: int


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings)
    person = await konto(EMAIL, [Role.CONTRIBUTOR, Role.REVIEWER, Role.MANAGER])
    eigenes = await projekt("Wiesenmonitoring", [person])
    kopf = await sitzung(app, person)
    return Anlage(app, settings, kopf, eigenes.id, httpx.ASGITransport(app=app))


def _foto(
    projekt_id: uuid.UUID,
    erhebung: Survey,
    flaeche: Plot | None,
    art: CaptureKind,
    ort: tuple[float, float],
    tag: int,
    lizenz: str = "CC0-1.0",
) -> Photo:
    return Photo(
        project_id=projekt_id,
        survey_id=erhebung.id,
        plot_id=flaeche.id if flaeche else None,
        sha256=uuid.uuid4().hex * 2,
        storage_key=uuid.uuid4().hex * 2,
        file_name=f"wiese-{tag}.jpg",
        media_type="image/jpeg",
        width=10,
        height=10,
        size_bytes=100,
        license=lizenz,
        creator="Erika Beispiel",
        captured_at=datetime(2026, 6, tag, 8, 30, tzinfo=UTC),
        location=f"SRID=4326;POINT({ort[0]} {ort[1]})",
        location_accuracy_m=5.0,
        capture_kind=art,
        capture_kind_source=Provenance.MODEL,
    )


def _zaehlung(foto: Photo, job: Job, anzahl: int) -> list[Any]:
    zeilen: list[Any] = [
        CountResult(
            photo_id=foto.id,
            job_id=job.id,
            object_set="blueten",
            group_name="bluete",
            kind=DetectionKind.FLOWER,
            model="blueten-test",
            model_revision="r1",
            code_version="test",
            detections=anzahl,
            expected=float(anzahl),
            lower=anzahl,
            upper=anzahl,
            level=0.95,
            method="poisson",
            display_threshold=0.5,
            above_threshold=anzahl,
            calibrated=True,
        )
    ]
    for _ in range(anzahl):
        zeilen.append(
            Detection(
                photo_id=foto.id,
                job_id=job.id,
                kind=DetectionKind.FLOWER,
                label="bluete",
                object_set="blueten",
                group_name="bluete",
                probability=1.0,
                score=0.9,
                bbox=[0, 0, 1, 1],
                origin=Provenance.MODEL,
                model="blueten-test",
                model_revision="r1",
            )
        )
    return zeilen


async def _bestand(anlage: Anlage) -> Bestand:
    storage = Storage(anlage.settings.data_dir)
    async with db_session.session_scope() as db:
        await db.execute(
            update(Project)
            .where(Project.id == anlage.projekt_id)
            .values(
                description="Blühaspekte auf extensiven Wiesen.",
                default_creator="Arbeitsgruppe Wiesen",
            )
        )
        person = await db.scalar(select(Account).where(Account.email == EMAIL))
        assert person is not None
        erhebung = Survey(
            project_id=anlage.projekt_id,
            name="Wiese am Auenwald",
            description="Zwei Probequadrate im Juni.",
            method=SurveyMethod.QUADRAT,
            sampling_design=SamplingDesign.RANDOM,
            total_area_m2=10_000.0,
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 30),
            area="SRID=4326;MULTIPOLYGON(((11.96 51.47,11.99 51.47,11.99 51.49,11.96 51.49,"
            "11.96 51.47)))",
        )
        db.add(erhebung)
        await db.flush()
        flaechen: dict[str, Plot] = {}
        for code, x in (("Q1", 11.97), ("Q2", 11.98)):
            flaechen[code] = Plot(
                survey_id=erhebung.id,
                code=code,
                geom=f"SRID=4326;POLYGON(({x} 51.48,{x + 0.0001} 51.48,{x + 0.0001} 51.4801,"
                f"{x} 51.4801,{x} 51.48))",
                area_m2=1.0,
                origin=PlotOrigin.RANDOM,
            )
            db.add(flaechen[code])
        await db.flush()
        bellis = Taxon(
            scientific_name="Bellis perennis L.",
            canonical_name="Bellis perennis",
            rank="SPECIES",
            kingdom="Plantae",
            family="Asteraceae",
            genus="Bellis",
            gbif_key=3117424,
            name_de="Gänseblümchen",
            name_en="daisy",
        )
        trifolium = Taxon(
            scientific_name="Trifolium pratense L.",
            canonical_name="Trifolium pratense",
            rank="SPECIES",
            kingdom="Plantae",
            family="Fabaceae",
            genus="Trifolium",
            gbif_key=5358748,
            name_de="Rot-Klee",
        )
        db.add_all([bellis, trifolium])
        await db.flush()
        fotos = {
            "F1": _foto(
                anlage.projekt_id,
                erhebung,
                flaechen["Q1"],
                CaptureKind.TOPDOWN,
                (11.97005, 51.48005),
                10,
            ),
            "F2": _foto(
                anlage.projekt_id,
                erhebung,
                flaechen["Q2"],
                CaptureKind.TOPDOWN,
                (11.98005, 51.48005),
                12,
            ),
            "F3": _foto(
                anlage.projekt_id,
                erhebung,
                flaechen["Q2"],
                CaptureKind.CLOSEUP,
                (11.98006, 51.48006),
                12,
                lizenz="intern",
            ),
        }
        db.add_all(list(fotos.values()))
        await db.flush()
        for foto in fotos.values():
            pfad = storage.derived_path(foto.storage_key, "gross.webp")
            pfad.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (8, 8), (120, 160, 80)).save(pfad, "WEBP")

        def bestimmung(foto: Photo, taxon: Taxon, status: ResultStatus, p: float) -> Any:
            return SpeciesPrediction(
                photo_id=foto.id,
                model="bioclip-2",
                model_revision="test",
                code_version="test",
                candidates=[{"taxon_key": taxon.gbif_key, "name": taxon.canonical_name}],
                prediction_set=[taxon.gbif_key],
                set_level=0.9,
                temperature=1.0,
                prior_used=False,
                needs_review=status is ResultStatus.PROPOSED,
                top_taxon_id=taxon.id,
                top_probability=p,
                status=status,
                final_taxon_id=taxon.id if status is ResultStatus.CONFIRMED else None,
            )

        bestimmungen = {
            "klee": bestimmung(fotos["F1"], trifolium, ResultStatus.PROPOSED, 0.64),
            "bellis": bestimmung(fotos["F3"], bellis, ResultStatus.CONFIRMED, 0.91),
            "verworfen": bestimmung(fotos["F2"], trifolium, ResultStatus.REJECTED, 0.3),
        }
        db.add_all(list(bestimmungen.values()))
        await db.flush()
        db.add(
            Review(
                project_id=anlage.projekt_id,
                photo_id=fotos["F3"].id,
                target=ReviewTarget.SPECIES,
                target_id=bestimmungen["bellis"].id,
                action="bestaetigen",
                reviewer_id=person.id,
                status=ReviewStatus.FINAL,
            )
        )
        job = Job(queue=Queue.CPU, kind="count", project_id=anlage.projekt_id)
        db.add(job)
        await db.flush()
        db.add_all(_zaehlung(fotos["F1"], job, 3) + _zaehlung(fotos["F2"], job, 5))
        for kind, label, status in (
            (DetectionKind.OBJECT, "bienenstock", ResultStatus.CONFIRMED),
            (DetectionKind.CROWN, "krone", ResultStatus.PROPOSED),
            (DetectionKind.CROWN, "krone", ResultStatus.REJECTED),
        ):
            db.add(
                Detection(
                    photo_id=fotos["F2"].id,
                    kind=kind,
                    label=label,
                    object_set="kronen" if kind is DetectionKind.CROWN else "objekte",
                    group_name=label,
                    probability=0.8,
                    bbox=[0, 0, 4, 4],
                    geom="SRID=4326;POLYGON((11.98 51.48,11.98001 51.48,11.98001 51.48001,"
                    "11.98 51.48001,11.98 51.48))",
                    area_m2=0.8,
                    origin=Provenance.MODEL,
                    status=status,
                )
            )
        struktur = StructureResult(
            photo_id=fotos["F1"].id,
            encoder="dinov3-test",
            encoder_revision="r",
            code_version="test",
            quality="schnell",
            device="cpu",
            runtime_seconds=1.0,
        )
        db.add(struktur)
        await db.flush()
        db.add_all(
            [
                StructureCluster(
                    result_id=struktur.id,
                    index=0,
                    color="#336633",
                    area_fraction=0.6,
                    label="Bellis perennis",
                    label_taxon_id=bellis.id,
                ),
                StructureCluster(
                    result_id=struktur.id,
                    index=1,
                    color="#996633",
                    area_fraction=0.4,
                    label="offener_boden",
                ),
            ]
        )
        await db.flush()
        return Bestand(
            erhebung.id,
            {k: v.id for k, v in flaechen.items()},
            fotos,
            {k: v.id for k, v in bestimmungen.items()},
            bellis.id,
        )


async def _exportieren(anlage: Anlage, pfad: str, **optionen: Any) -> dict[str, Any]:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(pfad, headers=anlage.kopf, json=optionen)
        assert antwort.status_code == 202, antwort.text
        export = antwort.json()
        assert export["status"] == "QUEUED"
        while await app_worker.run_one(anlage.settings, "app-test"):
            pass
        status = await client.get(f"/api/v1/exports/{export['id']}", headers=anlage.kopf)
        assert status.status_code == 200
        ergebnis = status.json()
        assert ergebnis["status"] == "SUCCEEDED", ergebnis
        datei = await client.get(f"/api/v1/exports/{export['id']}/file", headers=anlage.kopf)
        assert datei.status_code == 200
        assert datei.headers["content-type"] == "application/zip"
        assert datei.headers["etag"] == f'"{ergebnis["sha256"]}"'
        assert hashlib.sha256(datei.content).hexdigest() == ergebnis["sha256"]
        assert ergebnis["file_name"] in datei.headers["content-disposition"]
    ergebnis["inhalt"] = datei.content
    return ergebnis


def _zip(inhalt: bytes) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(inhalt))


def _urn(wert: Any) -> str:
    return f"urn:uuid:{wert}"


@pytest.mark.db
async def test_darwin_core_archiv(anlage: Anlage, tmp_path: Path) -> None:
    bestand = await _bestand(anlage)
    ergebnis = await _exportieren(
        anlage, f"/api/v1/surveys/{bestand.erhebung_id}/exports", format="dwca"
    )
    archiv = _zip(ergebnis["inhalt"])
    namen = archiv.namelist()
    fotos_im_archiv = sorted(n for n in namen if n.startswith("fotos/"))
    assert fotos_im_archiv == sorted(
        f"fotos/{bestand.fotos[k].storage_key}.webp" for k in ("F1", "F2")
    )
    assert {"event.txt", "occurrence.txt", "multimedia.txt", "measurementorfact.txt"} <= set(namen)
    assert "fotos_intern_nicht_exportiert:1" in ergebnis["hints"]

    # meta.xml gegen das Schema
    _schema().validate(archiv.read("meta.xml").decode())

    # Prüfsummen im Manifest
    manifest = json.loads(archiv.read("manifest.json"))
    for eintrag in manifest["dateien"]:
        assert hashlib.sha256(archiv.read(eintrag["pfad"])).hexdigest() == eintrag["sha256"]
    assert manifest["optionen"]["format"] == "dwca"
    assert manifest["anzahl"] == ergebnis["counts"]

    # Rücklesen mit dem Leser
    pfad = tmp_path / "archiv.zip"
    pfad.write_bytes(ergebnis["inhalt"])
    with DwCAReader(str(pfad)) as leser:
        assert leser.descriptor.core.type == DWC + "Event"
        zeilen = {z.id: z for z in leser}
        assert len(zeilen) == 6
        erhebung = zeilen[_urn(bestand.erhebung_id)].data
        assert erhebung[DWC + "eventType"] == "Survey"
        assert erhebung[DWC + "eventDate"] == "2026-06-01/2026-06-30"
        assert erhebung[DWC + "sampleSizeValue"] == "10000.0"
        assert erhebung[DWC + "sampleSizeUnit"] == "square metre"
        assert erhebung[DWC + "samplingProtocol"].startswith("Probequadrate, zufällige Auswahl")
        assert erhebung[DWC + "footprintWKT"].startswith("MULTIPOLYGON")
        assert erhebung[DC + "license"] == "http://creativecommons.org/licenses/by/4.0/legalcode"

        q1 = zeilen[_urn(bestand.flaechen["Q1"])]
        assert q1.data[DWC + "parentEventID"] == _urn(bestand.erhebung_id)
        assert q1.data[DWC + "sampleSizeValue"] == "1.0"
        assert q1.data[DWC + "locationID"] == "Q1"
        assert q1.data[DWC + "eventDate"] == "2026-06-10"
        assert float(q1.data[DWC + "decimalLatitude"]) == pytest.approx(51.48005, abs=1e-6)
        assert q1.data[DWC + "footprintWKT"].startswith("POLYGON")

        f1 = zeilen[_urn(bestand.fotos["F1"].id)]
        assert f1.data[DWC + "parentEventID"] == _urn(bestand.flaechen["Q1"])
        assert f1.data[DWC + "eventType"] == "Observation"
        assert f1.data[DWC + "eventDate"] == "2026-06-10T10:30:00+02:00"
        assert f1.data[DWC + "coordinateUncertaintyInMeters"] == "5.0"
        assert f1.data[DWC + "dataGeneralizations"] == ""

        fundmeldungen = [
            e for z in zeilen.values() for e in z.extensions if e.rowtype == DWC + "Occurrence"
        ]
        assert len(fundmeldungen) == 3
        nach_id = {e.data[DWC + "occurrenceID"]: e.data for e in fundmeldungen}
        assert _urn(bestand.bestimmungen["verworfen"]) not in nach_id
        klee = nach_id[_urn(bestand.bestimmungen["klee"])]
        assert klee[DWC + "eventID"] == _urn(bestand.fotos["F1"].id)
        assert klee[DWC + "basisOfRecord"] == "MachineObservation"
        assert klee[DWC + "identificationVerificationStatus"] == "unverified"
        assert klee[DWC + "identifiedBy"] == "bioclip-2 test"
        assert "Wahrscheinlichkeit 0,64" in klee[DWC + "identificationRemarks"]
        assert klee[DWC + "taxonID"] == "https://www.gbif.org/species/5358748"
        assert klee[DWC + "taxonRank"] == "species"
        bellis = nach_id[_urn(bestand.bestimmungen["bellis"])]
        assert bellis[DWC + "basisOfRecord"] == "HumanObservation"
        assert bellis[DWC + "identificationVerificationStatus"] == "verified"
        assert bellis[DWC + "identifiedBy"].startswith("Fachperson ")
        assert EMAIL not in bellis[DWC + "identifiedBy"]
        assert bellis[DWC + "vernacularName"] == "Gänseblümchen"
        deckung = [d for d in nach_id.values() if d[DWC + "organismQuantityType"] == "% cover"]
        assert len(deckung) == 1
        assert deckung[0][DWC + "organismQuantity"] == "60.0"
        assert deckung[0][DWC + "eventID"] == _urn(bestand.flaechen["Q1"])

        medien = [e for z in zeilen.values() for e in z.extensions if "Multimedia" in e.rowtype]
        assert len(medien) == 2
        for medium in medien:
            assert medium.data[DC + "identifier"] in fotos_im_archiv
            assert medium.data[DC + "license"].startswith("http://creativecommons.org/")
            assert medium.data[DC + "creator"] == "Erika Beispiel"

        messwerte = [
            e.data
            for z in zeilen.values()
            for e in z.extensions
            if e.rowtype == DWC + "MeasurementOrFact"
        ]
        assert len(messwerte) == 8
        bluete = group_texts("blueten", "bluete")["de"]
        typen = {(m[DWC + "eventID"], m[DWC + "measurementType"]): m for m in messwerte}
        anzahl = typen[(_urn(bestand.fotos["F2"].id), f"Anzahl {bluete}")]
        assert anzahl[DWC + "measurementValue"] == "5.0"
        assert anzahl[DWC + "measurementDeterminedBy"] == "blueten-test r1"
        dichte_q2 = typen[(_urn(bestand.flaechen["Q2"]), f"Dichte {bluete}")]
        assert dichte_q2[DWC + "measurementValue"] == "5.0"
        assert dichte_q2[DWC + "measurementUnit"] == "individuals per square metre"
        mittel = typen[(_urn(bestand.erhebung_id), f"Dichte {bluete}")]
        assert mittel[DWC + "measurementValue"] == "4.0"
        assert mittel[DWC + "measurementAccuracy"].startswith("95-Prozent-Intervall")
        assert mittel[DWC + "measurementRemarks"]
        hoch = typen[(_urn(bestand.erhebung_id), f"Hochrechnung {bluete}")]
        assert hoch[DWC + "measurementValue"] == "40000.0"
        boden = typen[(_urn(bestand.flaechen["Q1"]), "Deckung Offener Boden")]
        assert boden[DWC + "measurementValue"] == "40.0"
        assert boden[DWC + "measurementUnit"] == "percent"

        eml = leser.metadata
        assert eml is not None
        assert eml.findtext("dataset/title") == "Wiese am Auenwald, Wiesenmonitoring"
        assert eml.findtext("dataset/creator/organizationName") == "Arbeitsgruppe Wiesen"
        assert eml.find("dataset/intellectualRights/para/ulink") is not None
        assert (
            eml.findtext("dataset/coverage/temporalCoverage/rangeOfDates/beginDate/calendarDate")
            == "2026-06-01"
        )
        west = eml.findtext(
            "dataset/coverage/geographicCoverage/boundingCoordinates/westBoundingCoordinate"
        )
        assert west == "11.960000"
        assert eml.find("dataset/contact") is not None

    # Audit mit Prüfsumme, Anforderung und Herunterladen
    async with db_session.session_scope() as db:
        eintraege = list(
            await db.scalars(select(AuditEvent).where(AuditEvent.object_id == ergebnis["id"]))
        )
    aktionen = sorted(e.action for e in eintraege)
    assert aktionen == ["export", "export.anfordern", "export.herunterladen"]
    fertig = next(e for e in eintraege if e.action == "export")
    assert fertig.after is not None
    assert fertig.after["sha256"] == ergebnis["sha256"]

    # Ein wiederholter Bau desselben Auftrags ergibt dieselbe Prüfsumme.
    async with db_session.session_scope() as db:
        job = await db.get(Job, uuid.UUID(ergebnis["id"]))
        assert job is not None
        wiederholt = await export_run.run(db, anlage.settings, job)
    assert wiederholt["sha256"] == ergebnis["sha256"]


@pytest.mark.db
async def test_optionen_und_sensible_taxa(anlage: Anlage, tmp_path: Path) -> None:
    bestand = await _bestand(anlage)
    pfad = f"/api/v1/surveys/{bestand.erhebung_id}/exports"

    bestaetigt = await _exportieren(
        anlage, pfad, format="dwca", confirmed_only=True, include_photos=False, language="en"
    )
    archiv = _zip(bestaetigt["inhalt"])
    assert not any(n.startswith("fotos/") for n in archiv.namelist())
    assert "multimedia.txt" not in archiv.namelist()
    _schema().validate(archiv.read("meta.xml").decode())
    datei = tmp_path / "bestaetigt.zip"
    datei.write_bytes(bestaetigt["inhalt"])
    with DwCAReader(str(datei)) as leser:
        meldungen = [e.data for z in leser for e in z.extensions if e.rowtype == DWC + "Occurrence"]
        assert {m[DWC + "basisOfRecord"] for m in meldungen} == {"HumanObservation"}
        assert len(meldungen) == 2
        bellis = next(
            m
            for m in meldungen
            if m[DWC + "occurrenceID"].endswith(str(bestand.bestimmungen["bellis"]))
        )
        assert bellis[DWC + "vernacularName"] == "daisy"
        assert bellis[DWC + "identifiedBy"].startswith("expert ")

    verallgemeinert = await _exportieren(anlage, pfad, format="geojson", generalize=True)
    assert verallgemeinert["generalized"] is True
    archiv = _zip(verallgemeinert["inhalt"])
    flaechen = json.loads(archiv.read("probeflaechen.geojson"))["features"]
    assert {f["geometry"]["type"] for f in flaechen} == {"Point"}
    assert {tuple(f["geometry"]["coordinates"]) for f in flaechen} == {(11.95, 51.45)}
    fotos = json.loads(archiv.read("fotos.geojson"))["features"]
    assert len(fotos) == 3
    assert all(f["properties"]["verallgemeinert"] for f in fotos)
    kronen = json.loads(archiv.read("kronen.geojson"))["features"]
    assert len(kronen) == 1
    assert kronen[0]["geometry"] is None
    erkennungen = json.loads(archiv.read("erkennungen.geojson"))["features"]
    assert {e["properties"]["bezeichnung"] for e in erkennungen} == {"bluete", "bienenstock"}

    genau = _zip((await _exportieren(anlage, pfad, format="geojson"))["inhalt"])
    flaechen = json.loads(genau.read("probeflaechen.geojson"))["features"]
    assert {f["geometry"]["type"] for f in flaechen} == {"Polygon"}
    kronen = json.loads(genau.read("kronen.geojson"))["features"]
    assert kronen[0]["geometry"]["type"] == "Polygon"

    # Ein sensibles Taxon erzwingt die Verallgemeinerung.
    async with db_session.session_scope() as db:
        await db.execute(update(Taxon).where(Taxon.id == bestand.bellis_id).values(sensitive=True))
    sensibel = await _exportieren(anlage, pfad, format="csv", include_photos=False)
    assert "verallgemeinert_wegen_sensibler_taxa" in sensibel["hints"]
    archiv = _zip(sensibel["inhalt"])
    zeilen = list(csv.DictReader(io.StringIO(archiv.read("fotos.csv").decode())))
    assert {(z["laenge"], z["breite"], z["verallgemeinert"]) for z in zeilen} == {
        ("11.95", "51.45", "True")
    }


def _fotozeilen(ergebnis: dict[str, Any]) -> list[dict[str, str]]:
    archiv = _zip(ergebnis["inhalt"])
    return list(csv.DictReader(io.StringIO(archiv.read("fotos.csv").decode())))


@pytest.mark.db
async def test_nur_bestaetigte_bestimmungen_heben_den_schutz_nicht_auf(anlage: Anlage) -> None:
    bestand = await _bestand(anlage)
    # Der Klee ist auf F1 nur vorgeschlagen und fehlt damit im Export der bestätigten.
    async with db_session.session_scope() as db:
        await db.execute(
            update(Taxon).where(Taxon.canonical_name == "Trifolium pratense").values(sensitive=True)
        )
    pfad = f"/api/v1/surveys/{bestand.erhebung_id}/exports"
    for optionen in ({"confirmed_only": True}, {"confirmed_only": True, "generalize": False}):
        ergebnis = await _exportieren(anlage, pfad, format="csv", **optionen)
        assert "verallgemeinert_wegen_sensibler_taxa" in ergebnis["hints"]
        assert ergebnis["generalized"] is True
        zeilen = _fotozeilen(ergebnis)
        assert {(z["laenge"], z["breite"], z["verallgemeinert"]) for z in zeilen} == {
            ("11.95", "51.45", "True")
        }


@pytest.mark.parametrize("weg", ["vorhersagemenge", "erster_kandidat"])
@pytest.mark.db
async def test_sensible_art_unter_den_genannten_namen_schuetzt_die_orte(
    anlage: Anlage, weg: str
) -> None:
    bestand = await _bestand(anlage)
    async with db_session.session_scope() as db:
        sensibel = Taxon(
            scientific_name="Testorchis sensibilis Test.",
            canonical_name="Testorchis sensibilis",
            rank="SPECIES",
            kingdom="Plantae",
            family="Orchidaceae",
            genus="Testorchis",
            gbif_key=990000001,
            sensitive=True,
        )
        db.add(sensibel)
        await db.flush()
        klee = {"taxon_key": 5358748, "name": "Trifolium pratense"}
        orchis = {"taxon_key": 990000001, "name": "Testorchis sensibilis"}
        if weg == "vorhersagemenge":
            werte: dict[str, Any] = {
                "candidates": [klee, orchis],
                "prediction_set": [5358748, 990000001],
            }
        else:
            # Fachleute haben den ersten Vorschlag des Modells zum Klee korrigiert.
            bestaetigt = await db.scalar(select(Taxon.id).where(Taxon.gbif_key == 5358748))
            werte = {
                "candidates": [orchis, klee],
                "prediction_set": [5358748],
                "status": ResultStatus.CORRECTED,
                "top_taxon_id": bestaetigt,
                "final_taxon_id": bestaetigt,
            }
        await db.execute(
            update(SpeciesPrediction)
            .where(SpeciesPrediction.id == bestand.bestimmungen["klee"])
            .values(**werte)
        )
    pfad = f"/api/v1/surveys/{bestand.erhebung_id}/exports"
    ergebnis = await _exportieren(anlage, pfad, format="csv")
    assert "verallgemeinert_wegen_sensibler_taxa" in ergebnis["hints"]
    assert {z["verallgemeinert"] for z in _fotozeilen(ergebnis)} == {"True"}


@pytest.mark.db
async def test_csv_tabellen(anlage: Anlage) -> None:
    bestand = await _bestand(anlage)
    ergebnis = await _exportieren(
        anlage, f"/api/v1/projects/{anlage.projekt_id}/exports", format="csv"
    )
    archiv = _zip(ergebnis["inhalt"])

    def tabelle(name: str) -> list[dict[str, str]]:
        return list(csv.DictReader(io.StringIO(archiv.read(name).decode())))

    fotos = tabelle("fotos.csv")
    assert len(fotos) == 3
    f3 = next(f for f in fotos if f["foto_id"] == str(bestand.fotos["F3"].id))
    assert f3["datei"] == ""
    assert f3["lizenz"] == "intern"
    bestimmungen = tabelle("bestimmungen.csv")
    assert sorted(b["status"] for b in bestimmungen) == ["CONFIRMED", "PROPOSED"]
    zaehlungen = tabelle("zaehlungen.csv")
    assert sorted(z["erwartung"] for z in zaehlungen) == ["3.0", "5.0"]
    dichten = tabelle("dichten.csv")
    erhebung = next(d for d in dichten if d["ebene"] == "erhebung")
    assert erhebung["dichte_je_m2"] == "4.0"
    assert erhebung["hochrechnung"] == "40000.0"
    assert erhebung["annahmen"]
    deckung = tabelle("deckung.csv")
    assert {(d["probeflaeche"], d["prozent"]) for d in deckung} == {("Q1", "60.0"), ("Q1", "40.0")}
    assert ergebnis["counts"]["fotos.csv"] == 3


@pytest.mark.db
async def test_export_ohne_format_und_unfertig(anlage: Anlage) -> None:
    bestand = await _bestand(anlage)
    async with client_fuer(anlage.app) as client:
        ohne = await client.post(
            f"/api/v1/surveys/{bestand.erhebung_id}/exports", headers=anlage.kopf, json={}
        )
        assert ohne.status_code == 422
        angefordert = await client.post(
            f"/api/v1/surveys/{bestand.erhebung_id}/exports",
            headers=anlage.kopf,
            json={"format": "csv"},
        )
        export_id = angefordert.json()["id"]
        unfertig = await client.get(f"/api/v1/exports/{export_id}/file", headers=anlage.kopf)
        assert unfertig.status_code == 409
        assert unfertig.json()["error"]["code"] == "export_nicht_fertig"
        liste = await client.get(
            f"/api/v1/projects/{anlage.projekt_id}/exports", headers=anlage.kopf
        )
        assert [e["id"] for e in liste.json()] == [export_id]


def _csv_tabelle(archiv: zipfile.ZipFile, name: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(archiv.read(name).decode())))


@pytest.mark.db
async def test_csv_zeigt_texte_als_text_und_zahlen_als_zahlen(anlage: Anlage) -> None:
    bestand = await _bestand(anlage)
    werte = {"F1": ("=1+1", "@a.jpg"), "F2": ("+49", "wiese.jpg"), "F3": ("-3,5", "-3,5.jpg")}
    async with db_session.session_scope() as db:
        for name, (urheber, datei) in werte.items():
            await db.execute(
                update(Photo)
                .where(Photo.id == bestand.fotos[name].id)
                .values(creator=urheber, file_name=datei)
            )
        await db.execute(
            update(Photo)
            .where(Photo.id == bestand.fotos["F1"].id)
            .values(location="SRID=4326;POINT(-3.5 51.48005)")
        )
    ergebnis = await _exportieren(
        anlage, f"/api/v1/projects/{anlage.projekt_id}/exports", format="csv"
    )
    fotos = {z["foto_id"]: z for z in _csv_tabelle(_zip(ergebnis["inhalt"]), "fotos.csv")}
    f1, f2, f3 = (fotos[str(bestand.fotos[k].id)] for k in ("F1", "F2", "F3"))
    assert (f1["urheber"], f1["dateiname"]) == ("'=1+1", "'@a.jpg")
    assert (f2["urheber"], f2["dateiname"]) == ("'+49", "wiese.jpg")
    assert (f3["urheber"], f3["dateiname"]) == ("'-3,5", "'-3,5.jpg")
    assert f1["laenge"] == "-3.5"
    assert float(f1["laenge"]) == -3.5


@pytest.mark.db
async def test_zahl_der_datensaetze_mit_umbruch_in_einer_zelle(anlage: Anlage) -> None:
    bestand = await _bestand(anlage)
    async with db_session.session_scope() as db:
        await db.execute(
            update(Photo)
            .where(Photo.id == bestand.fotos["F2"].id)
            .values(creator="Erika\nBeispiel")
        )
        await db.execute(
            update(Photo).where(Photo.id != bestand.fotos["F2"].id).values(survey_id=None)
        )
    ergebnis = await _exportieren(
        anlage, f"/api/v1/surveys/{bestand.erhebung_id}/exports", format="csv"
    )
    archiv = _zip(ergebnis["inhalt"])
    fotos = _csv_tabelle(archiv, "fotos.csv")
    assert [z["urheber"] for z in fotos] == ["Erika\nBeispiel"]
    manifest = json.loads(archiv.read("manifest.json"))
    assert manifest["anzahl"]["fotos.csv"] == 1
    assert ergebnis["counts"]["fotos.csv"] == 1


@pytest.mark.db
async def test_darwin_core_datum_in_ortszeit(anlage: Anlage, tmp_path: Path) -> None:
    """Eine Aufnahme kurz nach Mitternacht Ortszeit gehört zum Tag der Ortszeit."""
    bestand = await _bestand(anlage)
    async with db_session.session_scope() as db:
        await db.execute(
            update(Photo)
            .where(Photo.id == bestand.fotos["F1"].id)
            .values(captured_at=datetime.fromisoformat("2026-06-11T00:30:00+02:00"))
        )
        await db.execute(
            update(Survey)
            .where(Survey.id == bestand.erhebung_id)
            .values(start_date=None, end_date=None)
        )
    ergebnis = await _exportieren(
        anlage, f"/api/v1/surveys/{bestand.erhebung_id}/exports", format="dwca"
    )
    pfad = tmp_path / "archiv.zip"
    pfad.write_bytes(ergebnis["inhalt"])
    with DwCAReader(str(pfad)) as leser:
        zeilen = {z.id: z.data for z in leser}
    assert zeilen[_urn(bestand.erhebung_id)][DWC + "eventDate"] == "2026-06-11/2026-06-12"
    assert zeilen[_urn(bestand.flaechen["Q1"])][DWC + "eventDate"] == "2026-06-11"
    foto = zeilen[_urn(bestand.fotos["F1"].id)]
    assert foto[DWC + "eventDate"] == "2026-06-11T00:30:00+02:00"


@pytest.mark.db
async def test_fotos_mit_gleicher_datei_stehen_einmal_im_archiv(anlage: Anlage) -> None:
    bestand = await _bestand(anlage)
    gemeinsam = bestand.fotos["F1"].storage_key
    async with db_session.session_scope() as db:
        await db.execute(
            update(Photo).where(Photo.id == bestand.fotos["F2"].id).values(storage_key=gemeinsam)
        )
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        ergebnis = await _exportieren(
            anlage, f"/api/v1/surveys/{bestand.erhebung_id}/exports", format="csv"
        )
    archiv = _zip(ergebnis["inhalt"])
    namen = archiv.namelist()
    assert len(namen) == len(set(namen))
    assert [n for n in namen if n.startswith("fotos/")] == [f"fotos/{gemeinsam}.webp"]
    fotos = {z["foto_id"]: z for z in _csv_tabelle(archiv, "fotos.csv")}
    for name in ("F1", "F2"):
        assert fotos[str(bestand.fotos[name].id)]["datei"] == f"fotos/{gemeinsam}.webp"
    manifest = json.loads(archiv.read("manifest.json"))
    pfade = [d["pfad"] for d in manifest["dateien"]]
    assert len(pfade) == len(set(pfade))
    assert set(pfade) == set(namen) - {"manifest.json"}
