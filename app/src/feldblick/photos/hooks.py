"""Schritte nach dem Upload und nach dem Setzen eines Ortes.

Hier hängen sich die folgenden Bausteine ein: Analyseaufträge, Zuordnung zur
Probefläche und Lebensraumkontext.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis import chain
from feldblick.db.models import Photo
from feldblick.photos import privacy
from feldblick.surveys import assign

MISSING_LOCATION = {"code": "ort_fehlt"}


async def after_upload(
    db: AsyncSession, photo_ids: list[uuid.UUID], created_by: uuid.UUID | None = None
) -> None:
    """Vermerkt fehlende Orte und legt die Bildzuordnung als ersten Analyseauftrag an.

    Liegt ein Foto in einer aktiv freigegebenen Erhebung, folgt die Erkennung von Personen und
    Kennzeichen für die Leseansicht."""
    if not photo_ids:
        return
    photos = list(await db.scalars(select(Photo).where(Photo.id.in_(photo_ids))))
    for photo in photos:
        if photo.location is None and MISSING_LOCATION not in photo.quality_findings:
            photo.quality_findings = [*photo.quality_findings, MISSING_LOCATION]
        elif photo.survey_id is not None:
            await assign.assign_photo(db, photo)
        await chain.enqueue_capture_kind(db, photo)
    await db.flush()
    await privacy.ensure_for_shared(db, photos, created_by)


async def after_location(db: AsyncSession, photo: Photo) -> None:
    """Ein neuer Ort ist gesetzt. Die Zuordnung zur Probefläche folgt ihm."""
    await db.flush()
    if photo.survey_id is not None:
        await assign.assign_photo(db, photo)
    await db.flush()
