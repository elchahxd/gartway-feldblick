"""Abschnitte aus Berichten als Einträge des Belegpakets.

Für jedes bestätigte Taxon sucht die hybride Suche in den Berichten des Projekts. Als passend
gilt nur ein Abschnitt, der den wissenschaftlichen Namen wörtlich enthält. Aus ihm wird der Satz
mit dem Namen zitiert, mit Titel des Berichts und Seite. Ein Bericht ist eine Quelle, deshalb
beginnt der Eintrag mit „Laut …“, und die Belegprüfung verlangt diese Form auch in jedem Satz,
der sich auf ihn stützt. Der Abschnitt wird zusätzlich als Beleg mit Herkunft, Nutzungsrecht und
den Rängen der Suche abgelegt.
"""

from __future__ import annotations

import re
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import evidence
from feldblick.config import Settings
from feldblick.db.models import EvidenceKind, Taxon
from feldblick.llm.client import LlmClient
from feldblick.reports import search
from feldblick.reports.sections import SENTENCE
from feldblick.summary import check
from feldblick.summary.package import REPORT, Item

MAX_QUOTES = 4
MAX_EXCERPT = 240
MAX_TITLE = 100


def _pattern(name: str) -> re.Pattern[str]:
    words = r"\s+".join(re.escape(part) for part in name.split())
    return re.compile(rf"(?<!\w){words}(?!\w)", re.IGNORECASE)


def excerpt(content: str, name: str) -> str | None:
    """Der Satz mit dem Namen, bei Überlänge ein Ausschnitt um den Namen. None ohne Namen."""
    pattern = _pattern(name)
    sentence = next((s for s in SENTENCE.split(content) if pattern.search(s)), None)
    if sentence is None:
        return None
    sentence = sentence.strip()
    if len(sentence) <= MAX_EXCERPT:
        return sentence
    match = pattern.search(sentence)
    assert match is not None
    start = max(0, match.start() - MAX_EXCERPT // 3)
    end = min(len(sentence), start + MAX_EXCERPT)
    if start > 0:
        start = sentence.find(" ", start) + 1
    if end < len(sentence):
        end = sentence.rfind(" ", start, end)
    part = sentence[start:end].strip()
    return f"{'… ' if start > 0 else ''}{part}{' …' if end < len(sentence) else ''}"


def short_title(title: str) -> str:
    flat = " ".join(title.split())
    return flat if len(flat) <= MAX_TITLE else flat[:MAX_TITLE].rsplit(" ", 1)[0] + " …"


async def quote_items(
    db: AsyncSession,
    settings: Settings | None,
    llm: LlmClient | None,
    project_id: uuid.UUID,
    taxa: list[Taxon],
    genera: set[str],
) -> list[Item]:
    """Höchstens `MAX_QUOTES` Zitate, je bestätigtem Taxon das am besten passende."""
    items: list[Item] = []
    for taxon in taxa:
        if len(items) == MAX_QUOTES:
            break
        name = taxon.canonical_name
        vector, model = (None, None)
        if settings is not None:
            query = f"{name} {taxon.name_de or ''}".strip()
            vector, model = await search.query_vector(llm, settings, query)
        hits = await search.hybrid(db, project_id, name, vector, model)
        for hit in hits:
            quoted = excerpt(hit.content, name)
            if quoted is None:
                continue
            items.append(await _item(db, project_id, taxon, hit, quoted, genera, model))
            break
    return items


async def _item(
    db: AsyncSession,
    project_id: uuid.UUID,
    taxon: Taxon,
    hit: search.Hit,
    quoted: str,
    genera: set[str],
    model: str | None,
) -> Item:
    name = taxon.canonical_name
    title = short_title(hit.title)
    names = list(dict.fromkeys([name, *check.scientific_names(quoted, genera)]))
    evidence_id = await evidence.store(
        db,
        kind=EvidenceKind.REPORT,
        source=hit.origin,
        title=hit.title,
        citation=f"{hit.title}. {hit.origin}. Seite {hit.page}.",
        license_=hit.rights,
        url=None,
        content={
            "bericht_id": str(hit.report_id),
            "abschnitt_id": str(hit.section_id),
            "seite": hit.page,
            "auszug": quoted,
            "suche": {
                "anfrage": name,
                "verfahren": search.HYBRID if model else search.FULLTEXT,
                **hit.ranks(),
            },
        },
        retrieved_at=hit.uploaded_at,
        project_id=project_id,
    )
    return Item(
        key=f"bericht:{hit.section_id}:{taxon.id}",
        kind=REPORT,
        de=f"Laut dem Bericht „{title}“, Seite {hit.page}, heißt es „{quoted}“.",
        en=f"According to the report “{title}”, page {hit.page}, it says “{quoted}”.",
        names=names,
        numbers=[hit.page],
        protection=bool(check.PROTECTION_TERMS.search(quoted)),
        refs={"beleg": [str(evidence_id)], "bericht": [str(hit.report_id)]},
        source=title,
    )
