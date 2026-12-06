"""Validierungsläufe als Aufträge auf den Workern.

Ablauf
1. `create` legt den Lauf mit Prüfsatz, Arbeitsablauf und Konfiguration an und einen Auftrag
   `validation.run` auf der Warteschlange APP.
2. `validation.run` legt je Eintrag die Analyseaufträge an (`workflows.children`). Die
   Beschreibung braucht keinen Analyse-Worker und läuft gleich hier gegen den Sprachmodell-
   Endpunkt.
3. Jedes Ergebnis wird mit `collect` als Zeile in `validation_result` übernommen, statt in die
   Fachtabellen eines Fotos zu gehen.
4. Der Takt `validation_tick` legt `validation.evaluate` an, sobald kein Auftrag des Laufs mehr
   wartet oder läuft. Die Auswertung schreibt Kennzahlen und Bericht.
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import __version__
from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.db.models import (
    CandidateList,
    CandidateListTaxon,
    Dataset,
    DatasetItem,
    Job,
    JobStatus,
    Photo,
    Queue,
    RunStatus,
    Split,
    Taxon,
    ValidationResult,
    ValidationRun,
)
from feldblick.errors import ValidationSetupError
from feldblick.jobs import queue
from feldblick.jobs.results import StoredFile
from feldblick.logs import get_logger
from feldblick.photos.storage import Storage
from feldblick.validation import evaluate, report, workflows
from feldblick.validation.runconfig import RunConfig, Workflow
from feldblick.validation.split import CALIBRATION, TEST
from feldblick.worker import app_task
from feldblick_protokoll import ResultEnvelope
from feldblick_protokoll.payloads import (
    CaptureKindPayload,
    CrownPayload,
    DetectionPayload,
    SpeciesPayload,
    StructurePayload,
)

log = get_logger("feldblick.validierung")

START = "validation.run"
EVALUATE = "validation.evaluate"
CHILD_PRIORITY = 300
MEDIA_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
MEDIA_TYPES |= {".tif": "image/tiff", ".tiff": "image/tiff"}
OPEN_STATES = (JobStatus.QUEUED, JobStatus.RUNNING)


async def create(
    db: AsyncSession,
    *,
    dataset: Dataset,
    workflow: Workflow,
    config: RunConfig,
    simulator: bool,
    created_by: uuid.UUID | None = None,
) -> ValidationRun:
    if dataset.kind not in workflows.DATASETS[workflow]:
        raise ValidationSetupError("pruefsatz_passt_nicht")
    run = ValidationRun(
        dataset_id=dataset.id,
        workflow=workflow,
        config=config.model_dump(mode="json"),
        config_version=config.label,
        status=RunStatus.QUEUED,
        simulator=simulator,
        code_version=__version__,
        created_by=created_by,
    )
    db.add(run)
    await db.flush()
    job = await queue.enqueue(
        db,
        queue=Queue.APP,
        kind=START,
        params={"lauf": str(run.id)},
        created_by=created_by,
        idempotency_key=f"{START}:{run.id}",
        max_attempts=1,
    )
    run.job_id = job.id
    await db.flush()
    return run


def split_name(item: DatasetItem) -> str:
    return TEST if item.split is Split.TEST else CALIBRATION


async def _items(db: AsyncSession, run: ValidationRun, config: RunConfig) -> list[DatasetItem]:
    items = list(
        await db.scalars(
            select(DatasetItem)
            .where(DatasetItem.dataset_id == run.dataset_id)
            .order_by(DatasetItem.external_id)
        )
    )
    if run.workflow == "struktur":
        test = [i for i in items if i.split is Split.TEST]
        items = test[: config.structure.limit]
    if run.workflow == "artbestimmung":
        # Begutachtungen ohne bestätigtes oder korrigiertes Taxon haben keine Wahrheit.
        items = [i for i in items if "taxon_key" in i.labels]
    return items


@app_task(START)
async def start(db: AsyncSession, settings: Settings, job: Job) -> dict[str, Any]:
    run = await db.get(ValidationRun, uuid.UUID(str(job.params["lauf"])), with_for_update=True)
    if run is None:
        raise ValidationSetupError("lauf_fehlt")
    config = RunConfig.model_validate(run.config)
    items = await _items(db, run, config)
    run.status = RunStatus.RUNNING
    run.started_at = await queue.db_now(db)
    if run.workflow == "beschreibung":
        await _summaries(db, settings, run, items, config)
        await enqueue_evaluation(db, run)
        return {"eintraege": len(items)}
    count = 0
    for item in items:
        for child in workflows.children(
            run.workflow,  # type: ignore[arg-type]
            item,
            config,
            str(run.id),
            simulator=run.simulator,
        ):
            await queue.enqueue(
                db,
                queue=child.queue,
                kind=child.kind,
                params=child.params,
                seed=child.seed,
                priority=CHILD_PRIORITY,
                parent_id=job.id,
                created_by=run.created_by,
                idempotency_key=f"validierung:{run.id}:{item.id}:{child.variant}",
            )
            count += 1
    if count == 0:
        await enqueue_evaluation(db, run)
    return {"eintraege": len(items), "auftraege": count}


# --- Eingaben für die Worker ---------------------------------------------------------------


def _inside(root: Path, path: Path) -> bool:
    return path.resolve().is_relative_to(root.resolve())


def _mirror(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as image:
        image.load()
        mirrored = ImageOps.mirror(ImageOps.exif_transpose(image).convert("RGB"))
    temporary = target.with_suffix(".teil")
    mirrored.save(temporary, format="PNG")
    temporary.replace(target)


async def input_image(
    db: AsyncSession, settings: Settings, job: Job
) -> tuple[Path, str, str | None] | None:
    """Bilddatei eines Validierungsauftrags mit Medientyp und bekannter Prüfsumme."""
    link = workflows.link_of(job.params)
    if link is None:
        return None
    item = await db.get(DatasetItem, uuid.UUID(link["eintrag"]))
    dataset = await db.get(Dataset, item.dataset_id) if item else None
    if item is None or dataset is None:
        return None
    if item.photo_id is not None and "datei" not in item.labels:
        # Einträge aus der Begutachtung zeigen auf das Foto im System.
        photo = await db.get(Photo, item.photo_id)
        if photo is None:
            return None
        original = Storage(settings.data_dir).original_path(photo.storage_key)
        return original, photo.media_type, photo.sha256
    if "datei" not in item.labels:
        return None
    root = settings.datasets_root
    path = root / dataset.slug / str(item.labels["datei"])
    if not _inside(root, path) or not await asyncio.to_thread(path.is_file):
        return None
    if not job.params.get("spiegeln"):
        return path, MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"), item.sha256
    target = settings.data_dir / "validierung" / "gespiegelt" / f"{item.id}.png"
    if not await asyncio.to_thread(target.exists):
        await asyncio.to_thread(_mirror, path, target)
    return target, "image/png", None


# --- Übernahme der Ergebnisse -----------------------------------------------------------------


def _megapixel(path: Path) -> float:
    with Image.open(path) as image:
        width, height = image.size
    return width * height / 1e6


def prediction(
    envelope: ResultEnvelope, stored: dict[str, StoredFile], data_dir: Path
) -> dict[str, Any]:
    payload = envelope.payload
    result: dict[str, Any] = {
        "geraet": envelope.device,
        "modell": {"name": envelope.model.name, "revision": envelope.model.revision},
    }
    if isinstance(payload, SpeciesPayload):
        result |= {
            "keys": [s.taxon_key for s in payload.scores],
            "werte": [s.score for s in payload.scores],
        }
    elif isinstance(payload, CaptureKindPayload):
        result |= {"werte": dict(payload.scores)}
    elif isinstance(payload, DetectionPayload | CrownPayload):
        items = payload.detections if isinstance(payload, DetectionPayload) else payload.crowns
        result |= {
            "rahmen": [[i.box.x0, i.box.y0, i.box.x1, i.box.y1, i.score] for i in items],
            "bildgroesse": list(payload.image_size) if payload.image_size else None,
        }
    elif isinstance(payload, StructurePayload):
        name = payload.files.get("clusters")
        stored_file = stored.get(name) if name else None
        result |= {
            "clusterkarte": str(stored_file.path.relative_to(data_dir)) if stored_file else None,
            "cluster": len(payload.clusters),
            "qualitaet": payload.quality,
            "arbeitsgroesse": list(payload.working_size) if payload.working_size else None,
        }
    return result


def _correct(workflow: str, expected: dict[str, Any], predicted: dict[str, Any]) -> bool | None:
    if workflow == "artbestimmung" and predicted.get("keys"):
        best = max(range(len(predicted["werte"])), key=lambda i: predicted["werte"][i])
        return int(predicted["keys"][best]) == int(expected["taxon_key"])
    if workflow == "bildzuordnung":
        values: dict[str, float] = predicted["werte"]
        return bool(max(values, key=lambda k: values[k]) == expected["klasse"])
    return None


async def collect(
    db: AsyncSession,
    settings: Settings,
    job: Job,
    envelope: ResultEnvelope,
    stored: dict[str, StoredFile],
) -> None:
    link = workflows.link_of(job.params)
    assert link is not None
    run = await db.get(ValidationRun, uuid.UUID(link["lauf"]))
    item = await db.get(DatasetItem, uuid.UUID(link["eintrag"]))
    if run is None or item is None:
        return
    predicted = prediction(envelope, stored, settings.data_dir) | {
        "variante": link["variante"],
        "gpu_s": envelope.gpu_seconds,
    }
    if run.workflow == "struktur":
        found = await input_image(db, settings, job)
        if found is not None:
            predicted["megapixel"] = round(await asyncio.to_thread(_megapixel, found[0]), 4)
    expected = workflows.expected(run.workflow, item)
    db.add(
        ValidationResult(
            run_id=run.id,
            item_id=item.id,
            external_id=item.external_id,
            expected=expected | {"teil": split_name(item)},
            predicted=predicted,
            correct=_correct(run.workflow, expected, predicted),
            runtime_ms=round(envelope.runtime_seconds * 1000, 3),
        )
    )
    await db.flush()
    await _progress(db, run)


async def _progress(db: AsyncSession, run: ValidationRun) -> None:
    if run.job_id is None:
        return
    total, finished = (
        await db.execute(
            select(
                func.count(Job.id),
                func.count(Job.id).filter(Job.status.not_in(OPEN_STATES)),
            ).where(Job.parent_id == run.job_id)
        )
    ).one()
    run.progress = round((finished + 1) / total, 4) if total else 1.0


# --- Beschreibung ohne Analyse-Worker -----------------------------------------------------------


async def _summaries(
    db: AsyncSession,
    settings: Settings,
    run: ValidationRun,
    items: list[DatasetItem],
    config: RunConfig,
) -> None:
    from feldblick.analysis import species
    from feldblick.llm.client import LlmClient
    from feldblick.summary.generate import compose
    from feldblick.summary.package import Package, known_genera

    instance = await species.instance_settings(db)
    genera = await known_genera(db)
    async with LlmClient(settings) as llm:
        for item in items:
            package = Package.from_json(item.labels["paket"])
            for language in config.summary.languages:
                composed = await compose(
                    llm, package, language, instance.summary, genera | package.genera()
                )
                db.add(
                    ValidationResult(
                        run_id=run.id,
                        item_id=item.id,
                        external_id=f"{item.external_id}:{language}",
                        expected=workflows.expected("beschreibung", item)
                        | {"teil": split_name(item), "sprache": language},
                        predicted={
                            "text": composed.body,
                            "saetze": composed.rows,
                            "bericht": composed.report,
                            "fester_hinweis": not composed.report.get("ausreichend", True),
                            "modell": composed.model,
                            "geraet": "sprachmodell",
                        },
                        runtime_ms=round(composed.seconds * 1000, 3),
                    )
                )
    await db.flush()


# --- Takt und Auswertung -------------------------------------------------------------------------


async def enqueue_evaluation(db: AsyncSession, run: ValidationRun, *, again: bool = False) -> None:
    """Legt die Auswertung eines Laufs an. Mit `again` eine weitere, etwa nach einer Änderung
    der Auswertung, die Ergebnisse der Aufträge bleiben dieselben."""
    key = f"{EVALUATE}:{run.id}"
    if again:
        key = f"{key}:{uuid.uuid4().hex}"
    await queue.enqueue(
        db,
        queue=Queue.APP,
        kind=EVALUATE,
        params={"lauf": str(run.id)},
        idempotency_key=key,
        created_by=run.created_by,
        max_attempts=1,
    )


async def validation_tick(settings: Settings) -> None:
    """Legt die Auswertung an, sobald kein Auftrag eines laufenden Laufs mehr offen ist."""
    async with db_session.session_scope() as db:
        runs = list(
            await db.scalars(
                select(ValidationRun).where(
                    ValidationRun.status == RunStatus.RUNNING,
                    ValidationRun.workflow != "beschreibung",
                    ValidationRun.job_id.is_not(None),
                )
            )
        )
        for run in runs:
            parent = await db.get(Job, run.job_id)
            if parent is None or parent.status is not JobStatus.SUCCEEDED:
                continue
            open_jobs = await db.scalar(
                select(func.count(Job.id)).where(
                    Job.parent_id == run.job_id, Job.status.in_(OPEN_STATES)
                )
            )
            if not open_jobs:
                await enqueue_evaluation(db, run)


async def rows_of(db: AsyncSession, run: ValidationRun) -> list[evaluate.Row]:
    results = list(
        await db.scalars(
            select(ValidationResult)
            .where(ValidationResult.run_id == run.id)
            .order_by(ValidationResult.external_id, ValidationResult.id)
        )
    )
    return [
        evaluate.Row(
            external_id=r.external_id,
            split=str(r.expected.get("teil", TEST)),
            expected=r.expected,
            predicted=r.predicted,
            runtime_s=r.runtime_ms / 1000 if r.runtime_ms is not None else None,
            device=r.predicted.get("geraet"),
            gpu_s=float(r.predicted.get("gpu_s") or 0.0),
            variant=str(r.predicted.get("variante", workflows.BASE)),
        )
        for r in results
    ]


async def taxonomy_for(
    db: AsyncSession, rows: list[evaluate.Row], candidate_list: str | None = None
) -> evaluate.Taxonomy:
    """Namen und Ränge der vorkommenden Arten. Mit `candidate_list` auch die Zahl der
    Fundmeldungen je Art aus der Kandidatenliste, für die Abdeckung bei seltenen Arten."""
    keys = {int(k) for r in rows for k in r.predicted.get("keys", [])}
    keys |= {int(r.expected["taxon_key"]) for r in rows if "taxon_key" in r.expected}
    found = evaluate.Taxonomy()
    for taxon in await db.scalars(select(Taxon).where(Taxon.gbif_key.in_(keys))):
        assert taxon.gbif_key is not None
        found.names[taxon.gbif_key] = taxon.canonical_name
        found.genus[taxon.gbif_key] = taxon.genus
        found.family[taxon.gbif_key] = taxon.family
    for row in rows:
        key = int(row.expected.get("taxon_key", 0))
        if key and key not in found.names and row.expected.get("name"):
            found.names[key] = str(row.expected["name"])
            found.genus[key] = row.expected.get("gattung")
            found.family[key] = row.expected.get("familie")
    if candidate_list:
        counts = await db.execute(
            select(Taxon.gbif_key, CandidateListTaxon.occurrence_count)
            .join(CandidateListTaxon, CandidateListTaxon.taxon_id == Taxon.id)
            .join(CandidateList, CandidateList.id == CandidateListTaxon.list_id)
            .where(CandidateList.slug == candidate_list)
        )
        found.occurrences = {int(k): int(n) for k, n in counts if k is not None}
    return found


def _label_map(data_dir: Path) -> Any:
    import numpy as np

    def read(row: evaluate.Row) -> np.ndarray:
        with Image.open(data_dir / str(row.predicted["clusterkarte"])) as image:
            return np.asarray(image)

    return read


async def compute(
    db: AsyncSession, settings: Settings, run: ValidationRun, config: RunConfig
) -> dict[str, Any]:
    rows = await rows_of(db, run)
    failed = 0
    if run.job_id is not None:
        failed = int(
            await db.scalar(
                select(func.count(Job.id)).where(
                    Job.parent_id == run.job_id,
                    Job.status.in_((JobStatus.FAILED, JobStatus.CANCELLED)),
                )
            )
            or 0
        )
    # Die Kennzahlen rechnen in einem Thread. So läuft der Herzschlag des Auftrags weiter, auch
    # wenn ein großer Prüfsatz Minuten braucht.
    values: dict[str, Any]
    if run.workflow == "artbestimmung":
        priors = None
        if config.species.prior:
            from feldblick.validation.prior import priors_for

            priors = await priors_for(db, settings, rows, config.species.candidate_list)
        values = await asyncio.to_thread(
            evaluate.species,
            rows,
            await taxonomy_for(db, rows, config.species.candidate_list),
            config.species.levels,
            priors,
            config.species.prior_weights,
        )
    elif run.workflow == "bildzuordnung":
        values = await asyncio.to_thread(evaluate.capture_kind, rows)
    elif run.workflow in ("kronen", "blueten"):
        section = config.crowns if run.workflow == "kronen" else config.flowers
        values = await asyncio.to_thread(evaluate.boxes, rows, section.iou)
    elif run.workflow == "struktur":
        values = await asyncio.to_thread(evaluate.structure, rows, _label_map(settings.data_dir))
    else:
        values = await asyncio.to_thread(evaluate.summary, rows)
    models = sorted(
        {
            f"{r.predicted['modell']['name']}@{r.predicted['modell']['revision']}"
            for r in rows
            if isinstance(r.predicted.get("modell"), dict)
        }
        | {str(r.predicted["modell"]) for r in rows if isinstance(r.predicted.get("modell"), str)}
    )
    return {
        "ablauf": run.workflow,
        "ergebnisse": len(rows),
        "fehlgeschlagen": failed,
        "modelle": models,
        "kennzahlen": values,
        "laufzeit": evaluate.runtime_and_cost(rows, settings.gpu_price_eur_hour),
    }


@app_task(EVALUATE)
async def evaluate_run(db: AsyncSession, settings: Settings, job: Job) -> dict[str, Any]:
    run = await db.get(ValidationRun, uuid.UUID(str(job.params["lauf"])), with_for_update=True)
    if run is None:
        raise ValidationSetupError("lauf_fehlt")
    dataset = await db.get(Dataset, run.dataset_id) if run.dataset_id else None
    config = RunConfig.model_validate(run.config)
    values = await compute(db, settings, run, config)
    run.hardware = {
        "geraete": sorted(values["laufzeit"]["je_geraet"]),
    } | dict(run.hardware or {})
    run.metrics = values
    run.progress = 1.0
    run.finished_at = await queue.db_now(db)
    run.status = RunStatus.SUCCEEDED if values["ergebnisse"] else RunStatus.FAILED
    folder = settings.data_dir / "validierung" / str(run.id)
    path = await asyncio.to_thread(report.write, run, dataset, folder)
    run.report_path = str(path.relative_to(settings.data_dir))
    await db.flush()
    log.info(
        "validierung_fertig",
        extra={"lauf": str(run.id), "ablauf": run.workflow, "ergebnisse": values["ergebnisse"]},
    )
    return {"lauf": str(run.id), "status": run.status.value}
