"""Volksnamen zu wissenschaftlichen Namen aus den Taxa der Kandidatenlisten."""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import Taxon


async def vernacular(db: AsyncSession, names: Iterable[str]) -> dict[str, dict[str, str | None]]:
    """Deutscher und englischer Name je wissenschaftlichem Namen, soweit bekannt."""
    wanted = sorted({n for n in names if n})
    if not wanted:
        return {}
    rows = await db.execute(
        select(Taxon.canonical_name, Taxon.name_de, Taxon.name_en).where(
            Taxon.canonical_name.in_(wanted)
        )
    )
    found: dict[str, dict[str, str | None]] = {}
    for name, de, en in rows:
        entry = found.setdefault(name, {"de": None, "en": None})
        entry["de"] = entry["de"] or de
        entry["en"] = entry["en"] or en
    return {k: v for k, v in found.items() if v["de"] or v["en"]}
