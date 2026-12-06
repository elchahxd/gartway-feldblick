"""Qualität: Prüfsätze, Validierungsläufe, Fehlerbeispiele, Reifegrad und Dokumente.

Läufe werden über `feldblick.validation.run.create` angelegt wie über die Kommandozeile. Die
Art der Prüfung (Simulator, CPU, GPU) leitet `report.kind_of_check` aus dem Lauf und den
gemeldeten Modellen ab, nie aus einer Angabe der Oberfläche.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import FileResponse
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.analysis import species
from feldblick.auth.sessions import Principal
from feldblick.db.models import (
    Dataset,
    DatasetItem,
    ModelRegistry,
    RunStatus,
    TrlAssessment,
    ValidationRun,
    Worker,
)
from feldblick.errors import NotFoundError, ValidationFailedError
from feldblick.server.deps import (
    Access,
    ApiScope,
    AppSettings,
    CurrentPrincipal,
    DbSession,
    access,
    can_access_project,
)
from feldblick.server.paging import MAX_OFFSET, page_headers, total
from feldblick.taxa.names import vernacular
from feldblick.validation import commands, maturity, report, runconfig, workflows
from feldblick.validation import run as validation_run
from feldblick.validation.runconfig import Workflow

router = APIRouter(prefix="/api/v1/quality", tags=["Qualität"])

REPO = Path(__file__).resolve().parents[5]
THUMBNAIL_EDGE = 480
# Ein Analyse-Worker gilt als verbunden, wenn sein letzter Herzschlag so jung ist.
CONNECTED = timedelta(minutes=5)
SIMULATOR_MODEL = "feldblick-simulator"


def repo_path(*parts: str) -> Path:
    """Pfad im Arbeitsverzeichnis, sonst neben dem Quellbaum (wie die Regeldateien)."""
    here = Path.cwd().joinpath(*parts)
    return here if here.exists() else REPO.joinpath(*parts)


# --- Antworten ---------------------------------------------------------------------------------


class DatasetRef(BaseModel):
    id: str
    slug: str
    name: str
    version: str
    kind: str


class DatasetInfo(DatasetRef):
    item_count: int
    licenses: dict[str, int]
    splits: dict[str, int]
    project_id: str | None
    created_at: datetime
    datasheet: str | None = Field(description="Pfad des Datenblatts unter docs/, falls vorhanden")
    workflows: list[str]


class DatasetDetail(DatasetInfo):
    sources: dict[str, int]
    creators: int
    classes: int
    runs: int


class Headline(BaseModel):
    key: str
    value: float | None
    low: float | None
    high: float | None


class RunSummary(BaseModel):
    id: str
    workflow: str
    status: str
    progress: float
    dataset: DatasetRef | None
    config_version: str
    check: str = Field(description="Art der Prüfung, Simulator, CPU, GPU oder Sprachmodell")
    simulator: bool
    results: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    headline: Headline | None


class RunDetail(RunSummary):
    config: dict[str, Any]
    hardware: dict[str, Any]
    code_version: str | None
    metrics: dict[str, Any]
    report: str | None
    taxon_names: dict[str, dict[str, str | None]] = Field(
        default_factory=dict, description="Volksnamen zu den Namen der Verwechslungen"
    )
    calibration_version: int | None = Field(
        default=None, description="Aktive Fassung der Kalibrierung, die aus diesem Lauf stammt"
    )


class CalibrationRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500, description="Grund für die neue Fassung")


class CalibrationResult(BaseModel):
    model: str
    version: int
    temperature: float
    examples: int


async def _active_calibration(db: AsyncSession, run: ValidationRun) -> int | None:
    """Fassung der aktiven Kalibrierung, wenn sie aus diesem Lauf übernommen wurde."""
    if run.workflow != "artbestimmung":
        return None
    for entry in await db.scalars(
        select(ModelRegistry).where(ModelRegistry.task == species.TASK, ModelRegistry.active)
    ):
        if (entry.config or {}).get("dataset", {}).get("lauf") == str(run.id):
            return entry.config_version
    return None


def _confused_names(value: Any) -> set[str]:
    """Wissenschaftliche Namen aus allen Verwechslungen in den Kennzahlen."""
    if isinstance(value, dict):
        own = {value[k] for k in ("richtig", "vorhergesagt") if isinstance(value.get(k), str)}
        return own.union(*(_confused_names(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_confused_names(v) for v in value))
    return set()


class GalleryItem(BaseModel):
    entry: str
    item_id: str | None
    expected: Any
    predicted: Any
    probability: float | None
    in_set: bool | None
    creator: str | None
    license: str | None
    source: str | None
    source_dataset: str | None
    media_url: str | None
    image: bool


class ConfigInfo(BaseModel):
    name: str
    version: int
    label: str
    reason: str
    file: str


class WorkflowInfo(BaseModel):
    workflow: str
    dataset_kinds: list[str]


class Options(BaseModel):
    workflows: list[WorkflowInfo]
    datasets: list[DatasetRef]
    configs: list[ConfigInfo]
    simulator_connected: bool


class RunRequest(BaseModel):
    dataset_id: uuid.UUID
    workflow: Workflow
    config: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9][a-z0-9-]*$")
    simulator: bool = Field(
        default=False,
        description="Der Simulator nutzt die Labels des Prüfsatzes für eine feste Trefferquote.",
    )


class EvidenceView(BaseModel):
    kind: str
    target: str
    description: str
    check: str | None
    dataset_kind: str | None
    run_id: str | None = Field(description="Lauf in dieser Instanz, falls vorhanden")
    document: str | None = Field(description="Dokument unter docs/, falls vorhanden")


class MaturityVersion(BaseModel):
    version: int
    level: int
    assessed_at: datetime


class MaturityView(BaseModel):
    workflow: str
    level: int
    ceiling: int
    next_requirement: str
    rationale: str
    evidence: list[EvidenceView]
    missing: list[str]
    risks: list[str]
    assessed_at: datetime
    version: int
    history: list[MaturityVersion]


class DocumentView(BaseModel):
    path: str
    title: str
    text: str


# --- Hilfen ------------------------------------------------------------------------------------


def _ref(dataset: Dataset | None) -> DatasetRef | None:
    if dataset is None:
        return None
    return DatasetRef(
        id=str(dataset.id),
        slug=dataset.slug,
        name=dataset.name,
        version=dataset.version,
        kind=dataset.kind.value,
    )


async def _visible(db: AsyncSession, principal: Principal, dataset: Dataset | None) -> bool:
    """Allgemeine Prüfsätze sieht jede Person. Prüfsätze eines Projekts nur dessen Mitglieder."""
    if dataset is None or dataset.project_id is None:
        return True
    return await can_access_project(db, principal, dataset.project_id)


async def _datasets(db: AsyncSession, principal: Principal) -> list[Dataset]:
    rows = await db.scalars(select(Dataset).order_by(Dataset.slug, Dataset.version.desc()))
    return [d for d in rows if await _visible(db, principal, d)]


async def _dataset(db: AsyncSession, principal: Principal, dataset_id: uuid.UUID) -> Dataset:
    dataset = await db.get(Dataset, dataset_id)
    if dataset is None or not await _visible(db, principal, dataset):
        raise NotFoundError()
    return dataset


def _datasheet(slug: str) -> str | None:
    path = repo_path("docs", "validierung", "pruefsaetze", f"{slug}.md")
    return f"docs/validierung/pruefsaetze/{slug}.md" if path.is_file() else None


def _workflows_for(kind: str) -> list[str]:
    return [w for w, kinds in workflows.DATASETS.items() if kind in {k.value for k in kinds}]


async def _splits(db: AsyncSession, dataset_id: uuid.UUID) -> dict[str, int]:
    rows = await db.execute(
        select(DatasetItem.split, func.count())
        .where(DatasetItem.dataset_id == dataset_id)
        .group_by(DatasetItem.split)
    )
    return {split.value: int(count) for split, count in rows.all()}


async def _info(db: AsyncSession, dataset: Dataset) -> dict[str, Any]:
    return {
        **_ref(dataset).model_dump(),  # type: ignore[union-attr]
        "item_count": dataset.item_count,
        "licenses": {str(k): int(v) for k, v in (dataset.licenses or {}).items()},
        "splits": await _splits(db, dataset.id),
        "project_id": str(dataset.project_id) if dataset.project_id else None,
        "created_at": dataset.created_at,
        "datasheet": _datasheet(dataset.slug),
        "workflows": _workflows_for(dataset.kind.value),
    }


def _ci(block: Any) -> tuple[float | None, float | None]:
    if isinstance(block, dict):
        return block.get("unten"), block.get("oben")
    return None, None


def headline(run: ValidationRun) -> Headline | None:
    """Leitkennzahl eines Laufs mit Intervall."""
    values = (run.metrics or {}).get("kennzahlen") or {}
    if not values:
        return None
    if run.workflow == "artbestimmung":
        key, value, block = "top1", values.get("top1"), values.get("top1_ki")
    elif run.workflow == "bildzuordnung":
        key, value, block = "genauigkeit", values.get("genauigkeit"), values.get("genauigkeit_ki")
    elif run.workflow in ("kronen", "blueten"):
        per_iou = values.get("iou") or {}
        main = per_iou[max(per_iou)] if per_iou else {}
        key, value, block = "f1", main.get("f1"), main.get("f1_ki")
    elif run.workflow == "struktur":
        key, value, block = "ari_startwerte", values.get("ari_startwerte_mittel"), None
    else:
        key, value, block = "belegquote", values.get("belegquote"), None
    low, high = _ci(block)
    return Headline(key=key, value=value, low=low, high=high)


def _summary(run: ValidationRun, dataset: Dataset | None) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "workflow": run.workflow,
        "status": run.status.value,
        "progress": float(run.progress or 0),
        "dataset": _ref(dataset),
        "config_version": run.config_version,
        "check": report.kind_of_check(run),
        "simulator": report.simulated(run),
        "results": int((run.metrics or {}).get("ergebnisse") or 0),
        "created_at": run.created_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "headline": headline(run),
    }


def run_summary(run: ValidationRun, dataset: Dataset | None) -> RunSummary:
    return RunSummary(**_summary(run, dataset))


async def _run(db: AsyncSession, principal: Principal, run_id: uuid.UUID) -> ValidationRun:
    run = await db.get(ValidationRun, run_id)
    if run is None:
        raise NotFoundError()
    dataset = await db.get(Dataset, run.dataset_id) if run.dataset_id else None
    if not await _visible(db, principal, dataset):
        raise NotFoundError()
    return run


def _config_files() -> list[tuple[Path, runconfig.RunConfig]]:
    folder = repo_path("config", "validierung")
    found = []
    for path in sorted(folder.glob("*.yaml")):
        try:
            found.append((path, runconfig.load(path)))
        except (OSError, ValueError):
            continue
    return found


def _is_simulator(capabilities: dict[str, Any]) -> bool:
    models = capabilities.get("models") or {}
    return not models or SIMULATOR_MODEL in models


def _thumbnail(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as image:
        image.draft("RGB", (THUMBNAIL_EDGE * 2, THUMBNAIL_EDGE * 2))
        picture = ImageOps.exif_transpose(image).convert("RGB")
        picture.thumbnail((THUMBNAIL_EDGE, THUMBNAIL_EDGE))
        temporary = target.with_suffix(".teil")
        picture.save(temporary, format="JPEG", quality=82)
    temporary.replace(target)


def _document_path(path: str) -> Path:
    """Nur Markdown und SVG unter docs/, ohne Sprünge aus dem Verzeichnis."""
    root = repo_path("docs").resolve()
    if not path.startswith("docs/") or Path(path).suffix.lower() not in (".md", ".svg"):
        raise NotFoundError()
    target = (root.parent / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise NotFoundError()
    return target


# --- Prüfsätze ---------------------------------------------------------------------------------


@router.get("/datasets", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def list_datasets(principal: CurrentPrincipal, db: DbSession) -> list[DatasetInfo]:
    """Geladene Prüfsätze mit Größe, Lizenzen und Aufteilung."""
    return [DatasetInfo(**await _info(db, d)) for d in await _datasets(db, principal)]


@router.get("/datasets/{dataset_id}", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def get_dataset(
    dataset_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> DatasetDetail:
    """Ein Prüfsatz mit Quellen, Zahl der Urheber und Klassen und Verweis auf das Datenblatt."""
    dataset = await _dataset(db, principal, dataset_id)
    items = (
        await db.execute(
            select(DatasetItem.source, DatasetItem.creator, DatasetItem.labels).where(
                DatasetItem.dataset_id == dataset.id
            )
        )
    ).all()
    classes = {
        str(labels.get("taxon_key") or labels.get("klasse") or "")
        for _, _, labels in items
        if labels.get("taxon_key") or labels.get("klasse")
    }
    runs = await db.scalar(
        select(func.count(ValidationRun.id)).where(ValidationRun.dataset_id == dataset.id)
    )
    return DatasetDetail(
        **await _info(db, dataset),
        sources=dict(Counter(source for source, _, _ in items).most_common()),
        creators=len({creator for _, creator, _ in items if creator}),
        classes=len(classes),
        runs=int(runs or 0),
    )


class SampleItem(BaseModel):
    id: str
    entry: str
    split: str
    label: str
    license: str
    creator: str | None
    source: str
    image: bool


@router.get(
    "/datasets/{dataset_id}/items", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def dataset_items(
    dataset_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=48)] = 12,
) -> list[SampleItem]:
    """Feste Stichprobe von Einträgen über alle Klassen, für die Ansicht eines Prüfsatzes."""
    dataset = await _dataset(db, principal, dataset_id)
    items = await db.scalars(
        select(DatasetItem)
        .where(DatasetItem.dataset_id == dataset.id)
        .order_by(func.md5(DatasetItem.external_id))
        .limit(limit)
    )
    return [
        SampleItem(
            id=str(i.id),
            entry=i.external_id,
            split=i.split.value,
            label=str(
                i.labels.get("name") or i.labels.get("klasse") or i.labels.get("taxon_key") or ""
            ),
            license=i.license,
            creator=i.creator,
            source=i.source,
            image=bool(i.labels.get("datei")),
        )
        for i in items
    ]


@router.get(
    "/items/{item_id}/image",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
    response_class=FileResponse,
)
async def item_image(
    item_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> FileResponse:
    """Vorschaubild eines Prüfsatzeintrags mit höchstens 480 Pixeln Kantenlänge."""
    item = await db.get(DatasetItem, item_id)
    dataset = await db.get(Dataset, item.dataset_id) if item else None
    if item is None or dataset is None or not await _visible(db, principal, dataset):
        raise NotFoundError()
    name = item.labels.get("datei")
    root = settings.datasets_root.resolve()
    source = (root / dataset.slug / str(name)).resolve() if name else None
    if source is None or not source.is_relative_to(root) or not source.is_file():
        raise NotFoundError()
    target = settings.data_dir / "validierung" / "vorschau" / f"{item.id}.jpg"
    if not target.exists():
        await asyncio.to_thread(_thumbnail, source, target)
    return FileResponse(
        target, media_type="image/jpeg", headers={"cache-control": "private, max-age=86400"}
    )


# --- Läufe -------------------------------------------------------------------------------------


@router.get("/options", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def run_options(principal: CurrentPrincipal, db: DbSession) -> Options:
    """Arbeitsabläufe, passende Prüfsätze und Konfigurationen für einen neuen Lauf."""
    recent = await db.scalars(select(Worker).where(Worker.last_seen_at >= func.now() - CONNECTED))
    # Ein Worker ohne Modellangabe nimmt jeden Auftrag an. So arbeitet nach dem Protokoll nur
    # der Simulator, ein Analyse-Worker meldet immer seine Modelle mit Revision.
    simulator = any(_is_simulator(w.capabilities or {}) for w in recent)
    return Options(
        workflows=[
            WorkflowInfo(workflow=w, dataset_kinds=sorted(k.value for k in kinds))
            for w, kinds in workflows.DATASETS.items()
        ],
        datasets=[r for d in await _datasets(db, principal) if (r := _ref(d)) is not None],
        configs=[
            ConfigInfo(
                name=c.name,
                version=c.version,
                label=c.label,
                reason=c.reason,
                file=f"config/validierung/{path.name}",
            )
            for path, c in _config_files()
        ],
        simulator_connected=simulator,
    )


@router.get("/runs", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def list_runs(
    request: Request,
    response: Response,
    principal: CurrentPrincipal,
    db: DbSession,
    workflow: Workflow | None = None,
    dataset_id: uuid.UUID | None = None,
    status: Literal["QUEUED", "RUNNING", "SUCCEEDED", "FAILED"] | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> list[RunSummary]:
    """Validierungsläufe, neueste zuerst, mit Leitkennzahl und Art der Prüfung."""
    visible = [d.id for d in await _datasets(db, principal)]
    query = select(ValidationRun).where(ValidationRun.dataset_id.in_(visible))
    if workflow:
        query = query.where(ValidationRun.workflow == workflow)
    if dataset_id:
        query = query.where(ValidationRun.dataset_id == dataset_id)
    if status:
        query = query.where(ValidationRun.status == RunStatus(status))
    page_headers(request, response, await total(db, query), limit, offset)
    runs = list(
        await db.scalars(
            query.order_by(ValidationRun.created_at.desc(), ValidationRun.id)
            .limit(limit)
            .offset(offset)
        )
    )
    datasets = {d.id: d for d in await db.scalars(select(Dataset).where(Dataset.id.in_(visible)))}
    return [RunSummary(**_summary(r, datasets.get(r.dataset_id))) for r in runs]  # type: ignore[arg-type]


@router.post(
    "/runs",
    status_code=201,
    dependencies=[access(Access.ADMIN, ApiScope.JOBS)],
)
async def start_run(body: RunRequest, principal: CurrentPrincipal, db: DbSession) -> RunSummary:
    """Legt einen Validierungslauf an. Er läuft über die Warteschlange wie jeder Auftrag."""
    dataset = await _dataset(db, principal, body.dataset_id)
    found = {c.name: c for _, c in _config_files()}
    config = found.get(body.config)
    if config is None:
        raise ValidationFailedError(fields=["config"])
    if dataset.kind not in workflows.DATASETS[body.workflow]:
        raise ValidationFailedError(fields=["workflow"])
    run = await validation_run.create(
        db,
        dataset=dataset,
        workflow=body.workflow,
        config=config,
        simulator=body.simulator,
        created_by=principal.account_id,
    )
    await audit.record(
        db,
        actor=principal.account_id,
        action="validierung.lauf_angelegt",
        object_type="validation_run",
        object_id=run.id,
        after={
            "pruefsatz": f"{dataset.slug}@{dataset.version}",
            "ablauf": body.workflow,
            "konfiguration": config.label,
            "simulator": body.simulator,
        },
    )
    await db.refresh(run)
    return RunSummary(**_summary(run, dataset))


@router.get("/runs/{run_id}", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def get_run(run_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> RunDetail:
    """Ein Lauf mit Konfiguration, Hardware, Codeversion und allen Kennzahlen."""
    run = await _run(db, principal, run_id)
    dataset = await db.get(Dataset, run.dataset_id) if run.dataset_id else None
    return RunDetail(
        **_summary(run, dataset),
        config=run.config or {},
        hardware=run.hardware or {},
        code_version=run.code_version,
        metrics=run.metrics or {},
        report=run.report_path,
        taxon_names=await vernacular(db, _confused_names(run.metrics or {})),
        calibration_version=await _active_calibration(db, run),
    )


@router.post(
    "/runs/{run_id}/calibration",
    status_code=201,
    dependencies=[access(Access.ADMIN, ApiScope.JOBS)],
)
async def adopt_calibration(
    run_id: uuid.UUID,
    body: CalibrationRequest,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
) -> CalibrationResult:
    """Übernimmt Temperatur und Konformitätswerte aus dem Kalibrierteil als aktive Fassung.

    Neue Artbestimmungen rechnen danach mit dieser Fassung. Ein Lauf gegen den Simulator lässt
    sich nur im Entwicklungsbetrieb übernehmen."""
    run = await _run(db, principal, run_id)
    done = await commands.activate_run(db, settings, run, body.reason)
    await audit.record(
        db,
        actor=principal.account_id,
        action="validierung.kalibrierung_uebernommen",
        object_type="validation_run",
        object_id=run.id,
        after={
            "modell": done.model,
            "fassung": done.version,
            "temperatur": round(done.temperature, 4),
            "beispiele": done.examples,
            "grund": body.reason,
        },
    )
    return CalibrationResult(
        model=done.model,
        version=done.version,
        temperature=round(done.temperature, 4),
        examples=done.examples,
    )


@router.get("/runs/{run_id}/errors", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def run_errors(
    run_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> list[GalleryItem]:
    """Fehlerbeispiele des Prüfteils mit Urheber, Lizenz und Quelle des Bildes."""
    run = await _run(db, principal, run_id)
    errors = ((run.metrics or {}).get("kennzahlen") or {}).get("fehler") or []
    if not errors or run.dataset_id is None:
        return []
    ids = [str(e["eintrag"]) for e in errors]
    items = {
        i.external_id: i
        for i in await db.scalars(
            select(DatasetItem).where(
                DatasetItem.dataset_id == run.dataset_id, DatasetItem.external_id.in_(ids)
            )
        )
    }
    gallery = []
    for error in errors:
        item = items.get(str(error["eintrag"]))
        gallery.append(
            GalleryItem(
                entry=str(error["eintrag"]),
                item_id=str(item.id) if item else None,
                expected=error.get("erwartet"),
                predicted=error.get("vorhergesagt", error.get("gefunden")),
                probability=error.get("wahrscheinlichkeit"),
                in_set=error.get("in_menge"),
                creator=item.creator if item else None,
                license=item.license if item else None,
                source=item.source if item else None,
                source_dataset=item.source_dataset if item else None,
                media_url=item.media_url if item else None,
                image=bool(item and item.labels.get("datei")),
            )
        )
    return gallery


# --- Reifegrad und Dokumente -------------------------------------------------------------------


def _evidence(entry: dict[str, Any], runs: set[str]) -> EvidenceView:
    kind = str(entry.get("art"))
    target = str(entry.get("ziel"))
    run_id = None
    document = None
    if kind == "lauf":
        meta = repo_path(*target.split("/"), "lauf.json")
        if meta.is_file():
            run_id = str(json.loads(meta.read_text(encoding="utf-8")).get("lauf") or "") or None
        if run_id not in runs:
            run_id = None
        if repo_path(*target.split("/"), "bericht.md").is_file():
            document = f"{target}/bericht.md"
    elif kind == "dokument" and target.endswith(".md") and target.startswith("docs/"):
        document = target if repo_path(*target.split("/")).is_file() else None
    return EvidenceView(
        kind=kind,
        target=target,
        description=str(entry.get("beschreibung", "")),
        check=entry.get("pruefung"),
        dataset_kind=entry.get("pruefsatz_art"),
        run_id=run_id,
        document=document,
    )


@router.get("/maturity", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def get_maturity(db: DbSession) -> list[MaturityView]:
    """Reifegrad je Arbeitsablauf in der neuesten Fassung mit Nachweisen und Verlauf."""
    rows = list(
        await db.scalars(
            select(TrlAssessment).order_by(TrlAssessment.workflow, TrlAssessment.version.desc())
        )
    )
    runs = {str(r) for r in await db.scalars(select(ValidationRun.id))}
    grouped: dict[str, list[TrlAssessment]] = {}
    for row in rows:
        grouped.setdefault(row.workflow, []).append(row)
    order = {name: index for index, name in enumerate(maturity.WORKFLOWS)}
    views = []
    for workflow, versions in sorted(grouped.items(), key=lambda kv: order.get(kv[0], 99)):
        latest = versions[0]
        evidence = [maturity.Evidence.model_validate(e) for e in latest.evidence]
        ceiling, requirement = maturity.ceiling(tuple(evidence))
        views.append(
            MaturityView(
                workflow=workflow,
                level=latest.level,
                ceiling=ceiling,
                next_requirement=requirement,
                rationale=latest.rationale,
                evidence=[_evidence(e, runs) for e in latest.evidence],
                missing=[str(m) for m in latest.missing],
                risks=[str(r) for r in latest.risks],
                assessed_at=latest.assessed_at,
                version=latest.version,
                history=[
                    MaturityVersion(version=v.version, level=v.level, assessed_at=v.assessed_at)
                    for v in versions
                ],
            )
        )
    return views


@router.get("/documents", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def get_document(
    path: Annotated[str, Query(min_length=8, max_length=300)],
) -> DocumentView:
    """Ein Dokument unter docs/ als Markdown, etwa ein Datenblatt oder ein abgelegter Bericht."""
    target = _document_path(path)
    if target.suffix.lower() != ".md":
        raise NotFoundError()
    text = await asyncio.to_thread(target.read_text, encoding="utf-8")
    title = next(
        (line[2:].strip() for line in text.splitlines() if line.startswith("# ")), target.stem
    )
    return DocumentView(path=path, title=title, text=text)


@router.get(
    "/documents/file",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
    response_class=FileResponse,
)
async def get_document_file(
    path: Annotated[str, Query(min_length=8, max_length=300)],
) -> FileResponse:
    """Eine Grafik unter docs/ im Format SVG, etwa ein Diagramm eines abgelegten Berichts."""
    target = _document_path(path)
    if target.suffix.lower() != ".svg":
        raise NotFoundError()
    return FileResponse(
        target,
        media_type="image/svg+xml",
        headers={
            "cache-control": "private, max-age=3600",
            "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'",
        },
    )
