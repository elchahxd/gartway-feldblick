"""Freigaben finden, deren Zugang in einem Protokoll steht, ohne den Zugang auszugeben."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import hash_token
from feldblick.db.models import Survey, SurveyShare

# Pfade der Leseansicht und ihrer Daten, wie sie in Zugriffsprotokollen stehen.
_SHARE_PATH = re.compile(r"/(?:oeffentlich|api/v1/public)/+(?P<token>[A-Za-z0-9_-]{16,})", re.I)


@dataclass(frozen=True)
class FoundShare:
    share_id: str
    survey_name: str
    created_at: datetime
    revoked: bool


def token_hashes(lines: Iterable[str]) -> set[str]:
    """Hashes aller Zugänge in Pfaden von Freigaben, Zeile für Zeile gelesen."""
    hashes: set[str] = set()
    for line in lines:
        hashes.update(hash_token(m.group("token")) for m in _SHARE_PATH.finditer(line))
    return hashes


async def shares_with_hashes(db: AsyncSession, hashes: set[str]) -> list[FoundShare]:
    if not hashes:
        return []
    rows = await db.execute(
        select(SurveyShare, Survey.name)
        .join(Survey, Survey.id == SurveyShare.survey_id)
        .where(SurveyShare.token_hash.in_(hashes))
        .order_by(SurveyShare.created_at)
    )
    return [
        FoundShare(str(share.id), name, share.created_at, share.revoked_at is not None)
        for share, name in rows.all()
    ]
