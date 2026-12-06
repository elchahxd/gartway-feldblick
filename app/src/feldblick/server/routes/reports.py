"""Berichte als PDF hochladen, verarbeiten, durchsuchen und löschen.

Die Projektleitung lädt Berichte mit Herkunft und Nutzungsrecht hoch. Die Anfrage prüft nur
Größe und Dateityp und legt die Datei unter DATA_DIR ab. Text, Abschnitte und Einbettungen
entstehen im Auftrag `report_index` des App-Workers. Mitglieder des Projekts sehen die Liste,
laden die Datei herunter und suchen in den Abschnitten.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.db.models import Job, JobStatus, Queue, Report, ReportStatus
from feldblick.errors import (
    NotFoundError,
    ReportBusyError,
    ReportExistsError,
    ReportFileTypeError,
    ValidationFailedError,
)
from feldblick.jobs import queue
from feldblick.photos.storage import Storage, sha256_file
from feldblick.reports import extract, index, search
from feldblick.server.deps import (
    Access,
    ApiScope,
    AppSettings,
    CurrentPrincipal,
    DbSession,
    access,
    require_project,
)
from feldblick.server.routes.photos import _save_upload

router = APIRouter(prefix="/api/v1", tags=["Berichte"])

# Ein Bericht ist ein Dokument und kein Bildarchiv. Die kleinere der beiden Grenzen gilt.
MAX_BYTES = 50 * 1024 * 1024
CODE = re.compile(r"[a-z_]{1,40}")
OPEN = (JobStatus.QUEUED, JobStatus.RUNNING)

Status = Literal["WAITING", "PROCESSING", "READY", "FAILED"]


class ReportInfo(BaseModel):
    id: str
    project_id: str
    title: str
    origin: str = Field(description="Herkunft, etwa Herausgeber und Jahr")
    rights: str = Field(description="Nutzungsrecht, etwa eine Lizenz oder eine Genehmigung")
    file_name: str
    size_bytes: int
    sha256: str
    status: Status
    error_code: str | None = Field(description="Kurzer Code, wenn die Verarbeitung scheiterte")
    pages: int | None
    sections: int
    embedding_model: str | None = Field(description="Modell der Einbettungen, ohne nur Volltext")
    job_id: str | None
    created_at: datetime
    processed_at: datetime | None


class SearchHit(BaseModel):
    section_id: str
    report_id: str
    title: str
    origin: str
    page: int
    content: str
    score: float = Field(description="Wert nach Reciprocal Rank Fusion")
    fulltext_rank: int | None
    vector_rank: int | None


class SearchResult(BaseModel):
    query: str
    method: Literal["hybrid", "volltext"]
    hits: list[SearchHit]


def report_info(report: Report, job: Job | None) -> ReportInfo:
    """Status aus Bericht und Auftrag. Ein gescheiterter Auftrag nennt nur seinen Code."""
    status: Status = "WAITING"
    code = report.error_code
    if report.status is ReportStatus.READY:
        status = "READY"
    elif report.status is ReportStatus.FAILED:
        status = "FAILED"
    elif job is not None and job.status is JobStatus.RUNNING:
        status = "PROCESSING"
    elif job is not None and job.status in (JobStatus.FAILED, JobStatus.CANCELLED):
        status = "FAILED"
        message = job.error_message or ""
        code = message if CODE.fullmatch(message) else "auftrag_gescheitert"
    return ReportInfo(
        id=str(report.id),
        project_id=str(report.project_id),
        title=report.title,
        origin=report.origin,
        rights=report.rights,
        file_name=report.file_name,
        size_bytes=report.size_bytes,
        sha256=report.sha256,
        status=status,
        error_code=code,
        pages=report.pages,
        sections=report.sections,
        embedding_model=report.embedding_model,
        job_id=str(report.job_id) if report.job_id else None,
        created_at=report.created_at,
        processed_at=report.processed_at,
    )


async def _info(db: AsyncSession, report: Report) -> ReportInfo:
    job = await db.get(Job, report.job_id) if report.job_id else None
    return report_info(report, job)


async def load_report(db: AsyncSession, principal: Any, report_id: uuid.UUID) -> Report:
    report = await db.get(Report, report_id)
    if report is None:
        raise NotFoundError()
    await require_project(db, principal, report.project_id)
    return report


def _file_name(name: str | None) -> str:
    """Nur der letzte Teil des Namens, ohne Steuerzeichen."""
    base = re.split(r"[\\/]", name or "")[-1]
    clean = "".join(c for c in base if unicodedata.category(c)[0] != "C").strip()
    return clean[:255] or "bericht.pdf"


async def _enqueue(db: AsyncSession, report: Report, principal: Any) -> None:
    job = await queue.enqueue(
        db,
        queue=Queue.APP,
        kind=index.TASK,
        params={"report_id": str(report.id)},
        project_id=report.project_id,
        priority=160,
        created_by=principal.account_id,
    )
    report.job_id = job.id
    report.status = ReportStatus.PENDING
    report.error_code = None
    await db.flush()


@router.get(
    "/projects/{project_id}/reports", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def list_reports(
    project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> list[ReportInfo]:
    """Berichte des Projekts mit Status der Verarbeitung, neueste zuerst."""
    await require_project(db, principal, project_id)
    rows = await db.execute(
        select(Report, Job)
        .outerjoin(Job, Job.id == Report.job_id)
        .where(Report.project_id == project_id)
        .order_by(Report.created_at.desc(), Report.id)
    )
    return [report_info(report, job) for report, job in rows]


@router.post(
    "/projects/{project_id}/reports",
    status_code=201,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def upload_report(
    project_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    file: Annotated[UploadFile | None, File(description="Bericht als PDF")] = None,
    title: Annotated[str, Form(max_length=300)] = "",
    origin: Annotated[str, Form(max_length=300, description="Herkunft")] = "",
    rights: Annotated[str, Form(max_length=300, description="Nutzungsrecht")] = "",
) -> ReportInfo:
    """Nimmt einen Bericht als PDF an und stößt seine Verarbeitung an.

    Titel, Herkunft und Nutzungsrecht sind Pflicht. Die Datei wird an ihren ersten Bytes als
    PDF erkannt, nicht an Name oder Kopfzeilen."""
    await require_project(db, principal, project_id)
    fields = {"title": title, "origin": origin, "rights": rights}
    values = {key: " ".join(value.split()) for key, value in fields.items()}
    missing = [key for key, value in values.items() if not value]
    if file is None:
        missing.insert(0, "file")
    if missing:
        raise ValidationFailedError(fields=missing)
    assert file is not None
    storage = Storage(settings.data_dir)
    temp = await _save_upload(file, storage, min(MAX_BYTES, settings.upload_max_bytes))
    try:
        with temp.open("rb") as handle:
            if not extract.is_pdf(handle.read(len(extract.MAGIC))):
                raise ReportFileTypeError()
        key = sha256_file(temp)
        exists = await db.scalar(
            select(Report.id).where(Report.project_id == project_id, Report.sha256 == key)
        )
        if exists is not None:
            raise ReportExistsError()
        size = temp.stat().st_size
        storage.store_report(temp, key)
    finally:
        temp.unlink(missing_ok=True)
    report = Report(
        project_id=project_id,
        title=values["title"],
        origin=values["origin"],
        rights=values["rights"],
        file_name=_file_name(file.filename),
        sha256=key,
        size_bytes=size,
        uploaded_by=principal.account_id,
    )
    db.add(report)
    await db.flush()
    await _enqueue(db, report, principal)
    await audit.record(
        db,
        actor=principal.account_id,
        action=audit.REPORT_UPLOAD,
        object_type="report",
        object_id=report.id,
        after={
            "titel": report.title,
            "herkunft": report.origin,
            "nutzungsrecht": report.rights,
            "sha256": key,
            "bytes": size,
        },
    )
    await db.refresh(report)
    return await _info(db, report)


@router.get(
    "/projects/{project_id}/reports/search",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
)
async def search_reports(
    project_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    # Leer erlaubt, damit der Projektzugang vor dem Inhalt geprüft wird.
    q: Annotated[str, Query(max_length=search.MAX_QUERY)] = "",
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> SearchResult:
    """Hybride Suche aus Volltext und Vektorähnlichkeit in den Berichten des Projekts.

    Ohne Modell für Einbettungen oder wenn der Endpunkt nicht antwortet, sucht sie nur im
    Volltext. Jeder Treffer nennt seine Ränge und seinen Wert nach Reciprocal Rank Fusion."""
    await require_project(db, principal, project_id)
    query = " ".join(q.split())
    if not query:
        raise ValidationFailedError(fields=["q"])
    vector, model = await search.query_vector(None, settings, query)
    hits = await search.hybrid(db, project_id, query, vector, model, limit=limit)
    return SearchResult(
        query=query,
        method=search.HYBRID if vector is not None else search.FULLTEXT,
        hits=[
            SearchHit(
                section_id=str(hit.section_id),
                report_id=str(hit.report_id),
                title=hit.title,
                origin=hit.origin,
                page=hit.page,
                content=hit.content,
                score=round(hit.score, 6),
                fulltext_rank=hit.fulltext_rank,
                vector_rank=hit.vector_rank,
            )
            for hit in hits
        ],
    )


@router.get("/reports/{report_id}", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def get_report(
    report_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> ReportInfo:
    """Ein Bericht mit Herkunft, Nutzungsrecht und Status der Verarbeitung."""
    return await _info(db, await load_report(db, principal, report_id))


@router.get(
    "/reports/{report_id}/file",
    response_class=FileResponse,
    responses={200: {"content": {"application/pdf": {}}, "description": "Die PDF-Datei"}},
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
)
async def report_file(
    report_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> FileResponse:
    """Die PDF-Datei zum Herunterladen, nie zur Anzeige im Browser."""
    report = await load_report(db, principal, report_id)
    path = Storage(settings.data_dir).report_path(report.sha256)
    if not path.exists():
        raise NotFoundError()
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=report.file_name,
        content_disposition_type="attachment",
        headers={"Cache-Control": "private, no-store"},
    )


@router.post(
    "/reports/{report_id}/process",
    status_code=202,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def process_report(
    report_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> ReportInfo:
    """Verarbeitet einen Bericht erneut, etwa nach einem Ausfall des Endpunkts."""
    report = await load_report(db, principal, report_id)
    job = await db.get(Job, report.job_id) if report.job_id else None
    if job is not None and job.status in OPEN:
        raise ReportBusyError()
    await _enqueue(db, report, principal)
    await audit.record(
        db,
        actor=principal.account_id,
        action=audit.REPORT_PROCESS,
        object_type="report",
        object_id=report.id,
        after={"job_id": str(report.job_id)},
    )
    return await _info(db, report)


@router.delete(
    "/reports/{report_id}", status_code=204, dependencies=[access(Access.MANAGER, ApiScope.JOBS)]
)
async def delete_report(
    report_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> Response:
    """Löscht Bericht, Abschnitte und Datei. Erstellte Beschreibungen behalten ihre Zitate."""
    report = await load_report(db, principal, report_id)
    job = await db.get(Job, report.job_id) if report.job_id else None
    if job is not None and job.status in OPEN:
        await queue.cancel(db, job.id)
    others = await db.scalar(
        select(func.count(Report.id)).where(Report.sha256 == report.sha256, Report.id != report.id)
    )
    before = {"titel": report.title, "herkunft": report.origin, "sha256": report.sha256}
    await db.delete(report)
    await db.flush()
    if not others:
        Storage(settings.data_dir).report_path(report.sha256).unlink(missing_ok=True)
    await audit.record(
        db,
        actor=principal.account_id,
        action=audit.REPORT_DELETE,
        object_type="report",
        object_id=report_id,
        before=before,
    )
    return Response(status_code=204)
