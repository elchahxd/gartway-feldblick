"""Ökologische Beschreibungen je Foto, Probefläche und Erhebung.

Beschreibungen entstehen als Auftrag im App-Worker, sind versioniert und als automatisch
erstellt gekennzeichnet. Die Projektleitung bearbeitet und gibt frei. Eine Bearbeitung
legt eine neue Version an, die frühere bleibt erhalten.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.db.models import Job, JobStatus, Queue, Summary, SummaryScope, SummaryStatus
from feldblick.errors import NotFoundError, ValidationFailedError
from feldblick.jobs import queue
from feldblick.server.deps import (
    Access,
    ApiScope,
    CurrentPrincipal,
    DbSession,
    access,
    require_project,
)
from feldblick.server.routes.composition import load_survey
from feldblick.server.routes.photos import load_photo
from feldblick.summary import generate
from feldblick.summary.package import Package, known_genera, resolve
from feldblick.taxa.names import vernacular

router = APIRouter(prefix="/api/v1", tags=["Beschreibung"])

Language = Literal["de", "en"]
LANGUAGES: tuple[Language, ...] = ("de", "en")
# Nur kurze Fehlercodes gehen an die Oberfläche, nie Texte aus dem Auftrag.
CODE = re.compile(r"[a-z_]{1,40}")
LABEL = {
    "de": "Automatisch erstellt aus den Belegen. Vor der Freigabe von Fachleuten zu prüfen.",
    "en": "Created automatically from the evidence. To be checked by experts before release.",
}
EDITED = {
    "de": "Automatisch erstellt und von der Projektleitung bearbeitet.",
    "en": "Created automatically and edited by the project management.",
}


class SummaryRequest(BaseModel):
    languages: list[Language] = Field(default_factory=lambda: list(LANGUAGES), min_length=1)


class SummaryRequested(BaseModel):
    job_id: str


class SummaryEdit(BaseModel):
    # Leer erlaubt, damit der Projektzugang vor dem Inhalt geprüft wird.
    text: str = Field(default="", max_length=20_000)


class SummaryView(BaseModel):
    id: str
    scope: str
    scope_id: str
    language: str
    version: int
    status: str
    body: str
    label: str
    generated: bool
    edited: bool
    model: str
    prompt_version: str
    sentences: list[dict[str, Any]]
    check_report: dict[str, Any]
    created_at: datetime
    released_at: datetime | None


class SummaryDetail(SummaryView):
    evidence_package: dict[str, Any]
    taxon_names: dict[str, dict[str, str | None]] = Field(
        default_factory=dict, description="Volksnamen zu den Namen in den Belegen"
    )


async def _detail(db: AsyncSession, row: Summary) -> SummaryDetail:
    package = row.evidence_package or {}
    names = [n for e in package.get("eintraege", []) for n in e.get("namen", [])]
    return SummaryDetail(
        **_view(row), evidence_package=package, taxon_names=await vernacular(db, names)
    )


class SummaryList(BaseModel):
    summaries: list[SummaryView]
    open_job: dict[str, Any] | None
    # Der letzte beendete Auftrag, falls er fehlgeschlagen ist. Ohne Fehlermeldung des Modells.
    failed_job: dict[str, Any] | None = None


def _view(row: Summary) -> dict[str, Any]:
    label = EDITED if row.edited else LABEL
    return {
        "id": str(row.id),
        "scope": row.scope.value,
        "scope_id": str(row.scope_id),
        "language": row.language,
        "version": row.version,
        "status": row.status.value,
        "body": row.body,
        "label": label[row.language],
        "generated": row.generated,
        "edited": row.edited,
        "model": row.model,
        "prompt_version": row.prompt_version,
        "sentences": row.sentences,
        "check_report": row.check_report,
        "created_at": row.created_at,
        "released_at": row.released_at,
    }


async def _list(
    db: AsyncSession, scope: SummaryScope, scope_id: uuid.UUID, language: Language | None
) -> SummaryList:
    query = select(Summary).where(Summary.scope == scope, Summary.scope_id == scope_id)
    if language is not None:
        query = query.where(Summary.language == language)
    rows = await db.scalars(query.order_by(Summary.language, Summary.version.desc()))
    job = await db.scalar(
        select(Job)
        .where(
            Job.kind == generate.TASK,
            Job.params["scope_id"].astext == str(scope_id),
            Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)),
        )
        .limit(1)
    )
    summaries = [SummaryView(**_view(r)) for r in rows]
    last = await db.scalar(
        select(Job)
        .where(
            Job.kind == generate.TASK,
            Job.params["scope_id"].astext == str(scope_id),
            Job.status.in_((JobStatus.SUCCEEDED, JobStatus.FAILED)),
        )
        .order_by(Job.finished_at.desc().nulls_last())
        .limit(1)
    )
    failed = None
    if last is not None and last.status is JobStatus.FAILED:
        code = last.error_message or ""
        failed = {
            "id": str(last.id),
            "error_class": last.error_class,
            "code": code if CODE.fullmatch(code) else None,
            "finished_at": last.finished_at.isoformat() if last.finished_at else None,
        }
    return SummaryList(
        summaries=summaries,
        open_job={"id": str(job.id), "status": job.status.value} if job else None,
        failed_job=failed,
    )


async def _request(
    db: AsyncSession,
    principal: Any,
    scope: SummaryScope,
    scope_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: SummaryRequest,
) -> SummaryRequested:
    languages = list(dict.fromkeys(payload.languages))
    job = await queue.enqueue(
        db,
        queue=Queue.APP,
        kind=generate.TASK,
        params={"scope": scope.value, "scope_id": str(scope_id), "languages": languages},
        project_id=project_id,
        priority=150,
        created_by=principal.account_id,
    )
    await audit.record(
        db,
        actor=principal.account_id,
        action="beschreibung.anfordern",
        object_type=scope.value.lower(),
        object_id=scope_id,
        after={"job_id": str(job.id), "sprachen": languages},
    )
    return SummaryRequested(job_id=str(job.id))


# --- Foto, Probefläche, Erhebung ---------------------------------------------------------


@router.get(
    "/photos/{photo_id}/summaries", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def photo_summaries(
    photo_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    language: Language | None = None,
) -> SummaryList:
    """Versionen der Beschreibung eines Fotos, neueste zuerst."""
    photo = await load_photo(db, principal, photo_id)
    return await _list(db, SummaryScope.PHOTO, photo.id, language)


@router.post(
    "/photos/{photo_id}/summaries",
    status_code=202,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def request_photo_summary(
    photo_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    payload: SummaryRequest | None = None,
) -> SummaryRequested:
    """Stößt eine neue Beschreibung des Fotos an."""
    photo = await load_photo(db, principal, photo_id)
    return await _request(
        db, principal, SummaryScope.PHOTO, photo.id, photo.project_id, payload or SummaryRequest()
    )


async def _plot(db: AsyncSession, principal: Any, plot_id: uuid.UUID) -> uuid.UUID:
    found = await resolve(db, SummaryScope.PLOT, plot_id)
    if found is None:
        raise NotFoundError()
    await require_project(db, principal, found.project_id)
    return found.project_id


@router.get("/plots/{plot_id}/summaries", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def plot_summaries(
    plot_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, language: Language | None = None
) -> SummaryList:
    """Versionen der Beschreibung einer Probefläche, neueste zuerst."""
    await _plot(db, principal, plot_id)
    return await _list(db, SummaryScope.PLOT, plot_id, language)


@router.post(
    "/plots/{plot_id}/summaries",
    status_code=202,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def request_plot_summary(
    plot_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    payload: SummaryRequest | None = None,
) -> SummaryRequested:
    """Stößt eine neue Beschreibung der Probefläche an."""
    project_id = await _plot(db, principal, plot_id)
    return await _request(
        db, principal, SummaryScope.PLOT, plot_id, project_id, payload or SummaryRequest()
    )


@router.get(
    "/surveys/{survey_id}/summaries", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def survey_summaries(
    survey_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    language: Language | None = None,
) -> SummaryList:
    """Versionen der Beschreibung einer Erhebung, neueste zuerst."""
    survey = await load_survey(db, principal, survey_id)
    return await _list(db, SummaryScope.SURVEY, survey.id, language)


@router.post(
    "/surveys/{survey_id}/summaries",
    status_code=202,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def request_survey_summary(
    survey_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    payload: SummaryRequest | None = None,
) -> SummaryRequested:
    """Stößt eine neue Beschreibung der Erhebung an."""
    survey = await load_survey(db, principal, survey_id)
    return await _request(
        db,
        principal,
        SummaryScope.SURVEY,
        survey.id,
        survey.project_id,
        payload or SummaryRequest(),
    )


# --- Einzelne Beschreibung -----------------------------------------------------------------


async def load_summary(db: AsyncSession, principal: Any, summary_id: uuid.UUID) -> Summary:
    row = await db.get(Summary, summary_id)
    if row is None:
        raise NotFoundError()
    found = await resolve(db, row.scope, row.scope_id)
    if found is None:
        raise NotFoundError()
    await require_project(db, principal, found.project_id)
    return row


@router.get("/summaries/{summary_id}", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def summary_detail(
    summary_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> SummaryDetail:
    """Eine Version mit Sätzen, Prüfbericht und Belegpaket."""
    row = await load_summary(db, principal, summary_id)
    return await _detail(db, row)


@router.put("/summaries/{summary_id}", dependencies=[access(Access.MANAGER, ApiScope.JOBS)])
async def edit_summary(
    summary_id: uuid.UUID, payload: SummaryEdit, principal: CurrentPrincipal, db: DbSession
) -> SummaryDetail:
    """Legt eine bearbeitete Version an. Marken wie [B2] im Text verweisen auf Belege.

    Die bearbeitete Version wird gegen dasselbe Belegpaket geprüft, nicht belegte Sätze
    bleiben stehen und sind markiert."""
    row = await load_summary(db, principal, summary_id)
    sentences = generate.split_edited(payload.text)
    if not sentences:
        raise ValidationFailedError(fields=["text"])
    package = Package.from_json(row.evidence_package)
    body, rows, report = generate.apply_check(
        sentences, package, row.language, await known_genera(db), "markieren"
    )
    edited = Summary(
        scope=row.scope,
        scope_id=row.scope_id,
        language=row.language,
        version=await generate.next_version(db, row.scope, str(row.scope_id), row.language),
        body=body,
        sentences=rows,
        evidence_package=row.evidence_package,
        check_report=report | {"bearbeitet_aus": row.version},
        prompt_version=row.prompt_version,
        model=row.model,
        generated=True,
        edited=True,
        status=SummaryStatus.DRAFT,
        created_by=principal.account_id,
    )
    db.add(edited)
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="beschreibung.bearbeiten",
        object_type="summary",
        object_id=edited.id,
        before={"version": row.version},
        after={"version": edited.version, "markiert": report["markiert"]},
    )
    await db.refresh(edited)
    return await _detail(db, edited)


@router.post(
    "/summaries/{summary_id}/release", dependencies=[access(Access.MANAGER, ApiScope.JOBS)]
)
async def release_summary(
    summary_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> SummaryDetail:
    """Gibt eine Version frei. Sie gilt dann als die veröffentlichte Beschreibung."""
    row = await load_summary(db, principal, summary_id)
    if row.status is not SummaryStatus.RELEASED:
        row.status = SummaryStatus.RELEASED
        row.released_by = principal.account_id
        row.released_at = datetime.now(UTC)
        await db.flush()
        await audit.record(
            db,
            actor=principal.account_id,
            action="beschreibung.freigeben",
            object_type="summary",
            object_id=row.id,
            after={"version": row.version, "sprache": row.language},
        )
    return await _detail(db, row)
