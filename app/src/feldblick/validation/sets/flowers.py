"""Satz 4: Blüten zählen mit dem Eindhoven Wildflower Dataset.

Der Satz enthält Draufsichten auf etwa einen Quadratmeter Vegetation mit einem Rahmen je
Blüte oder Blütenstand. Gezogen werden je Landschaftstyp eine feste Zahl von Fotos aus
Grünland, Acker und Straßenrand, nach Dateiname sortiert und mit festem Startwert. Die
Dateiliste des Datensatzes wird im Datenverzeichnis zwischengespeichert.
"""

from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from functools import partial
from typing import Any

import numpy as np

from feldblick.validation import fetch, split
from feldblick.validation.manifest import Entry, Manifest, Source
from feldblick.validation.sets.common import Context, bounded, finish

SLUG = "blueten-ewd"
NAME = "Blüten zählen, Eindhoven Wildflower Dataset"
DOI = "10.34894/U4VQJ6"
API = "https://dataverse.nl/api"
LISTING = f"{API}/datasets/:persistentId/?persistentId=doi:{DOI}"
PER_TYPE = {"Grassland": 30, "Cropland": 15, "Roadside": 15}
PATCH_M2 = 1.0


def access_url(file_id: int) -> str:
    return f"{API}/access/datafile/{file_id}"


async def listing(ctx: Context, slug: str) -> dict[str, Any]:
    cached = ctx.cached_json(slug, "dataverse.json")
    if cached is None:
        response = await ctx.http.get(LISTING)
        response.raise_for_status()
        cached = response.json()
        ctx.store_json(slug, "dataverse.json", cached)
    return dict(cached)


def pairs(data: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """Fotos mit Annotation je Landschaftstyp. Schlüssel ist der Dateiname ohne Endung."""
    files = {
        f["dataFile"]["filename"]: f["dataFile"] for f in data["data"]["latestVersion"]["files"]
    }
    result: dict[str, dict[str, dict[str, Any]]] = {}
    for name, image in files.items():
        if not name.endswith(".jpg"):
            continue
        stem = name[:-4]
        annotation = files.get(f"{stem}.xml")
        if annotation is None:
            continue
        kind = stem.rsplit("-", 1)[-1]
        result.setdefault(kind, {})[stem] = {"bild": image, "annotation": annotation}
    return result


def draw(stems: list[str], count: int, seed: int, kind: str) -> list[str]:
    """Feste Stichprobe je Landschaftstyp, unabhängig von anderen Typen."""
    ordered = sorted(stems)
    rng = np.random.default_rng([seed, zlib.crc32(kind.encode("utf-8"))])
    picks = rng.choice(len(ordered), size=min(count, len(ordered)), replace=False)
    return sorted(ordered[int(i)] for i in picks)


def parse(text: bytes) -> dict[str, Any]:
    root = ET.fromstring(text)  # noqa: S314 - Datei aus der Quelle, Prüfsumme im Manifest
    boxes: list[list[int]] = []
    species: Counter[str] = Counter()
    for item in root.iter("object"):
        box = item.find("bndbox")
        if box is None:
            continue
        boxes.append([int(float(box.findtext(k) or 0)) for k in ("xmin", "ymin", "xmax", "ymax")])
        species[(item.findtext("name") or "").strip()] += 1
    size = root.find("size")
    return {
        "blueten": boxes,
        "arten": dict(sorted(species.items())),
        "breite": int(size.findtext("width") or 0) if size is not None else 0,
        "hoehe": int(size.findtext("height") or 0) if size is not None else 0,
    }


async def fetch_pair(ctx: Context, slug: str, stem: str, pair: dict[str, Any]) -> dict[str, Any]:
    folder = ctx.data(slug) / "bilder"
    image = await fetch.download(ctx.http, access_url(pair["bild"]["id"]), folder / f"{stem}.jpg")
    note = folder / f"{stem}.xml"
    await fetch.download(ctx.http, access_url(pair["annotation"]["id"]), note)
    return {"sha256": image, "labels": parse(await asyncio.to_thread(note.read_bytes))}


def source(ctx: Context) -> Source:
    return Source(
        name="Eindhoven Wildflower Dataset",
        url=f"https://doi.org/{DOI}",
        license="CC-BY-4.0",
        citation=(
            "Schouten, G., Michielsen, B. S. H. T., Gravendeel, B. (2024). Eindhoven "
            f"Wildflower Dataset. DataverseNL, doi:{DOI}, Version 1."
        ),
        retrieved_at=ctx.now,
    )


async def build(ctx: Context) -> Manifest:
    data = await listing(ctx, SLUG)
    by_kind = pairs(data)
    chosen = [
        (kind, stem)
        for kind, count in PER_TYPE.items()
        for stem in draw(list(by_kind.get(kind, {})), count, ctx.seed, kind)
    ]
    loaded = await bounded(
        [partial(fetch_pair, ctx, SLUG, stem, by_kind[kind][stem]) for kind, stem in chosen], 2
    )
    parts = split.stratified([(s, k) for k, s in chosen], fraction=0.4, seed=ctx.seed)
    entries = []
    for (kind, stem), result in zip(chosen, loaded, strict=True):
        labels = result["labels"]
        entries.append(
            Entry(
                id=f"ewd-{stem}",
                source="dataverse",
                external_id=stem,
                media_url=access_url(by_kind[kind][stem]["bild"]["id"]),
                file=f"bilder/{stem}.jpg",
                sha256=result["sha256"],
                license="CC-BY-4.0",
                creator="Gerard Schouten, Bas S. H. T. Michielsen, Barbara Gravendeel",
                source_dataset=f"Eindhoven Wildflower Dataset, doi:{DOI}",
                labels={
                    "landschaft": kind,
                    "anzahl": len(labels["blueten"]),
                    "blueten": labels["blueten"],
                    "arten": labels["arten"],
                    "breite": labels["breite"],
                    "hoehe": labels["hoehe"],
                    "flaeche_m2": PATCH_M2,
                    "annotation": f"bilder/{stem}.xml",
                },
                split=parts[stem],
            )
        )
    counts = {
        "fotos_im_datensatz": sum(len(v) for v in by_kind.values()),
        "je_landschaft": dict(Counter(k for k, _ in chosen)),
        "blueten": sum(e.labels["anzahl"] for e in entries),
        "arten": len({a for e in entries for a in e.labels["arten"]}),
    }
    return finish(
        ctx,
        slug=SLUG,
        name=NAME,
        kind="FLOWERS",
        selection={"je_landschaft": PER_TYPE, "kalibrieranteil": 0.4, "flaeche_m2": PATCH_M2},
        sources=[source(ctx)],
        counts=counts,
        entries=entries,
    )
