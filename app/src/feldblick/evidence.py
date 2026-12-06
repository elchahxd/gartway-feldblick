"""Belege für Angaben aus fremden Quellen und aus Analysen.

Ein Beleg hält Quelle, Titel, Zitierweise, Lizenz, Adresse, Abrufzeit, Inhalt und
Prüfsumme. Derselbe Inhalt aus derselben Quelle wird je Projekt und Foto nur einmal
abgelegt.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import Evidence, EvidenceKind


def digest(content: Any) -> str:
    raw = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


async def store(
    db: AsyncSession,
    *,
    kind: EvidenceKind,
    source: str,
    title: str,
    citation: str,
    license_: str | None,
    url: str | None,
    content: dict[str, Any],
    retrieved_at: datetime | None = None,
    sha256: str | None = None,
    project_id: uuid.UUID | None = None,
    photo_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Legt einen Beleg an oder gibt den vorhandenen mit gleicher Prüfsumme zurück."""
    checksum = sha256 or digest(content)
    short_url = url[:1000] if url else None
    query = select(Evidence.id).where(
        Evidence.sha256 == checksum,
        Evidence.kind == kind,
        Evidence.url.is_(None) if short_url is None else Evidence.url == short_url,
        Evidence.project_id.is_(None) if project_id is None else Evidence.project_id == project_id,
        Evidence.photo_id.is_(None) if photo_id is None else Evidence.photo_id == photo_id,
    )
    existing = await db.scalar(query.limit(1))
    if existing is not None:
        return existing
    row = Evidence(
        kind=kind,
        source=source[:120],
        title=title[:300],
        citation=citation,
        license=license_[:120] if license_ else None,
        url=short_url,
        content=content,
        sha256=checksum,
        project_id=project_id,
        photo_id=photo_id,
    )
    if retrieved_at is not None:
        row.retrieved_at = retrieved_at
    db.add(row)
    await db.flush()
    return row.id


def as_json(row: Evidence) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "kind": row.kind.value,
        "source": row.source,
        "title": row.title,
        "citation": row.citation,
        "license": row.license,
        "url": row.url,
        "retrieved_at": row.retrieved_at.isoformat(),
        "sha256": row.sha256,
    }


async def load(db: AsyncSession, ids: list[Any]) -> list[dict[str, Any]]:
    """Belege in der angegebenen Reihenfolge, fehlende werden übergangen."""
    keys = [uuid.UUID(str(i)) for i in ids]
    if not keys:
        return []
    rows = {e.id: e for e in await db.scalars(select(Evidence).where(Evidence.id.in_(keys)))}
    return [as_json(rows[key]) for key in keys if key in rows]
