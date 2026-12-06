"""Satz 6: Begutachtungs-Prüfsatz eines Projekts als Manifest.

Der Satz wächst mit jeder abgeschlossenen Begutachtung in der Datenbank (`begutachtung-
<projekt>`, Version `laufend`). Diese Ausgabe schreibt den aktuellen Stand als Manifest im
einheitlichen Format, etwa für einen Nachtest nach einer neuen Modellkonfiguration. Fotos
bleiben im System. Statt einer Adresse nennt jeder Eintrag die Kennung des Fotos.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import __version__
from feldblick.db.models import Dataset, DatasetItem, Split
from feldblick.validation import licenses
from feldblick.validation import manifest as manifest_module
from feldblick.validation.manifest import SPECIAL_LICENSES, Entry, Manifest, Source
from feldblick.validation.split import CALIBRATION, TEST

VERSION = "laufend"


def _license(raw: str) -> str:
    if raw in SPECIAL_LICENSES:
        return raw
    code = licenses.normalize(raw)
    return code if code and not licenses.restricted(code) else "intern"


async def export(db: AsyncSession, project_id: uuid.UUID, folder: Path) -> Manifest:
    slug = f"begutachtung-{project_id}"
    dataset = await db.scalar(
        select(Dataset).where(Dataset.slug == slug, Dataset.version == VERSION)
    )
    if dataset is None:
        raise LookupError("Für dieses Projekt gibt es noch keine Begutachtung.")
    items = list(
        await db.scalars(
            select(DatasetItem)
            .where(DatasetItem.dataset_id == dataset.id)
            .order_by(DatasetItem.external_id)
        )
    )
    entries = [
        Entry(
            id=f"begutachtung-{item.external_id}",
            source="begutachtung",
            external_id=item.external_id,
            sha256=item.sha256,
            license=_license(item.license),
            creator=item.creator,
            source_dataset=item.source_dataset,
            labels=item.labels | {"foto_id": str(item.photo_id) if item.photo_id else None},
            split=TEST if item.split is Split.TEST else CALIBRATION,
        )
        for item in items
    ]
    now = datetime.now(UTC).replace(microsecond=0)
    built = Manifest(
        slug=slug,
        name=f"Begutachtung im Projekt {project_id}",
        kind="REVIEW",
        built_at=now,
        code_version=__version__,
        seed=0,
        selection={
            "regel": "Zufallsstichprobe als Prüfteil, Prüfliste als Kalibrierteil (E-099)",
        },
        sources=[
            Source(
                name="Begutachtungen im Projekt",
                license="Lizenz je Foto",
                citation=f"Begutachtungen im Projekt {project_id}, Stand {now:%d.%m.%Y}.",
                retrieved_at=now,
            )
        ],
        counts={
            "stichprobe": sum(1 for e in entries if e.split == TEST),
            "pruefliste": sum(1 for e in entries if e.split == CALIBRATION),
        },
        entries=entries,
    )
    manifest_module.write(built, folder)
    return built
