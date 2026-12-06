"""Satz 2: Baumkronen aus dem Prüfteil des NeonTreeEvaluation-Benchmarks.

Die Rahmen kommen aus `annotations.zip`, die RGB-Kacheln einzeln über HTTP-Range-Anfragen aus
`evaluation.zip` (3,9 GB), ohne das ganze Archiv zu laden. Übernommen werden alle Kacheln mit
Annotation. Die Aufteilung ist je NEON-Standort geschichtet.
"""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import httpx

from feldblick.external import USER_AGENT
from feldblick.validation import fetch, split
from feldblick.validation.manifest import Entry, Manifest, Source
from feldblick.validation.sets.common import Context, finish

SLUG = "baumkronen-neon"
NAME = "Baumkronen NeonTreeEvaluation"
RECORD = "https://zenodo.org/api/records/5914554/files"
ANNOTATIONS = f"{RECORD}/annotations.zip/content"
EVALUATION = f"{RECORD}/evaluation.zip/content"
DOI = "10.5281/zenodo.5914554"
GROUND_RESOLUTION_M = 0.1
_SITE = re.compile(r"([A-Z]{4})")


def site_of(stem: str) -> str:
    match = _SITE.search(stem)
    return match.group(1) if match else "unbekannt"


def parse(text: bytes) -> dict[str, Any]:
    """Rahmen im Pascal-VOC-Format als Liste von [xmin, ymin, xmax, ymax]."""
    root = ET.fromstring(text)  # noqa: S314 - Datei aus der offiziellen Quelle, Prüfsumme im Manifest
    boxes = []
    for item in root.iter("object"):
        box = item.find("bndbox")
        if box is None:
            continue
        boxes.append([int(float(box.findtext(k) or 0)) for k in ("xmin", "ymin", "xmax", "ymax")])
    size = root.find("size")
    width = int(size.findtext("width") or 0) if size is not None else 0
    height = int(size.findtext("height") or 0) if size is not None else 0
    return {"kronen": boxes, "breite": width, "hoehe": height}


def _extract(folder: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Liest Annotationen und lädt die passenden Kacheln. Läuft in einem eigenen Faden."""
    annotations_file = folder / "annotations.zip"
    labels: dict[str, dict[str, Any]] = {}
    with zipfile.ZipFile(annotations_file) as archive:
        for name in sorted(archive.namelist()):
            path = PurePosixPath(name)
            if path.suffix != ".xml" or name.startswith("__MACOSX"):
                continue
            labels[path.stem] = parse(archive.read(name))
    loaded: list[str] = []
    with httpx.Client(timeout=fetch.TIMEOUT, headers={"user-agent": USER_AGENT}) as http:
        archive = zipfile.ZipFile(fetch.RemoteZip(EVALUATION, http))
        for info in sorted(archive.infolist(), key=lambda i: i.filename):
            path = PurePosixPath(info.filename)
            if "/RGB/" not in info.filename or path.suffix != ".tif" or path.stem not in labels:
                continue
            target = folder / "bilder" / path.name
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                partial = target.with_name(target.name + ".teil")
                partial.write_bytes(archive.read(info))
                partial.replace(target)
            loaded.append(path.stem)
    return labels, loaded


async def build(ctx: Context) -> Manifest:
    folder = ctx.data(SLUG)
    annotations_sha = await fetch.download(ctx.http, ANNOTATIONS, folder / "annotations.zip")
    labels, loaded = await asyncio.to_thread(_extract, folder)
    ctx.log(f"{SLUG}: {len(loaded)} Kacheln mit Annotation")
    parts = split.stratified([(s, site_of(s)) for s in loaded], fraction=0.4, seed=ctx.seed)
    entries = []
    for stem in loaded:
        path = folder / "bilder" / f"{stem}.tif"
        label = labels[stem]
        entries.append(
            Entry(
                id=f"neon-{stem}",
                source="zenodo",
                external_id=stem,
                media_url=EVALUATION,
                file=f"bilder/{stem}.tif",
                sha256=await asyncio.to_thread(fetch.sha256_file, path),
                license="CC-BY-4.0",
                creator="Ben G. Weinstein und andere, NeonTreeEvaluation",
                source_dataset=f"NeonTreeEvaluation 0.2.2, doi:{DOI}, evaluation/RGB",
                labels={
                    "standort": site_of(stem),
                    "kronen": label["kronen"],
                    "anzahl": len(label["kronen"]),
                    "breite": label["breite"],
                    "hoehe": label["hoehe"],
                    "bodenaufloesung_m": GROUND_RESOLUTION_M,
                },
                split=parts[stem],
            )
        )
    sites = sorted({e.labels["standort"] for e in entries})
    counts = {
        "annotationen": len(labels),
        "kacheln": len(entries),
        "kronen": sum(e.labels["anzahl"] for e in entries),
        "standorte": len(sites),
        "annotationen_ohne_kachel": len(set(labels) - set(loaded)),
        "annotations_zip_sha256": annotations_sha,
    }
    return finish(
        ctx,
        slug=SLUG,
        name=NAME,
        kind="CROWNS",
        selection={
            "quelle": "evaluation.zip, Ordner RGB, nur Kacheln mit Annotation",
            "kalibrieranteil": 0.4,
            "schichtung": "NEON-Standort",
            "standorte": sites,
        },
        sources=[
            Source(
                name="NeonTreeEvaluation Benchmark",
                url=f"https://doi.org/{DOI}",
                license="CC-BY-4.0",
                citation=(
                    "Weinstein, B. G., Graves, S. J., Marconi, S., Singh, A., Zare, A., Stewart, "
                    "D., Bohlman, S. A., White, E. P. (2021). A benchmark dataset for canopy "
                    "crown detection and delineation in co-registered airborne RGB, LiDAR and "
                    f"hyperspectral imagery from the National Ecological Observation Network. "
                    f"PLOS Computational Biology 17(7). Daten doi:{DOI}, Version 0.2.2."
                ),
                retrieved_at=ctx.now,
            )
        ],
        counts=counts,
        entries=entries,
    )
