"""Kleine Beispielprüfsätze aus erzeugten Bildern für den Entwicklungsbetrieb.

Die Sätze erlauben Läufe gegen den Simulator, ohne dass ein echter Prüfsatz gebaut ist. Die
Bilder sind Farbflächen mit Rauschen, je Klasse eine eigene Grundfarbe. Sie tragen die Lizenz
„erzeugt“ und zeigen nichts Echtes. Kennzahlen aus diesen Läufen sind Simulatorwerte.
"""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
from PIL import Image, ImageFilter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import Dataset
from feldblick.validation import build
from feldblick.validation import manifest as manifest_module
from feldblick.validation.manifest import Entry, Kind, Manifest, Source

SPECIES_SLUG = "beispiel-arten"
CAPTURE_SLUG = "beispiel-aufnahmearten"
SPECIES = 12
PER_SPECIES = 8
CAPTURE_CLASSES = ("CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL")
PER_CLASS = 8
EDGE = 160
SEED = 20261202
BUILT = datetime(2026, 12, 2, tzinfo=UTC)
CREATOR = "Entwicklungsbetrieb von Feldblick"
# Fundort und Datum der Beispiele, verallgemeinert auf die Zelle von 0,1 Grad wie bei echten
# Prüfsätzen. Ohne Fundort ließe sich das Vorwissen auf dem Kalibrierteil nicht messen, und der
# Entwicklungsbetrieb zeigte jede Menge mit Vorwissen als nicht kalibriert.
CELL = {"lat": 52.05, "lon": 11.45}
OBSERVED = "2026-07-15"
SOURCE = Source(
    name="Erzeugte Beispielbilder",
    license="erzeugt",
    citation="Im Code erzeugte Farbflächen ohne Inhalt, nur für Läufe gegen den Simulator.",
)


def _image(rng: np.random.Generator, hue: float) -> bytes:
    """Farbfläche mit weichem Rauschen in einer Grundfarbe."""
    base = np.array(
        [
            0.5 + 0.35 * np.cos(2 * np.pi * hue),
            0.5 + 0.35 * np.cos(2 * np.pi * (hue - 1 / 3)),
            0.5 + 0.35 * np.cos(2 * np.pi * (hue - 2 / 3)),
        ]
    )
    noise = rng.normal(0, 0.18, size=(EDGE // 8, EDGE // 8, 3))
    small = np.clip(base + noise, 0, 1)
    picture = Image.fromarray((small * 255).astype(np.uint8), "RGB").resize(
        (EDGE, EDGE), Image.Resampling.BICUBIC
    )
    buffer = io.BytesIO()
    picture.filter(ImageFilter.GaussianBlur(2)).save(buffer, "PNG")
    return buffer.getvalue()


def _split(key: str) -> Literal["kalibrierung", "pruefung"]:
    share = int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "kalibrierung" if share < 0.4 else "pruefung"


def _write(
    root: Path,
    target: Path,
    slug: str,
    name: str,
    kind: Kind,
    rows: list[tuple[str, bytes, dict[str, Any]]],
) -> Path:
    entries = []
    for key, data, labels in rows:
        file = f"bilder/{key}.png"
        path = root / slug / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        entries.append(
            Entry(
                id=key,
                source="erzeugt",
                external_id=key,
                file=file,
                sha256=hashlib.sha256(data).hexdigest(),
                license="erzeugt",
                creator=CREATOR,
                source_dataset="Erzeugte Beispielbilder",
                labels=labels,
                split=_split(key),
            )
        )
    manifest = Manifest(
        slug=slug,
        name=name,
        kind=kind,
        built_at=BUILT,
        code_version="beispiel",
        seed=SEED,
        selection={"art": "erzeugt"},
        sources=[SOURCE],
        counts={"eintraege": len(entries)},
        entries=entries,
    )
    return manifest_module.write(manifest, target / slug)


def species_rows(candidates: Path) -> list[tuple[str, bytes, dict[str, Any]]]:
    taxa = json.loads(candidates.read_text(encoding="utf-8"))["taxa"][:SPECIES]
    rng = np.random.default_rng(SEED)
    rows = []
    for index, taxon in enumerate(taxa):
        for number in range(PER_SPECIES):
            key = f"art-{taxon['taxon_key']}-{number}"
            labels = {
                "taxon_key": int(taxon["taxon_key"]),
                "name": taxon["canonical_name"],
                "gattung": taxon.get("genus"),
                "familie": taxon.get("family"),
                "beobachtet": OBSERVED,
                "zelle": CELL,
            }
            rows.append((key, _image(rng, index / SPECIES), labels))
    return rows


def capture_rows() -> list[tuple[str, bytes, dict[str, Any]]]:
    rng = np.random.default_rng(SEED + 1)
    return [
        (f"klasse-{c.lower()}-{n}", _image(rng, i / len(CAPTURE_CLASSES)), {"klasse": c})
        for i, c in enumerate(CAPTURE_CLASSES)
        for n in range(PER_CLASS)
    ]


async def load(db: AsyncSession, datasets_root: Path, work: Path, candidates: Path) -> list[str]:
    """Legt die Beispielsätze an, falls sie fehlen. Gibt die neu geladenen Kennungen zurück."""
    loaded = []
    plans: list[tuple[str, str, Kind, Callable[[], list[tuple[str, bytes, dict[str, Any]]]]]] = [
        (
            SPECIES_SLUG,
            "Beispielsatz für Arten (erzeugt)",
            "SPECIES",
            lambda: species_rows(candidates),
        ),
        (CAPTURE_SLUG, "Beispielsatz für Aufnahmearten (erzeugt)", "CAPTURE_KIND", capture_rows),
    ]
    for slug, name, kind, rows in plans:
        if await db.scalar(select(Dataset.id).where(Dataset.slug == slug)) is not None:
            continue
        path = _write(datasets_root, work, slug, name, kind, rows())
        await build.load(db, path)
        loaded.append(slug)
    return loaded
