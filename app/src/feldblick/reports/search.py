"""Hybride Suche in den Abschnitten der Berichte eines Projekts.

Zwei Listen werden unabhängig gebildet. Die Volltextsuche von PostgreSQL ordnet Abschnitte mit
`ts_rank_cd` nach der Anfrage in `websearch_to_tsquery('simple', …)`. Die Vektorsuche ordnet
nach dem Kosinusabstand der Einbettung zur Einbettung der Anfrage, nur für Abschnitte, deren
Einbettung vom selben Modell stammt und dieselbe Länge hat. Beide Listen werden mit Reciprocal
Rank Fusion verknüpft (Cormack, Clarke und Büttcher 2009): Jeder Abschnitt erhält die Summe
von 1/(K + Rang) über die Listen, in denen er vorkommt, mit K = 60. Jeder Treffer nennt seine
Ränge und seinen Wert, damit die Reihenfolge nachvollziehbar bleibt.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.db.models import Report, ReportSection, ReportStatus
from feldblick.errors import ModelEndpointError
from feldblick.llm.client import LlmClient
from feldblick.logs import get_logger

log = get_logger("feldblick.berichte")

RRF_K = 60
CANDIDATES = 50
MAX_QUERY = 300
# Die Suche in einer Anfrage wartet nicht länger auf die Einbettung der Anfrage.
QUERY_EMBED_SECONDS = 10.0
FULLTEXT = "volltext"
HYBRID = "hybrid"


@dataclass(frozen=True)
class Hit:
    section_id: uuid.UUID
    report_id: uuid.UUID
    page: int
    content: str
    title: str
    origin: str
    rights: str
    uploaded_at: datetime
    fulltext_rank: int | None
    vector_rank: int | None
    score: float

    def ranks(self) -> dict[str, Any]:
        return {
            "volltext_rang": self.fulltext_rank,
            "vektor_rang": self.vector_rank,
            "rrf": round(self.score, 6),
        }


async def query_vector(
    llm: LlmClient | None, settings: Settings, text: str
) -> tuple[list[float] | None, str | None]:
    """Einbettung der Anfrage. Ohne Modell oder bei einem Fehler des Endpunkts keine."""
    model = settings.llm_embedding_model
    if not model:
        return None, None
    try:
        async with asyncio.timeout(QUERY_EMBED_SECONDS):
            if llm is not None:
                vectors = await llm.embed([text])
            else:
                async with LlmClient(settings) as client:
                    vectors = await client.embed([text])
    except (ModelEndpointError, TimeoutError):
        log.info("bericht_suche_ohne_einbettung")
        return None, None
    return (vectors[0], model) if vectors else (None, None)


async def hybrid(
    db: AsyncSession,
    project_id: uuid.UUID,
    query: str,
    vector: list[float] | None = None,
    model: str | None = None,
    *,
    limit: int = 10,
) -> list[Hit]:
    """Abschnitte fertig verarbeiteter Berichte des Projekts, nach RRF geordnet."""
    text = " ".join(query.split())[:MAX_QUERY]
    ready = (Report.project_id == project_id, Report.status == ReportStatus.READY)
    ranks: dict[uuid.UUID, dict[str, int]] = {}
    if text:
        tsquery = func.websearch_to_tsquery("simple", text)
        rows = await db.scalars(
            select(ReportSection.id)
            .join(Report, Report.id == ReportSection.report_id)
            .where(*ready, ReportSection.search.op("@@")(tsquery))
            .order_by(func.ts_rank_cd(ReportSection.search, tsquery).desc(), ReportSection.id)
            .limit(CANDIDATES)
        )
        for rank, section_id in enumerate(rows, start=1):
            ranks.setdefault(section_id, {})["volltext"] = rank
    if vector is not None and model:
        rows = await db.scalars(
            select(ReportSection.id)
            .join(Report, Report.id == ReportSection.report_id)
            .where(
                *ready,
                Report.embedding_model == model,
                ReportSection.embedding.is_not(None),
                func.vector_dims(ReportSection.embedding) == len(vector),
            )
            .order_by(ReportSection.embedding.cosine_distance(vector), ReportSection.id)
            .limit(CANDIDATES)
        )
        for rank, section_id in enumerate(rows, start=1):
            ranks.setdefault(section_id, {})["vektor"] = rank
    scores = {key: sum(1.0 / (RRF_K + r) for r in found.values()) for key, found in ranks.items()}
    best = sorted(scores, key=lambda key: (-scores[key], str(key)))[:limit]
    if not best:
        return []
    pairs = await db.execute(
        select(ReportSection, Report)
        .join(Report, Report.id == ReportSection.report_id)
        .where(ReportSection.id.in_(best))
    )
    found = {section.id: (section, report) for section, report in pairs}
    hits = []
    for key in best:
        section, report = found[key]
        hits.append(
            Hit(
                section_id=section.id,
                report_id=report.id,
                page=section.page,
                content=section.content,
                title=report.title,
                origin=report.origin,
                rights=report.rights,
                uploaded_at=report.created_at,
                fulltext_rank=ranks[key].get("volltext"),
                vector_rank=ranks[key].get("vektor"),
                score=scores[key],
            )
        )
    return hits
