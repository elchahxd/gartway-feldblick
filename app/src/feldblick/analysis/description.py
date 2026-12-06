"""Bildbeschreibung durch ein Bild-Sprach-Modell als eigener, ungeprüfter Beleg.

Der Analyse-Worker liefert eine kurze Beschreibung je Sprache. Die Anwendung legt sie als
Beleg der Art `IMAGE_DESCRIPTION` zum Foto ab, mit Modell, Revision, Startwert und
Codeversion. Die neueste Beschreibung eines Fotos gilt. In der ökologischen Beschreibung
trägt sie Aussagen zu Aufbau und Struktur, nie allein ein Taxon oder eine Zahl
(`feldblick.summary.check`).
"""

from __future__ import annotations

import uuid
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import evidence
from feldblick.db.models import Evidence, EvidenceKind, Job, Photo
from feldblick.jobs.results import StoredFile, handles
from feldblick_protokoll import ImageDescriptionPayload, ResultEnvelope

TITLE = "Bildbeschreibung durch Modell, ungeprüft"


async def current(db: AsyncSession, photo_ids: list[uuid.UUID]) -> dict[uuid.UUID, Evidence]:
    """Die neueste Bildbeschreibung je Foto."""
    if not photo_ids:
        return {}
    rows = await db.scalars(
        select(Evidence)
        .where(Evidence.kind == EvidenceKind.IMAGE_DESCRIPTION, Evidence.photo_id.in_(photo_ids))
        .order_by(Evidence.created_at.desc(), Evidence.id.desc())
    )
    newest: dict[uuid.UUID, Evidence] = {}
    for row in rows:
        if row.photo_id is not None:
            newest.setdefault(row.photo_id, row)
    return newest


def as_json(row: Evidence) -> dict[str, Any]:
    content = row.content
    return {
        "beleg_id": str(row.id),
        "de": content.get("de", ""),
        "en": content.get("en", ""),
        "modell": content.get("modell"),
        "revision": content.get("revision"),
        "prompt_version": content.get("prompt_version"),
        "erstellt": row.created_at.isoformat(),
        "automatisch": True,
        "geprueft": False,
    }


@handles("image_description")
async def take_description(
    db: Any, job: Job, envelope: ResultEnvelope, _files: dict[str, StoredFile]
) -> None:
    """Legt die Beschreibung als Beleg zum Foto ab."""
    payload = cast(ImageDescriptionPayload, envelope.payload)
    if job.photo_id is None:
        return
    photo = await db.get(Photo, job.photo_id)
    if photo is None:
        return
    model = envelope.model
    await evidence.store(
        db,
        kind=EvidenceKind.IMAGE_DESCRIPTION,
        source=model.name,
        title=TITLE,
        citation=(
            f"Automatische Bildbeschreibung durch {model.name}, Revision "
            f"{model.revision[:12]}, ungeprüft"
        ),
        license_=None,
        url=None,
        content={
            "de": payload.de,
            "en": payload.en,
            "prompt_version": payload.prompt_version,
            "modell": model.name,
            "revision": model.revision,
            "startwert": envelope.seed,
            "codeversion": envelope.code_version,
            "auftrag": str(job.id),
            "automatisch": True,
            "geprueft": False,
        },
        project_id=photo.project_id,
        photo_id=photo.id,
    )
