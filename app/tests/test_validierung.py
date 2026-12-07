"""Validierungslauf gegen den Simulator mit festen Mindestwerten als Regressionsschutz.

Die Prüfsätze entstehen im Test aus erzeugten Bildern. Jeder Eintrag wird wie im Betrieb als
Auftrag über das Worker-Protokoll bearbeitet. Der Simulator trifft die mitgegebene Wahrheit
mit der eingestellten Quote, daher sind die Kennzahlen bei jedem Lauf gleich.
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
import yaml
from PIL import Image
from sqlalchemy import func, select

from analyse_simulator.worker import Simulator
from feldblick.config import Settings, hash_token
from feldblick.db import session as db_session
from feldblick.db.models import (
    Dataset,
    DatasetItem,
    Job,
    JobStatus,
    RunStatus,
    ValidationResult,
    ValidationRun,
)
from feldblick.llm import client as llm_client
from feldblick.summary import generate
from feldblick.taxa import candidates as candidate_lists
from feldblick.validation import build, report
from feldblick.validation import manifest as manifest_module
from feldblick.validation import run as validation_run
from feldblick.validation.manifest import Entry, Manifest, Source
from feldblick.validation.runconfig import RunConfig
from feldblick.worker import run_one
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import process
from llm_simulator import Simulator as LlmSimulator

from .hilfen import baue_app, einstellungen
from .worker_hilfen import TOKEN

WURZEL = Path(__file__).resolve().parents[2]
KLEIN = Path(__file__).parent / "daten" / "kandidaten" / "klein"
MINDESTWERTE = WURZEL / "daten" / "validierung" / "mindestwerte.yaml"
BELEGPAKETE = WURZEL / "daten" / "pruefsaetze" / "belegpakete" / "manifest.json"
KLASSEN = ("CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL")
ARTEN = 12
JE_ART = 10


def konfiguration() -> RunConfig:
    return RunConfig.model_validate(
        {
            "name": "simulator",
            "version": 1,
            "reason": "Regressionsschutz gegen den Simulator",
            "species": {"candidate_list": "klein", "queue": "GPU"},
            "structure": {"seeds": [1, 2], "limit": 3, "quality": "vorschau", "clusters": 4},
            "simulator": {"hit_rate": 0.8},
        }
    )


def _png(rng: np.random.Generator, breite: int, hoehe: int) -> bytes:
    pixel = rng.integers(0, 255, size=(hoehe, breite, 3), dtype=np.uint8)
    puffer = io.BytesIO()
    Image.fromarray(pixel, "RGB").save(puffer, "PNG")
    return puffer.getvalue()


def _rahmen(rng: np.random.Generator, breite: int, hoehe: int, anzahl: int) -> list[list[int]]:
    rahmen = []
    for _ in range(anzahl):
        groesse = int(rng.integers(20, 50))
        x0 = int(rng.integers(0, breite - groesse))
        y0 = int(rng.integers(0, hoehe - groesse))
        rahmen.append([x0, y0, x0 + groesse, y0 + groesse])
    return rahmen


def _anteil(kennung: str) -> float:
    """Fester Wert zwischen 0 und 1 je Kennung für die Aufteilung."""
    return int(hashlib.sha256(kennung.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def satz(
    wurzel: Path,
    repo: Path,
    slug: str,
    art: str,
    eintraege: list[tuple[str, bytes | None, dict[str, Any]]],
) -> Path:
    entries = []
    for kennung, bild, labels in eintraege:
        datei = None
        pruefsumme = None
        if bild is not None:
            datei = f"bilder/{kennung}.png"
            ziel = wurzel / slug / datei
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_bytes(bild)
            pruefsumme = hashlib.sha256(bild).hexdigest()
        entries.append(
            Entry(
                id=kennung,
                source="erzeugt",
                external_id=kennung,
                file=datei,
                sha256=pruefsumme,
                license="erzeugt",
                creator="Testhilfe",
                source_dataset="Erzeugt im Test",
                labels=labels,
                split="kalibrierung" if _anteil(kennung) < 0.4 else "pruefung",
            )
        )
    manifest = Manifest(
        slug=slug,
        name=f"Test {slug}",
        kind=art,  # type: ignore[arg-type]
        built_at=datetime(2026, 12, 1, tzinfo=UTC),
        code_version="test",
        seed=1,
        selection={},
        sources=[Source(name="Test", license="erzeugt", citation="Erzeugt im Test.")],
        counts={"eintraege": len(entries)},
        entries=entries,
    )
    return manifest_module.write(manifest, repo / slug)


def mini_saetze(wurzel: Path, repo: Path) -> list[Path]:
    rng = np.random.default_rng(20261201)
    taxa = json.loads((KLEIN / "liste.json").read_text(encoding="utf-8"))["taxa"][:ARTEN]
    arten = [
        (
            f"art-{t['taxon_key']}-{i}",
            _png(rng, 32, 32),
            {
                "taxon_key": int(t["taxon_key"]),
                "name": t["canonical_name"],
                "gattung": t.get("genus"),
                "familie": t.get("family"),
            },
        )
        for t in taxa
        for i in range(JE_ART)
    ]
    zuordnung = [
        (f"klasse-{i:02d}", _png(rng, 32, 32), {"klasse": KLASSEN[i % 5]}) for i in range(50)
    ]
    kronen = []
    for i in range(10):
        rahmen = _rahmen(rng, 400, 400, int(rng.integers(4, 10)))
        kronen.append(
            (
                f"krone-{i:02d}",
                _png(rng, 400, 400),
                {"kronen": rahmen, "anzahl": len(rahmen), "bodenaufloesung_m": 0.1},
            )
        )
    blueten = []
    for i in range(10):
        rahmen = _rahmen(rng, 300, 200, int(rng.integers(3, 12)))
        blueten.append(
            (f"bluete-{i:02d}", _png(rng, 300, 200), {"blueten": rahmen, "anzahl": len(rahmen)})
        )
    pfade = [
        satz(wurzel, repo, "test-arten", "SPECIES", arten),
        satz(wurzel, repo, "test-aufnahmearten", "CAPTURE_KIND", zuordnung),
        satz(wurzel, repo, "test-kronen", "CROWNS", kronen),
        satz(wurzel, repo, "test-blueten", "FLOWERS", blueten),
    ]
    return pfade


class Umgebung:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport, arbeit: Path):
        self.settings = settings
        self.transport = transport
        self.arbeit = arbeit
        self.simulator = Simulator("sim-validierung", arbeit)
        faehigkeiten = Capabilities(
            worker_id="sim-validierung",
            queues=["CPU", "GPU"],
            kinds=["species", "capture_kind", "crowns", "detection", "structure"],
            device="cpu",
            code_version="test",
        )
        self.worker = WorkerClient("https://test", TOKEN, faehigkeiten, transport=transport)

    async def abarbeiten(self) -> None:
        """App-Worker und Simulator, bis nichts mehr ansteht."""
        for _ in range(2000):
            busy = await run_one(self.settings)
            job = await self.worker.claim(0)
            if job is not None:
                await process(self.worker, job, self.simulator.analyse, self.arbeit)
            await validation_run.validation_tick(self.settings)
            if not busy and job is None and not await self._offen():
                return
        raise AssertionError("Validierungslauf endet nicht")

    async def _offen(self) -> int:
        async with db_session.session_scope() as db:
            return int(
                await db.scalar(
                    select(func.count(Job.id)).where(
                        Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING))
                    )
                )
                or 0
            )

    async def lauf(self, slug: str, ablauf: str, config: RunConfig | None = None) -> ValidationRun:
        async with db_session.session_scope() as db:
            dataset = await db.scalar(select(Dataset).where(Dataset.slug == slug))
            assert dataset is not None
            lauf = await validation_run.create(
                db,
                dataset=dataset,
                workflow=ablauf,  # type: ignore[arg-type]
                config=config or konfiguration(),
                simulator=True,
            )
            kennung = lauf.id
        await self.abarbeiten()
        async with db_session.session_scope() as db:
            fertig = await db.get(ValidationRun, kennung)
            assert fertig is not None
            return fertig


@pytest.fixture
async def umgebung(db: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Umgebung:
    return await baue_umgebung(tmp_path, monkeypatch)


async def baue_umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Umgebung:
    """Anwendung, Simulator, kleine Kandidatenliste und erzeugte Prüfsätze."""
    daten = tmp_path / "daten"
    wurzel = tmp_path / "pruefsaetze"
    repo = tmp_path / "manifeste"
    settings = einstellungen(
        DATA_DIR=str(daten), PRUEFSAETZE_DIR=str(wurzel), WORKER_TOKENS=hash_token(TOKEN)
    )
    app = baue_app(settings)
    ordner = tmp_path / "klein"
    shutil.copytree(KLEIN, ordner)
    monkeypatch.setattr(llm_client, "TRANSPORT", LlmSimulator().transport())
    async with db_session.session_scope() as session:
        await candidate_lists.load(session, ordner, daten)
        for pfad in [*mini_saetze(wurzel, repo), BELEGPAKETE]:
            await build.load(session, pfad)
    arbeit = tmp_path / "worker"
    arbeit.mkdir()
    return Umgebung(settings, httpx.ASGITransport(app=app, raise_app_exceptions=False), arbeit)


def _wert(kennzahlen: dict[str, Any], pfad: str) -> float:
    """Wert hinter einem Pfad wie `iou.0.5.f1`. Schlüssel dürfen selbst Punkte enthalten."""
    wert: Any = kennzahlen
    teile = pfad.split(".")
    while teile:
        for laenge in range(len(teile), 0, -1):
            schluessel = ".".join(teile[:laenge])
            if isinstance(wert, dict) and schluessel in wert:
                wert = wert[schluessel]
                teile = teile[laenge:]
                break
        else:
            raise KeyError(pfad)
    return float(wert)


ABLAEUFE = [
    ("artbestimmung", "test-arten"),
    ("bildzuordnung", "test-aufnahmearten"),
    ("kronen", "test-kronen"),
    ("blueten", "test-blueten"),
    ("struktur", "test-blueten"),
    ("beschreibung", "belegpakete"),
]


@pytest.mark.db
async def test_simulatorlauf_haelt_die_mindestwerte(umgebung: Umgebung) -> None:
    grenzen = yaml.safe_load(MINDESTWERTE.read_text(encoding="utf-8"))
    for ablauf, slug in ABLAEUFE:
        lauf = await umgebung.lauf(slug, ablauf)
        assert lauf.status is RunStatus.SUCCEEDED, ablauf
        assert lauf.metrics["fehlgeschlagen"] == 0, ablauf
        kennzahlen = lauf.metrics["kennzahlen"]
        for pfad, grenze in grenzen[ablauf].get("mindestens", {}).items():
            assert _wert(kennzahlen, pfad) >= grenze, f"{ablauf} {pfad}"
        for pfad, grenze in grenzen[ablauf].get("hoechstens", {}).items():
            assert _wert(kennzahlen, pfad) <= grenze, f"{ablauf} {pfad}"
        assert lauf.report_path is not None
        text = (umgebung.settings.data_dir / lauf.report_path).read_text(encoding="utf-8")
        assert "gegen den Simulator geprüft" in text
        # Die Rate nennt die Einheit eines Auftrags, bei der Beschreibung ein Belegpaket.
        einheit = "Pakete" if ablauf == "beschreibung" else "Bilder"
        assert f"{einheit} je Stunde und Worker" in text, ablauf
        if ablauf == "beschreibung":
            # Kennzahlen und Bericht nennen die Fassung der Satzprüfung, mit der der Lauf lief.
            assert kennzahlen["pruefung"] == [generate.CHECK_VERSION]
            assert f"| Fassung der Satzprüfung | {generate.CHECK_VERSION} |" in text
        assert lauf.config_version == "simulator@1"
        assert lauf.metrics["modelle"] in (["feldblick-simulator@sim-1"], ["simulator"])


@pytest.mark.db
async def test_simulatorlauf_ist_wiederholbar(umgebung: Umgebung) -> None:
    erster = await umgebung.lauf("test-arten", "artbestimmung")
    zweiter = await umgebung.lauf("test-arten", "artbestimmung")
    assert erster.metrics["kennzahlen"] == zweiter.metrics["kennzahlen"]
    async with db_session.session_scope() as db:
        zeilen = await db.scalar(
            select(func.count(ValidationResult.id)).where(ValidationResult.run_id == erster.id)
        )
    assert zeilen == ARTEN * JE_ART
    ordner = umgebung.settings.data_dir / "validierung" / str(erster.id)
    assert {p.name for p in ordner.iterdir()} >= {
        "bericht.md",
        "kennzahlen.json",
        "zuverlaessigkeit.svg",
        "mengen.svg",
        "enthaltung.svg",
    }
    vergleich = report.compare([(erster, None), (zweiter, None)])
    assert vergleich.count("simulator@1") == 2


@pytest.mark.db
async def test_lauf_neu_auswerten_ohne_neue_auftraege(umgebung: Umgebung) -> None:
    """Nach einer Änderung der Auswertung schreibt `feldblick validierung auswerten` den Bericht
    neu. Die Ergebnisse der Aufträge bleiben dieselben, es entsteht kein Analyseauftrag."""
    from feldblick.validation import commands

    lauf = await umgebung.lauf("test-arten", "artbestimmung")
    bericht = umgebung.settings.data_dir / str(lauf.report_path)
    bericht.unlink()
    async with db_session.session_scope() as db:
        vorher = await db.scalar(select(func.count(Job.id)))
    assert "angelegt" in await commands.reevaluate(str(lauf.id))
    assert "angelegt" in await commands.reevaluate(str(lauf.id)), "jede Neuauswertung zählt"
    await umgebung.abarbeiten()
    async with db_session.session_scope() as db:
        nachher = await db.scalar(select(func.count(Job.id)))
        neu = await db.get(ValidationRun, lauf.id)
    assert nachher == (vorher or 0) + 2
    assert neu is not None
    assert neu.status is RunStatus.SUCCEEDED
    assert neu.metrics["kennzahlen"] == lauf.metrics["kennzahlen"]
    assert bericht.is_file()
    with pytest.raises(SystemExit):
        await commands.reevaluate(str(uuid.uuid4()))


@pytest.mark.db
async def test_auftraege_gehen_den_weg_des_betriebs(umgebung: Umgebung) -> None:
    async with db_session.session_scope() as db:
        dataset = await db.scalar(select(Dataset).where(Dataset.slug == "test-blueten"))
        assert dataset is not None
        lauf = await validation_run.create(
            db, dataset=dataset, workflow="struktur", config=konfiguration(), simulator=False
        )
        kennung = lauf.id
    await run_one(umgebung.settings)
    async with db_session.session_scope() as db:
        auftraege = list(await db.scalars(select(Job).where(Job.kind == "structure")))
    # Zwei Startwerte und gespiegelt für drei Bilder, ohne Wahrheit für einen echten Worker.
    assert len(auftraege) == 9
    assert all("sim_wahrheit" not in a.params for a in auftraege)
    assert {a.params["validierung"]["variante"] for a in auftraege} == {
        "start-1",
        "start-2",
        "gespiegelt",
    }
    assert all(a.params["validierung"]["lauf"] == str(kennung) for a in auftraege)
    mit_bild = await umgebung.worker.claim(0)
    assert mit_bild is not None
    assert [e.name for e in mit_bild.inputs] == ["bild"]
    assert mit_bild.context == {}


@pytest.mark.db
async def test_falscher_pruefsatz_wird_abgewiesen(umgebung: Umgebung) -> None:
    from feldblick.errors import ValidationSetupError

    async with db_session.session_scope() as db:
        dataset = await db.scalar(select(Dataset).where(Dataset.slug == "test-kronen"))
        assert dataset is not None
        with pytest.raises(ValidationSetupError):
            await validation_run.create(
                db,
                dataset=dataset,
                workflow="artbestimmung",
                config=konfiguration(),
                simulator=True,
            )


def test_konfigurationen_gueltig_und_schema_aktuell() -> None:
    from feldblick.validation import runconfig

    namen = []
    for pfad in sorted((WURZEL / "config" / "validierung").glob("*.yaml")):
        namen.append(runconfig.load(pfad).label)
    assert namen == [
        "cpu-bioclip25@1",
        "cpu-siglip@1",
        "cpu-struktur-voll@1",
        "cpu@1",
        "gpu-struktur-voll@1",
        "standard@1",
    ]
    schema = (WURZEL / "config" / runconfig.SCHEMA_NAME).read_text(encoding="utf-8")
    assert schema == runconfig.json_schema(), "make schemata ausführen"
    with pytest.raises(ValueError, match="Startwerte"):
        RunConfig.model_validate(
            {"name": "x", "version": 1, "reason": "Prüfung", "structure": {"seeds": [1, 1]}}
        )


def test_modellvergleich_verlangt_das_modell_im_auftrag() -> None:
    """Ein Lauf mit `species.model` schickt das Modell mit, sonst wählt der Worker selbst."""
    import uuid

    from feldblick.validation import runconfig, workflows

    eintrag = DatasetItem(id=uuid.uuid4(), external_id="e-1", labels={}, license="CC0-1.0")
    vergleich = runconfig.load(WURZEL / "config" / "validierung" / "cpu-siglip.yaml")
    (auftrag,) = workflows.children("artbestimmung", eintrag, vergleich, "lauf", simulator=False)
    assert auftrag.params["model"] == "siglip2-base-patch16-224"
    assert auftrag.queue.value == "CPU"
    standard = runconfig.load(WURZEL / "config" / "validierung" / "cpu.yaml")
    (auftrag,) = workflows.children("artbestimmung", eintrag, standard, "lauf", simulator=False)
    assert "model" not in auftrag.params
    with pytest.raises(ValueError, match="pattern"):
        RunConfig.model_validate(
            {"name": "x", "version": 1, "reason": "Prüfung", "species": {"model": "../böse"}}
        )


@pytest.mark.db
async def test_kalibrierung_aus_simulatorlauf_nur_im_entwicklungsbetrieb(
    umgebung: Umgebung,
) -> None:
    from feldblick.analysis import species
    from feldblick.errors import SimulatorCalibrationError
    from feldblick.server.routes.quality import _active_calibration
    from feldblick.validation import commands

    lauf = await umgebung.lauf("test-arten", "artbestimmung")
    async with db_session.session_scope() as db:
        run = await db.get(ValidationRun, lauf.id)
        assert run is not None
        with pytest.raises(SimulatorCalibrationError):
            await commands.activate_run(db, umgebung.settings, run, "Probe im Betrieb")
        assert await _active_calibration(db, run) is None
        entwicklung = umgebung.settings.model_copy(update={"gpu_provider": "simulator"})
        fassung = await commands.activate_run(db, entwicklung, run, "Probe in der Entwicklung")
        assert fassung.examples > 0
        assert fassung.temperature > 0
        assert await _active_calibration(db, run) == fassung.version
        kalibrierung = await species.calibration_for(db, fassung.model)
        assert kalibrierung.calibrated
        assert kalibrierung.dataset["lauf"] == str(run.id)
    bild = await umgebung.lauf("test-blueten", "blueten")
    async with db_session.session_scope() as db:
        falsch = await db.get(ValidationRun, bild.id)
        assert falsch is not None
        with pytest.raises(commands.CalibrationNotPossibleError):
            await commands.activate_run(db, entwicklung, falsch, "Falscher Ablauf")
