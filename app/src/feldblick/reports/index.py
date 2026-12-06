"""Verarbeitung eines Berichts als Auftrag des App-Workers.

Die Aufgabe `report_index` gewinnt den Text je Seite in einem Kindprozess, bildet Abschnitte,
fragt Einbettungen über `/v1/embeddings` ab, sofern `LLM_EMBEDDING_MODEL` gesetzt ist, und
legt die Abschnitte ab. Ohne Modell für Einbettungen findet die Suche Abschnitte nur über den
Volltext. Fehler der Datei beenden den Auftrag mit dem Status FAILED des Berichts, Fehler des
Endpunkts lassen den Auftrag nach den Regeln der Warteschlange wiederholen.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.db.models import Job, Report, ReportSection, ReportStatus
from feldblick.errors import ModelInvalidResponseError, NotFoundError
from feldblick.llm.client import LlmClient
from feldblick.logs import get_logger
from feldblick.photos.storage import Storage
from feldblick.reports.extract import ExtractError, extract
from feldblick.reports.sections import Section, split_pages
from feldblick.worker import app_task

log = get_logger("feldblick.berichte")

TASK = "report_index"
EMBED_BATCH = 32


async def embed(settings: Settings, sections: list[Section]) -> list[list[float]] | None:
    """Einbettungen aller Abschnitte in Gruppen. None ohne eingestelltes Modell."""
    if not settings.llm_embedding_model:
        return None
    vectors: list[list[float]] = []
    async with LlmClient(settings) as llm:
        for start in range(0, len(sections), EMBED_BATCH):
            batch = [s.content for s in sections[start : start + EMBED_BATCH]]
            found = await llm.embed(batch)
            if len(found) != len(batch):
                raise ModelInvalidResponseError()
            vectors += found
    if len({len(v) for v in vectors}) > 1 or any(not v for v in vectors):
        raise ModelInvalidResponseError()
    return vectors


async def _clear(db: AsyncSession, report: Report) -> None:
    await db.execute(delete(ReportSection).where(ReportSection.report_id == report.id))


@app_task(TASK)
async def run(db: AsyncSession, settings: Settings, job: Job) -> dict[str, Any]:
    """Text, Abschnitte und Einbettungen eines Berichts."""
    report = await db.get(Report, uuid.UUID(str(job.params["report_id"])))
    if report is None:
        raise NotFoundError()
    path = Storage(settings.data_dir).report_path(report.sha256)
    try:
        if not path.exists():
            raise ExtractError("datei_fehlt")
        pages = await extract(path)
        sections = split_pages(pages)
        if not sections:
            raise ExtractError("kein_text")
    except ExtractError as error:
        await _clear(db, report)
        report.status = ReportStatus.FAILED
        report.error_code = error.code
        report.sections = 0
        report.processed_at = datetime.now(UTC)
        log.info("bericht_fehler", extra={"bericht": str(report.id), "code": error.code})
        return {"status": "fehler", "code": error.code}
    vectors = await embed(settings, sections)
    await _clear(db, report)
    db.add_all(
        ReportSection(
            report_id=report.id,
            position=position,
            page=section.page,
            content=section.content,
            embedding=vectors[position] if vectors is not None else None,
        )
        for position, section in enumerate(sections)
    )
    report.status = ReportStatus.READY
    report.error_code = None
    report.pages = len(pages)
    report.sections = len(sections)
    report.embedding_model = settings.llm_embedding_model if vectors is not None else None
    report.processed_at = datetime.now(UTC)
    await db.flush()
    log.info(
        "bericht_verarbeitet",
        extra={"bericht": str(report.id), "seiten": len(pages), "abschnitte": len(sections)},
    )
    return {
        "seiten": len(pages),
        "abschnitte": len(sections),
        "einbettungen": report.embedding_model,
    }
