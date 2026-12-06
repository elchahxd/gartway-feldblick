"""Bau aller Prüfsätze, Datenblätter und Übernahme in die Datenbank.

`make pruefsaetze` ruft `feldblick pruefsaetze bauen --alle` auf. Jeder Satz setzt nach einem
Abbruch fort, weil Abfragen und Dateien im Datenverzeichnis bleiben. Nach jedem Satz
entsteht sein Datenblatt aus dem Manifest neu.
"""

from __future__ import annotations

import importlib
from collections.abc import Awaitable, Callable
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import Dataset, DatasetItem, DatasetKind, Split
from feldblick.validation import datasheets, fetch
from feldblick.validation import manifest as manifest_module
from feldblick.validation.manifest import SPLIT_DB, Manifest
from feldblick.validation.sets.common import Context

# Reihenfolge zählt: Satz 3 nutzt Bilder aus den Sätzen 1, 2 und 4.
SETS = {
    "pflanzen-de-2026": "feldblick.validation.sets.plants",
    "baumkronen-neon": "feldblick.validation.sets.crowns",
    "blueten-ewd": "feldblick.validation.sets.flowers",
    "aufnahmearten": "feldblick.validation.sets.capture",
    "belegpakete": "feldblick.validation.sets.evidence",
}


def builder(slug: str) -> Callable[[Context], Awaitable[Manifest]]:
    module = importlib.import_module(SETS[slug])
    build: Callable[[Context], Awaitable[Manifest]] = module.build
    return build


async def build(
    slugs: list[str], data_root: Path, repo_root: Path, log: Callable[[str], None] = print
) -> list[Manifest]:
    built: list[Manifest] = []
    async with fetch.client() as http:
        ctx = Context(data_root=data_root, repo_root=repo_root, http=http, log=log)
        for slug in slugs:
            log(f"{slug}: Bau beginnt")
            manifest = await builder(slug)(ctx)
            datasheets.write(manifest, ctx)
            built.append(manifest)
    return built


async def load(db: AsyncSession, path: Path, project_id: object = None) -> Dataset:
    """Übernimmt ein Manifest als Prüfsatz mit Einträgen. Eine vorhandene Version wird ersetzt."""
    manifest = manifest_module.read(path)
    version = manifest.built_at.strftime("%Y%m%d")
    existing = await db.scalar(
        select(Dataset).where(Dataset.slug == manifest.slug, Dataset.version == version)
    )
    if existing is not None:
        await db.execute(delete(DatasetItem).where(DatasetItem.dataset_id == existing.id))
        dataset = existing
    else:
        dataset = Dataset(slug=manifest.slug, version=version, name=manifest.name)
        db.add(dataset)
    dataset.name = manifest.name
    dataset.kind = DatasetKind(manifest.kind)
    dataset.manifest_path = str(path)
    dataset.manifest_sha256 = manifest_module.sha256(path)
    dataset.item_count = len(manifest.entries)
    dataset.licenses = manifest.licenses()
    await db.flush()
    for entry in manifest.entries:
        db.add(
            DatasetItem(
                dataset_id=dataset.id,
                external_id=entry.id,
                source=entry.source,
                media_url=str(entry.media_url) if entry.media_url else None,
                sha256=entry.sha256,
                license=entry.license,
                creator=entry.creator,
                source_dataset=entry.source_dataset,
                labels=entry.labels | ({"datei": entry.file} if entry.file else {}),
                split=Split(SPLIT_DB[entry.split]),
                duplicate_group=entry.duplicate_group,
            )
        )
    await db.flush()
    return dataset
