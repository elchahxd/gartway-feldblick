"""Vegetationszusammensetzung aus den Clustern der Strukturanalyse.

Für jeden Cluster einer Draufsicht wählt die Aufgabe `composition` bis zu drei
Ausschnitte, in denen der Cluster überwiegt, und legt für jeden eine Artbestimmung
an. Die Vorschläge je Cluster sind die mittleren Wahrscheinlichkeiten über diese
Ausschnitte und bleiben ausdrücklich Vorschläge.

Fachleute benennen Cluster mit einem Taxon oder einer Deckungsklasse. Die
Zusammensetzung einer Probefläche ist die Summe der Flächenanteile je benannter
Klasse, gemittelt über ihre Draufsichten. Über alle Probeflächen einer Erhebung
entstehen Matrix, Unähnlichkeit nach Bray-Curtis, eine PCA auf
Hellinger-transformierten Anteilen und Vielfaltsindizes über die Klassen.
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.db.models import (
    Job,
    Photo,
    Queue,
    SpeciesPrediction,
    StructureCluster,
    StructureResult,
)
from feldblick.jobs import queue
from feldblick.jobs.results import result_dir
from feldblick.worker import app_task

TASK = "composition"
CROP_FRACTION = 0.15
MIN_SHARE = 0.05
# Ein Ausschnitt gilt als repräsentativ, wenn der Cluster darin die Mehrheit hat.
# Gibt es keinen solchen, wird das beste Fenster ab FALLBACK_PURITY genommen.
MIN_PURITY = 0.5
FALLBACK_PURITY = 0.25
CROPS_PER_CLUSTER = 3
SUGGESTIONS = 5
TAXON_PREFIX = "taxon:"
UNNAMED = "nicht_benannt"


@dataclass(frozen=True)
class CoverClass:
    key: str
    de: str
    en: str
    # Klassen ohne Vegetationsbezug zählen nicht in Matrix, Ordination und Indizes.
    vegetation: bool = True


COVER_CLASSES = {
    c.key: c
    for c in (
        CoverClass("graeser", "Gräser", "Grasses"),
        CoverClass("kraeuter_bluehend", "Kräuter in Blüte", "Flowering herbs"),
        CoverClass("kraeuter", "Kräuter ohne Blüte", "Herbs without flowers"),
        CoverClass("gehoelz", "Gehölz", "Woody plants"),
        CoverClass("moos", "Moos", "Moss"),
        CoverClass("streu", "Streu", "Litter"),
        CoverClass("offener_boden", "Offener Boden", "Bare soil"),
        CoverClass("schatten", "Schatten", "Shadow", vegetation=False),
        CoverClass("sonstiges", "Sonstiges", "Other", vegetation=False),
    )
}


# --- Rechnung ---------------------------------------------------------------------


def bray_curtis(matrix: np.ndarray) -> np.ndarray:
    """Unähnlichkeit nach Bray-Curtis zwischen den Zeilen. Zwei leere Zeilen gelten als gleich."""
    x = np.asarray(matrix, dtype=float)
    n = x.shape[0]
    result = np.zeros((n, n))
    for i in range(n):
        for j in range(i + 1, n):
            total = float(np.sum(x[i] + x[j]))
            value = float(np.sum(np.abs(x[i] - x[j]))) / total if total > 0 else 0.0
            result[i, j] = result[j, i] = value
    return result


def hellinger(matrix: np.ndarray) -> np.ndarray:
    """Wurzel der relativen Anteile je Zeile. Leere Zeilen bleiben null."""
    x = np.asarray(matrix, dtype=float)
    sums = x.sum(axis=1, keepdims=True)
    relative = np.divide(x, sums, out=np.zeros_like(x), where=sums > 0)
    result: np.ndarray = np.sqrt(relative)
    return result


@dataclass(frozen=True)
class Ordination:
    scores: np.ndarray
    loadings: np.ndarray
    explained: np.ndarray


def pca(matrix: np.ndarray, components: int = 2) -> Ordination:
    """Hauptkomponenten der zentrierten Matrix.

    Das Vorzeichen jeder Achse ist so gewählt, dass die betragsgrößte Ladung positiv
    ist. Damit ist das Ergebnis bei gleicher Eingabe immer gleich."""
    x = np.asarray(matrix, dtype=float)
    centered = x - x.mean(axis=0, keepdims=True)
    _u, s, vt = np.linalg.svd(centered, full_matrices=False)
    k = min(components, vt.shape[0])
    loadings = vt[:k].copy()
    for i in range(k):
        if loadings[i, int(np.argmax(np.abs(loadings[i])))] < 0:
            loadings[i] *= -1
    scores = centered @ loadings.T
    total = float(np.sum(s**2))
    explained = (s[:k] ** 2 / total) if total > 0 else np.zeros(k)
    return Ordination(scores, loadings, explained)


def indices(shares: list[float] | np.ndarray) -> dict[str, float | int | None]:
    """Klassenzahl, Shannon-Index, Simpson-Index (1 - Σp²) und Gleichmäßigkeit nach Pielou."""
    values = np.asarray(shares, dtype=float)
    values = values[values > 0]
    richness = int(values.size)
    if richness == 0:
        return {"richness": 0, "shannon": None, "simpson": None, "evenness": None}
    p = values / values.sum()
    shannon = float(-np.sum(p * np.log(p)))
    return {
        "richness": richness,
        "shannon": round(shannon, 6),
        "simpson": round(float(1 - np.sum(p**2)), 6),
        "evenness": round(shannon / math.log(richness), 6) if richness > 1 else None,
    }


def representative_windows(
    labels: np.ndarray, index: int, side: int, count: int = CROPS_PER_CLUSTER
) -> list[tuple[int, int, int, int, float]]:
    """Quadrate, in denen der Cluster am stärksten überwiegt, ohne gegenseitige Überlappung.

    Bevorzugt Fenster, in denen der Cluster die Mehrheit hat. Fehlen solche, liefert
    sie das beste Fenster mit mindestens einem Viertel Anteil. Liefert (x0, y0, x1, y1,
    Anteil) in Pixeln der Clusterkarte."""
    height, width = labels.shape
    side = max(1, min(side, height, width))
    mask = (labels == index).astype(np.int64)
    integral = np.zeros((height + 1, width + 1), np.int64)
    integral[1:, 1:] = mask.cumsum(0).cumsum(1)
    stride = max(1, side // 2)
    ys = sorted({*range(0, height - side + 1, stride), height - side})
    xs = sorted({*range(0, width - side + 1, stride), width - side})
    candidates = []
    for y in ys:
        for x in xs:
            inside = (
                integral[y + side, x + side]
                - integral[y, x + side]
                - integral[y + side, x]
                + integral[y, x]
            )
            purity = float(inside) / (side * side)
            if purity >= FALLBACK_PURITY:
                candidates.append((-purity, y, x))
    candidates.sort()
    majority = [c for c in candidates if -c[0] >= MIN_PURITY]
    candidates = majority or candidates[:1]
    chosen: list[tuple[int, int, int, int, float]] = []
    for negative, y, x in candidates:
        if len(chosen) >= count:
            break
        if any(x < c[2] and c[0] < x + side and y < c[3] and c[1] < y + side for c in chosen):
            continue
        chosen.append((x, y, x + side, y + side, round(-negative, 4)))
    return chosen


def class_key(cluster: StructureCluster) -> str:
    if cluster.label_taxon_id is not None:
        return f"{TAXON_PREFIX}{cluster.label_taxon_id}"
    return cluster.label or UNNAMED


def counts_as_vegetation(key: str) -> bool:
    if key == UNNAMED:
        return False
    if key.startswith(TAXON_PREFIX):
        return True
    known = COVER_CLASSES.get(key)
    return known.vegetation if known else True


# --- Ausschnitte und Vorschläge ----------------------------------------------------


async def current_structure(db: AsyncSession, photo_id: Any) -> StructureResult | None:
    return await db.scalar(
        select(StructureResult)
        .where(StructureResult.photo_id == photo_id, StructureResult.current)
        .order_by(StructureResult.created_at.desc())
        .limit(1)
    )


def cluster_map_path(settings: Settings, result: StructureResult) -> Path | None:
    entry = (result.files or {}).get("clusters")
    if not entry or result.job_id is None:
        return None
    base = result_dir(settings.data_dir, result.job_id)
    path = base / str(entry["datei"])
    return path if path.parent == base and path.exists() else None


def _labels(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        if image.mode != "P":
            raise ValueError("Clusterkarte ohne Palette")
        return np.asarray(image, dtype=np.int64)


@app_task(TASK)
async def run(db: AsyncSession, settings: Settings, job: Job) -> dict[str, Any]:
    """Wählt je Cluster repräsentative Ausschnitte und legt Artbestimmungen dafür an."""
    from feldblick.analysis import species_lists
    from feldblick.analysis.pathways import active

    if job.photo_id is None:
        return {"ausschnitte": 0, "grund": "kein_foto"}
    photo = await db.get(Photo, job.photo_id)
    result = await current_structure(db, job.photo_id)
    if photo is None or result is None:
        return {"ausschnitte": 0, "grund": "keine_strukturanalyse"}
    # Ausschnitte früherer Strukturergebnisse gehören zu Clustern, die nicht mehr gelten.
    await db.execute(
        update(SpeciesPrediction)
        .where(
            SpeciesPrediction.photo_id == photo.id,
            SpeciesPrediction.current,
            SpeciesPrediction.params.has_key("cluster"),
            SpeciesPrediction.params["cluster"]["result_id"].astext != str(result.id),
        )
        .values(current=False)
    )
    path = cluster_map_path(settings, result)
    if path is None:
        return {"ausschnitte": 0, "grund": "keine_clusterkarte"}
    labels = await asyncio.to_thread(_labels, path)
    height, width = labels.shape
    scale_x, scale_y = photo.width / width, photo.height / height
    side = max(4, round(min(height, width) * CROP_FRACTION))
    rules = active()
    species = rules.analyses.get("species")
    # Ausschnitte zeigen Vegetation. Das Motiv des ganzen Fotos gilt für sie nicht.
    choice = await species_lists.choose(db, rules.species_lists, photo, whole_photo=False)
    clusters = await db.scalars(
        select(StructureCluster)
        .where(StructureCluster.result_id == result.id)
        .order_by(StructureCluster.index)
    )
    made = 0
    for cluster in clusters:
        if cluster.area_fraction < MIN_SHARE:
            continue
        windows = representative_windows(labels, cluster.index, side)
        for number, (x0, y0, x1, y1, purity) in enumerate(windows):
            region = {
                "x0": round(x0 * scale_x, 1),
                "y0": round(y0 * scale_y, 1),
                "x1": round(min(x1 * scale_x, photo.width), 1),
                "y1": round(min(y1 * scale_y, photo.height), 1),
            }
            params = dict(species.params) if species else {}
            params |= choice.params()
            params |= {
                "pathway": TASK,
                "region": region,
                "cluster": {"result_id": str(result.id), "index": cluster.index},
                "anteil_im_ausschnitt": purity,
            }
            await queue.enqueue(
                db,
                queue=Queue(species.queue) if species else Queue.GPU,
                kind="species",
                params=params,
                priority=species.priority + 5 if species else 105,
                photo_id=photo.id,
                project_id=photo.project_id,
                parent_id=job.id,
                created_by=job.created_by,
                idempotency_key=f"{TASK}:{result.id}:{cluster.index}:{number}",
            )
            made += 1
    return {"ausschnitte": made, "strukturergebnis": str(result.id)}


async def update_suggestions(db: AsyncSession, result_id: str, index: int) -> None:
    """Vorschläge eines Clusters aus den Artbestimmungen seiner Ausschnitte."""
    cluster = await db.scalar(
        select(StructureCluster).where(
            StructureCluster.result_id == result_id, StructureCluster.index == index
        )
    )
    if cluster is None:
        return
    predictions = list(
        await db.scalars(
            select(SpeciesPrediction).where(
                SpeciesPrediction.current,
                SpeciesPrediction.params["cluster"]["result_id"].astext == str(result_id),
                SpeciesPrediction.params["cluster"]["index"].astext == str(index),
            )
        )
    )
    if not predictions:
        return
    totals: dict[int, float] = {}
    hits: dict[int, int] = {}
    info: dict[int, dict[str, Any]] = {}
    for prediction in predictions:
        for candidate in prediction.candidates[:10]:
            taxon = int(candidate["taxon_id"])
            totals[taxon] = totals.get(taxon, 0.0) + float(candidate["probability"])
            hits[taxon] = hits.get(taxon, 0) + 1
            info.setdefault(taxon, candidate)
    calibrated = all(bool(p.params.get("kalibrierung", {}).get("kalibriert")) for p in predictions)
    ranked = sorted(totals, key=lambda t: (-totals[t], t))[:SUGGESTIONS]
    cluster.suggestions = [
        {
            "taxon_id": taxon,
            "scientific_name": info[taxon].get("scientific_name"),
            "name_de": info[taxon].get("name_de"),
            "name_en": info[taxon].get("name_en"),
            "probability": round(totals[taxon] / len(predictions), 6),
            "crops_with_taxon": hits[taxon],
            "crops": len(predictions),
            "calibrated": calibrated,
            "origin": "automatisch",
        }
        for taxon in ranked
    ]
    await db.flush()
