"""Fehleranalyse, Beobachtung im Betrieb und Nachtests.

Die Fehleranalyse sammelt falsche Artbestimmungen aus zwei Quellen: dem Prüfteil abgeschlossener
Validierungsläufe und den Begutachtungen, in denen Fachleute den Vorschlag des Modells
korrigiert oder verworfen haben. Filter nach Artenpaar, Wahrscheinlichkeit, Aufnahmeart und
Qualitätsbefund grenzen ein, der Export liefert dieselben Fälle als CSV.

Die Beobachtung zeigt je Woche, wie sicher die Artbestimmungen eines Projekts sind und wie groß
die Vorhersagemengen werden. Fällt der Median der Wahrscheinlichkeit deutlich unter den Bezug
der früheren Wochen oder wachsen die Mengen stark, steht eine Warnung da.
"""

from __future__ import annotations

import csv
import io
import uuid
from collections import Counter
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import Integer, func, select

from feldblick.auth.sessions import Principal
from feldblick.db.models import (
    CaptureKind,
    Dataset,
    DatasetItem,
    Photo,
    ProjectMember,
    ResultStatus,
    Review,
    ReviewStatus,
    ReviewTarget,
    RunStatus,
    SpeciesPrediction,
    Taxon,
    ValidationRun,
)
from feldblick.errors import NotFoundError
from feldblick.jobs import queue
from feldblick.server.deps import (
    Access,
    ApiScope,
    CurrentPrincipal,
    DbSession,
    access,
    can_access_project,
)
from feldblick.server.routes.quality import RunSummary, run_summary
from feldblick.validation import retest

router = APIRouter(prefix="/api/v1/quality", tags=["Qualität"])

CSV_LIMIT = 5000
FORMULA = ("=", "+", "-", "@", "\t", "\r")
# Warnschwellen der Beobachtung.
MEDIAN_DROP = 0.10
SET_GROWTH = 1.5
MIN_PHOTOS = 20
RECENT_WEEKS = 2


# --- Antworten ---------------------------------------------------------------------------------


class ErrorCase(BaseModel):
    source: Literal["lauf", "begutachtung"]
    id: str
    run_id: str | None
    project_id: str | None
    photo_id: str | None
    item_id: str | None
    expected: str | None = Field(description="Richtiges Taxon, bei verworfenen Vorschlägen leer")
    predicted: str | None
    probability: float | None
    in_set: bool | None
    set_size: int | None
    capture_kind: str | None
    quality: list[str]
    action: str | None
    created_at: datetime | None
    creator: str | None
    license: str | None
    image: str | None = Field(description="Adresse eines Vorschaubilds, falls vorhanden")


class Pair(BaseModel):
    expected: str | None
    predicted: str | None
    count: int


class ErrorPage(BaseModel):
    cases: list[ErrorCase]
    total: int
    pairs: list[Pair] = Field(description="Häufigste Artenpaare aller Fälle vor den Filtern")


class MonitoringWeek(BaseModel):
    week: date
    photos: int
    p10: float | None
    median: float | None
    p90: float | None
    set_size: float | None
    review_share: float | None


class Reference(BaseModel):
    median: float
    set_size: float
    photos: int


class Warning(BaseModel):
    code: Literal["median_gesunken", "mengen_gewachsen"]
    week: date
    value: float
    reference: float


class Monitoring(BaseModel):
    project_id: str
    weeks: list[MonitoringWeek]
    reference: Reference | None
    warnings: list[Warning]
    thresholds: dict[str, float]


class Retest(BaseModel):
    run: RunSummary
    previous: RunSummary | None
    project_id: str | None
    state: dict[str, Any]
    deltas: dict[str, float | None] = Field(description="Kennzahl neu minus vorher")


# --- Hilfen ------------------------------------------------------------------------------------


async def _projects(db: DbSession, principal: Principal) -> set[uuid.UUID] | None:
    """Sichtbare Projekte, None für alle."""
    if principal.is_admin:
        return set(principal.key_projects) if principal.key_projects is not None else None
    rows = await db.scalars(
        select(ProjectMember.project_id).where(ProjectMember.account_id == principal.account_id)
    )
    found = set(rows)
    if principal.key_projects is not None:
        found &= set(principal.key_projects)
    return found


def _visible(project_id: uuid.UUID | None, projects: set[uuid.UUID] | None) -> bool:
    return project_id is None or projects is None or project_id in projects


