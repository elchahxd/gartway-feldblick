"""Ausrichtung an der Wahrheit für Validierungsläufe gegen den Simulator.

Ein Validierungslauf mit Simulator gibt jedem Auftrag `sim_wahrheit` mit, also das Label
des Prüfsatzeintrags und eine Trefferquote. Der Simulator trifft die Wahrheit dann mit
dieser Quote und weicht sonst deterministisch ab. So entstehen wiederholbare Kennzahlen,
mit denen sich die ganze Kette vom Auftrag bis zum Bericht prüfen lässt. Über die Güte
eines Modells sagen sie nichts. Echte Worker werten `sim_wahrheit` nicht aus.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from analyse_simulator.analyses import CLASSES, _distribution, image_seed
from feldblick_protokoll.messages import ClaimedJob
from feldblick_protokoll.payloads import (
    AnalysisPayload,
    Box,
    CaptureKindPayload,
    CrownPayload,
    DetectionItem,
    DetectionPayload,
    SpeciesPayload,
    TaxonScore,
)

KEY = "sim_wahrheit"


def _rng(job: ClaimedJob, path: Path, extra: str) -> np.random.Generator:
    return np.random.default_rng(image_seed(path, job.seed, f"wahrheit:{extra}"))


def capture_kind(
    job: ClaimedJob, path: Path, truth: dict[str, Any], payload: CaptureKindPayload
) -> CaptureKindPayload:
    rng = _rng(job, path, "zuordnung")
    true = str(truth["klasse"])
    others = [c for c in CLASSES if c != true]
    main = true if rng.random() < float(truth["treffer"]) else others[int(rng.integers(4))]
    weights = rng.dirichlet([1.0] * 5) * 0.3
    weights[CLASSES.index(main)] += 0.7
    return CaptureKindPayload(scores=_distribution(weights), prompt_set=payload.prompt_set)


def species(
    job: ClaimedJob, path: Path, truth: dict[str, Any], candidates: list[dict[str, Any]]
) -> list[TaxonScore]:
    """Rohwerte, deren bester Kandidat mit der Trefferquote die richtige Art ist.

    Die Spreizung schwankt je Bild, damit die Wahrscheinlichkeiten nicht alle gleich sind
    und Kalibrierung und Vorhersagemengen etwas zu tun haben."""
    rng = _rng(job, path, "art")
    keys = [int(t["taxon_key"]) for t in candidates]
    count = len(keys)
    logits = rng.normal(0.0, 1.0, count)
    target = int(truth["taxon_key"])
    hit = rng.random() < float(truth["treffer"])
    if target in keys:
        index = keys.index(target)
        margin = float(rng.uniform(0.5, 4.0))
        if hit:
            logits[index] = logits.max() + margin
        else:
            rival = int(rng.integers(count - 1))
            rival += int(rival >= index)
            logits[rival] = logits.max() + margin
            logits[index] = logits[rival] - float(rng.uniform(0.1, 2.0))
    order = np.argsort(-logits, kind="stable")[: min(20, count)]
    return [TaxonScore(taxon_key=keys[i], score=round(float(logits[i]), 4)) for i in order]


def _boxes(
    rng: np.random.Generator,
    truth: list[list[float]],
    rate: float,
    width: int,
    height: int,
    label: str,
) -> list[DetectionItem]:
    items: list[DetectionItem] = []
    for x0, y0, x1, y1 in truth:
        if rng.random() >= rate:
            continue
        w, h = x1 - x0, y1 - y0
        dx, dy = rng.normal(0, 0.06 * w), rng.normal(0, 0.06 * h)
        box = (
            max(0.0, x0 + dx),
            max(0.0, y0 + dy),
            min(float(width), x1 + dx),
            min(float(height), y1 + dy),
        )
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        items.append(
            DetectionItem(
                label=label,
                score=round(float(rng.beta(6, 2)), 4),
                box=Box(x0=box[0], y0=box[1], x1=box[2], y1=box[3]),
            )
        )
    extra = int(rng.poisson(max(1.0, len(truth)) * (1 - rate) * 0.5))
    for _ in range(extra):
        size = float(rng.uniform(0.03, 0.08)) * min(width, height)
        cx, cy = rng.uniform(size, width - size), rng.uniform(size, height - size)
        items.append(
            DetectionItem(
                label=label,
                score=round(float(rng.beta(2, 4)), 4),
                box=Box(x0=cx - size / 2, y0=cy - size / 2, x1=cx + size / 2, y1=cy + size / 2),
            )
        )
    return items


def detection(
    job: ClaimedJob, path: Path, truth: dict[str, Any], payload: DetectionPayload
) -> DetectionPayload:
    width, height = payload.image_size or (1, 1)
    label = payload.detections[0].label if payload.detections else "bluete"
    items = _boxes(
        _rng(job, path, "erkennung"),
        truth["rahmen"],
        float(truth["treffer"]),
        width,
        height,
        label,
    )
    return payload.model_copy(update={"detections": items})


def crowns(
    job: ClaimedJob, path: Path, truth: dict[str, Any], payload: CrownPayload
) -> CrownPayload:
    width, height = payload.image_size or (1, 1)
    items = _boxes(
        _rng(job, path, "kronen"),
        truth["rahmen"],
        float(truth["treffer"]),
        width,
        height,
        "Krone",
    )
    return payload.model_copy(update={"crowns": items})


def steer(
    job: ClaimedJob,
    path: Path,
    payload: AnalysisPayload,
    candidates: list[dict[str, Any]] | None = None,
) -> AnalysisPayload:
    """Richtet ein Ergebnis an `sim_wahrheit` aus, falls angegeben."""
    truth = job.params.get(KEY)
    if not isinstance(truth, dict):
        return payload
    if isinstance(payload, CaptureKindPayload) and "klasse" in truth:
        return capture_kind(job, path, truth, payload)
    if isinstance(payload, SpeciesPayload) and "taxon_key" in truth and candidates:
        return payload.model_copy(update={"scores": species(job, path, truth, candidates)})
    if isinstance(payload, DetectionPayload) and "rahmen" in truth:
        return detection(job, path, truth, payload)
    if isinstance(payload, CrownPayload) and "rahmen" in truth:
        return crowns(job, path, truth, payload)
    return payload
