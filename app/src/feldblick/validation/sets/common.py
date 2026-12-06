"""Gemeinsamer Rahmen für den Bau der Prüfsätze."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from feldblick import __version__
from feldblick.photos.derivatives import oriented_rgb, perceptual_hash
from feldblick.validation import manifest as manifest_module
from feldblick.validation.manifest import Entry, Kind, Manifest, Source

SEED = 20_261_201
PARALLEL = 8

Image.MAX_IMAGE_PIXELS = 300_000_000


@dataclass
class Context:
    """Orte und Werkzeuge eines Baulaufs."""

    data_root: Path
    repo_root: Path
    http: httpx.AsyncClient
    seed: int = SEED
    log: Callable[[str], None] = print
    now: datetime = field(default_factory=lambda: datetime.now(UTC).replace(microsecond=0))

    def data(self, slug: str) -> Path:
        path = self.data_root / slug
        path.mkdir(parents=True, exist_ok=True)
        return path

    def manifest_dir(self, slug: str) -> Path:
        return self.repo_root / "daten" / "pruefsaetze" / slug

    def datasheet(self, slug: str) -> Path:
        return self.repo_root / "docs" / "validierung" / "pruefsaetze" / f"{slug}.md"

    def cached_json(self, slug: str, name: str) -> Any | None:
        path = self.data(slug) / "abfragen" / name
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def store_json(self, slug: str, name: str, value: Any) -> None:
        path = self.data(slug) / "abfragen" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


async def bounded[T](
    tasks: Iterable[Callable[[], Awaitable[T]]], parallel: int = PARALLEL
) -> list[T]:
    """Führt Aufgaben mit höchstens `parallel` gleichzeitig aus, Ergebnis in Reihenfolge."""
    limit = asyncio.Semaphore(parallel)

    async def one(task: Callable[[], Awaitable[T]]) -> T:
        async with limit:
            return await task()

    return list(await asyncio.gather(*(one(t) for t in tasks)))


def phash_of(path: Path) -> str:
    with Image.open(path) as image:
        image.draft("RGB", (512, 512))
        return perceptual_hash(oriented_rgb(image))


async def phashes(paths: dict[str, Path]) -> dict[str, str]:
    keys = sorted(paths)
    values = await bounded([partial(asyncio.to_thread, phash_of, paths[k]) for k in keys], 4)
    return dict(zip(keys, values, strict=True))


def finish(
    ctx: Context,
    *,
    slug: str,
    name: str,
    kind: Kind,
    selection: dict[str, Any],
    sources: list[Source],
    counts: dict[str, Any],
    entries: list[Entry],
) -> Manifest:
    """Schreibt das Manifest ins Repository und liefert es zurück."""
    built = Manifest(
        slug=slug,
        name=name,
        kind=kind,
        built_at=ctx.now,
        code_version=__version__,
        seed=ctx.seed,
        selection=selection,
        sources=sources,
        counts=counts | {"eintraege": len(entries)},
        entries=sorted(entries, key=lambda e: e.id),
    )
    manifest_module.write(built, ctx.manifest_dir(slug))
    ctx.log(f"{slug}: {len(entries)} Einträge im Manifest")
    return built