async def _names(db: DbSession, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    rows = await db.execute(select(Taxon.id, Taxon.canonical_name).where(Taxon.id.in_(ids)))
    return {int(i): str(n) for i, n in rows}


def _findings(photo: Photo | None) -> list[str]:
    if photo is None:
        return []
    return [str(f.get("code")) for f in photo.quality_findings if isinstance(f, dict)]


async def _run_cases(
    db: DbSession, projects: set[uuid.UUID] | None, run_id: uuid.UUID | None
) -> list[ErrorCase]:
    query = select(ValidationRun).where(
        ValidationRun.workflow == "artbestimmung", ValidationRun.status == RunStatus.SUCCEEDED
    )
    if run_id is not None:
        query = query.where(ValidationRun.id == run_id)
    cases: list[ErrorCase] = []
    for run in await db.scalars(query.order_by(ValidationRun.created_at.desc())):
        dataset = await db.get(Dataset, run.dataset_id) if run.dataset_id else None
        if dataset is None or not _visible(dataset.project_id, projects):
            continue
        block = (run.metrics or {}).get("kennzahlen") or {}
        errors = block.get("fehler_alle") or block.get("fehler") or []
        entries = [str(e["eintrag"]) for e in errors]
        items = {
            i.external_id: i
            for i in await db.scalars(
                select(DatasetItem).where(
                    DatasetItem.dataset_id == dataset.id, DatasetItem.external_id.in_(entries)
                )
            )
        }
        photo_ids = {i.photo_id for i in items.values() if i.photo_id}
        photos = {p.id: p for p in await db.scalars(select(Photo).where(Photo.id.in_(photo_ids)))}
        for error in errors:
            item = items.get(str(error["eintrag"]))
            photo = photos.get(item.photo_id) if item and item.photo_id else None
            image = None
            if item is not None and item.labels.get("datei"):
                image = f"/api/v1/quality/items/{item.id}/image"
            elif photo is not None:
                image = f"/api/v1/photos/{photo.id}/image/klein"
            cases.append(
                ErrorCase(
                    source="lauf",
                    id=f"{run.id}:{error['eintrag']}",
                    run_id=str(run.id),
                    project_id=str(dataset.project_id) if dataset.project_id else None,
                    photo_id=str(photo.id) if photo else None,
                    item_id=str(item.id) if item else None,
                    expected=error.get("erwartet"),
                    predicted=error.get("vorhergesagt"),
                    probability=error.get("wahrscheinlichkeit"),
                    in_set=error.get("in_menge"),
                    set_size=error.get("menge"),
                    capture_kind=photo.capture_kind.value if photo and photo.capture_kind else None,
                    quality=_findings(photo),
                    action=None,
                    created_at=run.finished_at,
                    creator=item.creator if item else None,
                    license=item.license if item else None,
                    image=image,
                )
            )
    return cases


async def _review_cases(
    db: DbSession, projects: set[uuid.UUID] | None, project_id: uuid.UUID | None
) -> list[ErrorCase]:
    query = (
        select(Review, Photo)
        .join(Photo, Photo.id == Review.photo_id)
        .where(Review.target == ReviewTarget.SPECIES, Review.status == ReviewStatus.FINAL)
    )
    if project_id is not None:
        query = query.where(Review.project_id == project_id)
    if projects is not None:
        query = query.where(Review.project_id.in_(projects))
    rows = list((await db.execute(query.order_by(Review.created_at.desc()))).all())
    wrong = []
    for review, photo in rows:
        snapshot = review.model_snapshot or {}
        after = review.after or {}
        suggested = snapshot.get("vorschlag_taxon_id")
        final = after.get("final_taxon_id")
        rejected = after.get("status") == ResultStatus.REJECTED.value
        if suggested is None or (final == suggested and not rejected):
            continue
        wrong.append((review, photo, int(suggested), int(final) if final is not None else None))
    ids = {s for _, _, s, _ in wrong} | {f for _, _, _, f in wrong if f is not None}
    names = await _names(db, ids)
    keys = {
        int(i): k
        for i, k in await db.execute(select(Taxon.id, Taxon.gbif_key).where(Taxon.id.in_(ids)))
    }
    cases = []
    for review, photo, suggested, final in wrong:
        snapshot = review.model_snapshot or {}
        members = list(snapshot.get("menge") or [])
        final_key = keys.get(final) if final is not None else None
        cases.append(
            ErrorCase(
                source="begutachtung",
                id=str(review.id),
                run_id=None,
                project_id=str(review.project_id),
                photo_id=str(photo.id),
                item_id=None,
                expected=names.get(final) if final is not None else None,
                predicted=names.get(suggested),
                probability=snapshot.get("wahrscheinlichkeit"),
                in_set=final_key in members if final_key is not None else None,
                set_size=len(members) or None,
                capture_kind=photo.capture_kind.value if photo.capture_kind else None,
                quality=_findings(photo),
                action=review.action,
                created_at=review.created_at,
                creator=photo.creator,
                license=photo.license,
                image=f"/api/v1/photos/{photo.id}/image/klein",
            )
        )
    return cases


def _matches(
    case: ErrorCase,
    expected: str | None,
    predicted: str | None,
    low: float | None,
    high: float | None,
    capture_kind: CaptureKind | None,
    quality: str | None,
) -> bool:
    if expected and expected.casefold() not in (case.expected or "").casefold():
        return False
    if predicted and predicted.casefold() not in (case.predicted or "").casefold():
        return False
    if low is not None and (case.probability is None or case.probability < low):
        return False
    if high is not None and (case.probability is None or case.probability > high):
        return False
    if capture_kind is not None and case.capture_kind != capture_kind.value:
        return False
    return not (quality and quality not in case.quality)


async def _cases(
    db: DbSession,
    principal: Principal,
    *,
    source: str,
    run_id: uuid.UUID | None,
    project_id: uuid.UUID | None,
) -> list[ErrorCase]:
    projects = await _projects(db, principal)
    if project_id is not None and not await can_access_project(db, principal, project_id):
        raise NotFoundError()
    found: list[ErrorCase] = []
    if source in ("alle", "lauf") and project_id is None:
        found += await _run_cases(db, projects, run_id)
    if source in ("alle", "begutachtung") and run_id is None:
        found += await _review_cases(db, projects, project_id)
    return sorted(found, key=lambda c: (-(c.probability or 0.0), c.id))


Source = Literal["alle", "lauf", "begutachtung"]
Probability = Annotated[float | None, Query(ge=0, le=1)]
Text = Annotated[str | None, Query(max_length=120)]


# --- Fehleranalyse -----------------------------------------------------------------------------


@router.get("/errors", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def error_cases(
    principal: CurrentPrincipal,
    db: DbSession,
    source: Source = "alle",
    run_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    expected: Text = None,
    predicted: Text = None,
    min_probability: Probability = None,
    max_probability: Probability = None,
    capture_kind: CaptureKind | None = None,
    quality: Annotated[str | None, Query(max_length=40)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 48,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> ErrorPage:
    """Falsche Artbestimmungen aus Läufen und Begutachtungen, die sichersten Fehler zuerst."""
    every = await _cases(db, principal, source=source, run_id=run_id, project_id=project_id)
    pairs = Counter((c.expected, c.predicted) for c in every)
    chosen = [
        c
        for c in every
        if _matches(c, expected, predicted, min_probability, max_probability, capture_kind, quality)
    ]
    return ErrorPage(
        cases=chosen[offset : offset + limit],
        total=len(chosen),
        pairs=[Pair(expected=e, predicted=p, count=n) for (e, p), n in pairs.most_common(12)],
    )


def _cell(value: object) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(FORMULA) else text


@router.get(
    "/errors.csv",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
    response_class=StreamingResponse,
    responses={200: {"content": {"text/csv": {}}, "description": "Schwierige Fälle als CSV"}},
)
async def error_cases_csv(
    principal: CurrentPrincipal,
    db: DbSession,
    source: Source = "alle",
    run_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    expected: Text = None,
    predicted: Text = None,
    min_probability: Probability = None,
    max_probability: Probability = None,
    capture_kind: CaptureKind | None = None,
    quality: Annotated[str | None, Query(max_length=40)] = None,
) -> StreamingResponse:
    """Dieselben Fälle als CSV in UTF-8 mit Urheber und Lizenz, höchstens 5000 Zeilen."""
    every = await _cases(db, principal, source=source, run_id=run_id, project_id=project_id)
    chosen = [
        c
        for c in every
        if _matches(c, expected, predicted, min_probability, max_probability, capture_kind, quality)
    ][:CSV_LIMIT]
    header = [
        "quelle", "kennung", "lauf", "projekt", "foto", "richtig", "vorgeschlagen",
        "wahrscheinlichkeit", "in_der_menge", "mengengroesse", "aufnahmeart", "befunde",
        "aktion", "zeit", "urheber", "lizenz",
    ]  # fmt: skip

    def row(c: ErrorCase) -> list[str]:
        zeit = c.created_at.isoformat() if c.created_at else None
        values: list[object] = [c.source, c.id, c.run_id, c.project_id, c.photo_id]
        values += [c.expected, c.predicted]
        values += [c.probability, c.in_set, c.set_size, c.capture_kind, " ".join(c.quality)]
        values += [c.action, zeit, c.creator, c.license]
        return [_cell(v) for v in values]

    async def lines() -> AsyncIterator[str]:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\r\n")
        writer.writerow(header)
        writer.writerows(row(c) for c in chosen)
        yield buffer.getvalue()

    return StreamingResponse(
        lines(),
        media_type="text/csv; charset=utf-8",
        headers={"content-disposition": 'attachment; filename="schwierige-faelle.csv"'},
    )


# --- Beobachtung -------------------------------------------------------------------------------


@router.get("/monitoring", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def monitoring(
    principal: CurrentPrincipal,
    db: DbSession,
    project_id: uuid.UUID,
    weeks: Annotated[int, Query(ge=4, le=104)] = 26,
) -> Monitoring:
    """Wahrscheinlichkeit der ersten Art und Mengengröße je Woche mit Warnschwellen."""
    if not await can_access_project(db, principal, project_id):
        raise NotFoundError()
    since = await queue.db_now(db) - timedelta(weeks=weeks)
    week = func.date_trunc("week", SpeciesPrediction.created_at).label("woche")
    probability = SpeciesPrediction.top_probability
    rows = await db.execute(
        select(
            week,
            func.count(SpeciesPrediction.id),
            func.percentile_cont(0.1).within_group(probability),
            func.percentile_cont(0.5).within_group(probability),
            func.percentile_cont(0.9).within_group(probability),
            func.avg(func.jsonb_array_length(SpeciesPrediction.prediction_set)),
            func.avg(SpeciesPrediction.needs_review.cast(Integer)),
        )
        .join(Photo, Photo.id == SpeciesPrediction.photo_id)
        .where(
            Photo.project_id == project_id,
            SpeciesPrediction.current,
            SpeciesPrediction.region.is_(None),
            SpeciesPrediction.created_at >= since,
        )
        .group_by(week)
        .order_by(week)
    )

    def number(value: Any) -> float | None:
        return round(float(value), 4) if value is not None else None

    series = [
        MonitoringWeek(
            week=w.date(),
            photos=int(n),
            p10=number(p10),
            median=number(p50),
            p90=number(p90),
            set_size=number(size),
            review_share=number(share),
        )
        for w, n, p10, p50, p90, size, share in rows
    ]
    return Monitoring(
        project_id=str(project_id),
        weeks=series,
        **_assess(series),
        thresholds={
            "median_drop": MEDIAN_DROP,
            "set_growth": SET_GROWTH,
            "min_photos": MIN_PHOTOS,
            "recent_weeks": RECENT_WEEKS,
        },
    )


def _assess(series: list[MonitoringWeek]) -> dict[str, Any]:
    """Bezug aus den älteren Wochen, Warnungen für die letzten Wochen mit genug Fotos."""
    full = [w for w in series if w.photos >= MIN_PHOTOS and w.median is not None]
    if len(full) <= RECENT_WEEKS:
        return {"reference": None, "warnings": []}
    older, recent = full[:-RECENT_WEEKS], full[-RECENT_WEEKS:]
    photos = sum(w.photos for w in older)
    median = sum((w.median or 0) * w.photos for w in older) / photos
    size = sum((w.set_size or 0) * w.photos for w in older) / photos
    warnings = []
    for w in recent:
        if w.median is not None and w.median < median - MEDIAN_DROP:
            warnings.append(
                Warning(code="median_gesunken", week=w.week, value=w.median, reference=median)
            )
        if w.set_size is not None and size > 0 and w.set_size > size * SET_GROWTH:
            warnings.append(
                Warning(code="mengen_gewachsen", week=w.week, value=w.set_size, reference=size)
            )
    reference = Reference(median=round(median, 4), set_size=round(size, 4), photos=photos)
    return {"reference": reference, "warnings": warnings}


# --- Nachtests ---------------------------------------------------------------------------------

DELTA_KEYS = ("top1", "top5", "ece_nachher")


@router.get("/retests", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def retests(
    principal: CurrentPrincipal, db: DbSession, project_id: uuid.UUID | None = None
) -> list[Retest]:
    """Nachtests auf den Begutachtungs-Prüfsätzen, der neueste zuerst, mit Vorgänger."""
    projects = await _projects(db, principal)
    runs = list(
        await db.scalars(
            select(ValidationRun)
            .where(ValidationRun.context.has_key(retest.KEY))
            .order_by(ValidationRun.created_at.desc())
            .limit(100)
        )
    )
    found = []
    for run in runs:
        info = run.context[retest.KEY]
        owner = uuid.UUID(info["projekt"]) if info.get("projekt") else None
        if not _visible(owner, projects) or (project_id is not None and owner != project_id):
            continue
        previous = (
            await db.get(ValidationRun, uuid.UUID(info["vorher"])) if info.get("vorher") else None
        )
        dataset = await db.get(Dataset, run.dataset_id) if run.dataset_id else None
        now = (run.metrics or {}).get("kennzahlen") or {}
        before = ((previous.metrics or {}).get("kennzahlen") or {}) if previous else {}
        deltas = {
            key: round(float(now[key]) - float(before[key]), 4)
            if now.get(key) is not None and before.get(key) is not None
            else None
            for key in DELTA_KEYS
        }
        found.append(
            Retest(
                run=run_summary(run, dataset),
                previous=run_summary(previous, dataset) if previous is not None else None,
                project_id=str(owner) if owner else None,
                state=dict(info.get("angaben") or {}),
                deltas=deltas,
            )
        )
    return found
