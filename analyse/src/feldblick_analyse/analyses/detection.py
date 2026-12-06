"""Objekterkennung mit offenem Vokabular in überlappenden Kacheln.

Große Bilder werden in Kacheln mit Überlappung zerlegt. Jede Kachel geht mit allen
Beschreibungen des Objektsatzes an das Modell (OWLv2 oder Grounding DINO). Die Rahmen
werden in Koordinaten des Originalbildes umgerechnet und je Gruppe zusammengeführt:
Ein Rahmen entfällt, wenn ein stärkerer derselben Gruppe ihn mit IoU über `nms_iou`
überdeckt oder ihn zu mehr als `CONTAINMENT` Prozent enthält. Die zweite Regel fängt
Objekte, die an einer Kachelgrenze abgeschnitten und in der Nachbarkachel vollständig
erkannt wurden. Rahmen, die an einen inneren Kachelrand stoßen, kommen dabei nach
allen anderen an die Reihe, damit ein abgeschnittener Rahmen mit gleichem Wert nicht
den vollständigen verdrängt.

Statt eines Objektsatzes kann ein Auftrag Beispielrahmen mitbringen, die Fachleute in Fotos der
Erhebung markiert haben (`beispiele`). Jedes Beispiel wird in einem Ausschnitt in Kachelgröße um
den Rahmen zu einem Abfragevektor. Die Kacheln des Fotos gehen dann mit diesen Vektoren statt mit
Beschreibungen an das Modell. Das kann nur OWLv2.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from feldblick_analyse.images import load_image
from feldblick_analyse.interfaces import Detection, ExampleDetector, ObjectDetector
from feldblick_analyse.kinds import Context, Files, register
from feldblick_protokoll import DetectionPayload
from feldblick_protokoll.loop import AnalysisError, JobControl
from feldblick_protokoll.payloads import Box, DetectionItem

CONTAINMENT = 0.7
MAX_DETECTIONS = 20_000
MAX_EXAMPLES = 10
EXIF_ROTATED = {5, 6, 7, 8}


EDGE_PX = 1.5


@dataclass(frozen=True)
class Found:
    label: str
    group: str
    score: float
    box: tuple[float, float, float, float]
    cut: bool = False


def touches_inner_edge(
    box: tuple[float, float, float, float],
    tile: tuple[int, int, int, int],
    width: int,
    height: int,
) -> bool:
    """Ob ein Rahmen in Kachelkoordinaten an einen Kachelrand stößt, der nicht Bildrand ist."""
    x0, y0, x1, y1 = tile
    bx0, by0, bx1, by1 = box
    return (
        (x0 > 0 and bx0 <= EDGE_PX)
        or (y0 > 0 and by0 <= EDGE_PX)
        or (x1 < width and bx1 >= x1 - x0 - EDGE_PX)
        or (y1 < height and by1 >= y1 - y0 - EDGE_PX)
    )


def tile_boxes(
    width: int, height: int, size: int, overlap: float
) -> list[tuple[int, int, int, int]]:
    """Kacheln mit Überlappung. Die letzte Kachel jeder Reihe endet am Bildrand."""

    def starts(length: int) -> list[int]:
        if length <= size:
            return [0]
        stride = max(1, round(size * (1 - overlap)))
        values = list(range(0, length - size + 1, stride))
        if values[-1] != length - size:
            values.append(length - size)
        return values

    return [
        (x, y, min(x + size, width), min(y + size, height))
        for y in starts(height)
        for x in starts(width)
    ]


def _area(box: tuple[float, float, float, float]) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _intersection(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def merge(found: Sequence[Found], iou: float) -> tuple[list[Found], int]:
    """Gruppenweise Unterdrückung schwächerer, überdeckter Rahmen."""
    kept: list[Found] = []
    dropped = 0
    for item in sorted(found, key=lambda f: (f.cut, -f.score, f.box)):
        area = _area(item.box)
        duplicate = False
        for other in kept:
            if other.group != item.group:
                continue
            inter = _intersection(item.box, other.box)
            union = area + _area(other.box) - inter
            smaller = min(area, _area(other.box))
            if (union > 0 and inter / union > iou) or (
                smaller > 0 and inter / smaller > CONTAINMENT
            ):
                duplicate = True
                break
        if duplicate:
            dropped += 1
        else:
            kept.append(item)
    return kept, dropped


def original_size(path: Path) -> tuple[int, int]:
    """Größe des Originals in Aufnahmerichtung, ohne das ganze Bild zu dekodieren."""
    try:
        with Image.open(path) as image:
            width, height = image.size
            orientation = image.getexif().get(274)
    except (OSError, ValueError):
        raise AnalysisError("Bild nicht lesbar", "eingabe", retryable=False) from None
    return (height, width) if orientation in EXIF_ROTATED else (width, height)


Finder = Callable[[Image.Image], list[tuple[str, str, Detection]]]


def _scan(
    image: Image.Image, params: dict[str, Any], control: JobControl, find: Finder
) -> tuple[list[Found], int]:
    """Zerlegt das Bild in Kacheln und rechnet die Rahmen jeder Kachel ins ganze Bild um."""
    boxes = tile_boxes(
        image.width, image.height, int(params["tile_size"]), float(params["tile_overlap"])
    )
    found: list[Found] = []
    for index, (x0, y0, x1, y1) in enumerate(boxes):
        control.raise_if_cancelled()
        for name, group, hit in find(image.crop((x0, y0, x1, y1))):
            bx0, by0, bx1, by1 = hit.box
            found.append(
                Found(
                    name,
                    group,
                    hit.score,
                    (bx0 + x0, by0 + y0, bx1 + x0, by1 + y0),
                    touches_inner_edge(hit.box, (x0, y0, x1, y1), image.width, image.height),
                )
            )
        control.report((index + 1) / len(boxes) * 0.95)
    return found, len(boxes)


def detect_tiles(
    image: Image.Image,
    detector: ObjectDetector,
    params: dict[str, Any],
    control: JobControl,
) -> tuple[list[Found], int]:
    classes: dict[str, list[str]] = {k: list(v) for k, v in params["classes"].items()}
    groups: dict[str, str] = dict(params.get("groups") or {k: k for k in classes})
    prompt_to_class = {p: name for name, prompts in classes.items() for p in prompts}
    prompts = list(prompt_to_class)

    def find(tile: Image.Image) -> list[tuple[str, str, Detection]]:
        hits = detector.detect(tile, prompts, float(params["min_score"]))
        return [
            (name, groups.get(name, name), hit)
            for hit in hits
            if (name := prompt_to_class.get(hit.label)) is not None
        ]

    return _scan(image, params, control, find)


def example_tile(
    image: Image.Image, box: tuple[float, float, float, float], size: int
) -> tuple[Image.Image, tuple[float, float, float, float]]:
    """Ausschnitt in Kachelgröße um einen Rahmen und der Rahmen in Pixeln des Ausschnitts.

    So sieht das Modell das Beispiel im selben Maßstab wie später die Kacheln des Fotos."""
    x0, y0, x1, y1 = box
    width, height = min(size, image.width), min(size, image.height)
    left = round(min(max((x0 + x1) / 2 - width / 2, 0), image.width - width))
    top = round(min(max((y0 + y1) / 2 - height / 2, 0), image.height - height))
    tile = image.crop((left, top, left + width, top + height))
    return tile, (x0 - left, y0 - top, x1 - left, y1 - top)


def example_queries(
    detector: ExampleDetector,
    inputs: dict[str, Path],
    examples: list[dict[str, Any]],
    params: dict[str, Any],
) -> np.ndarray:
    """Ein Abfragevektor je Beispiel. Jedes Beispielfoto wird nur einmal geladen."""
    rows: list[np.ndarray] = []
    loaded: dict[str, tuple[Image.Image, float, float]] = {}
    for example in examples:
        name = str(example.get("eingabe"))
        path = inputs.get(name)
        if path is None:
            raise AnalysisError("Beispielfoto fehlt", "eingabe", retryable=False)
        if name not in loaded:
            width, height = original_size(path)
            image = load_image(path, int(params.get("max_side", 4096)))
            loaded[name] = (image, image.width / width, image.height / height)
        image, scale_x, scale_y = loaded[name]
        x0, y0, x1, y1 = (float(v) for v in example["box"])
        box = (x0 * scale_x, y0 * scale_y, x1 * scale_x, y1 * scale_y)
        if box[2] <= box[0] or box[3] <= box[1]:
            raise AnalysisError("Beispielrahmen ist leer", "eingabe", retryable=False)
        tile, local = example_tile(image, box, int(params["tile_size"]))
        rows.append(detector.embed_examples(tile, [local])[0])
    return np.stack(rows)


def detect_tiles_by_example(
    image: Image.Image,
    detector: ExampleDetector,
    queries: np.ndarray,
    label: str,
    params: dict[str, Any],
    control: JobControl,
) -> tuple[list[Found], int]:
    def find(tile: Image.Image) -> list[tuple[str, str, Detection]]:
        hits = detector.detect_examples(tile, queries, float(params["min_score"]))
        return [(label, label, hit) for hit in hits]

    return _scan(image, params, control, find)


@register("detection", ("owlv2-base-ensemble", "grounding-dino-tiny"))
async def detection(context: Context) -> tuple[DetectionPayload, Files]:
    job = context.job
    params = dict(job.params)
    image_path = context.inputs.get("bild")
    if image_path is None:
        raise AnalysisError("Bild fehlt", "eingabe", retryable=False)
    examples = params.get("beispiele")
    if examples is not None and (
        not isinstance(examples, list) or not 1 <= len(examples) <= MAX_EXAMPLES
    ):
        raise AnalysisError("Beispiele unvollständig", "eingabe", retryable=False)
    if examples is None and (not isinstance(params.get("classes"), dict) or not params["classes"]):
        raise AnalysisError("Objektsatz fehlt", "eingabe", retryable=False)
    params.setdefault("min_score", 0.05)
    params.setdefault("tile_size", 1024)
    params.setdefault("tile_overlap", 0.25)
    width, height = await asyncio.to_thread(original_size, image_path)
    image = await asyncio.to_thread(load_image, image_path, int(params.get("max_side", 4096)))
    scale_x, scale_y = width / image.width, height / image.height
    detector = context.store.get(context.model)
    if examples is None:
        found, tiles = await asyncio.to_thread(
            detect_tiles, image, detector, params, context.control
        )
    else:
        if not hasattr(detector, "embed_examples"):
            raise AnalysisError(
                "Das Modell sucht nicht nach Beispielen", "eingabe", retryable=False
            )
        queries = await asyncio.to_thread(
            example_queries, detector, context.inputs, examples, params
        )
        label = str(params.get("label") or "Vorlage")
        found, tiles = await asyncio.to_thread(
            detect_tiles_by_example, image, detector, queries, label, params, context.control
        )
    kept, dropped = merge(found, float(params.get("nms_iou", 0.5)))
    kept = kept[:MAX_DETECTIONS]
    items = [
        DetectionItem(
            label=f.label,
            score=round(min(max(f.score, 0.0), 1.0), 5),
            box=Box(
                x0=round(f.box[0] * scale_x, 1),
                y0=round(f.box[1] * scale_y, 1),
                x1=round(max(f.box[2] * scale_x, f.box[0] * scale_x + 0.1), 1),
                y1=round(max(f.box[3] * scale_y, f.box[1] * scale_y + 0.1), 1),
            ),
        )
        for f in kept
    ]
    context.control.report(1.0)
    payload = DetectionPayload(
        prompt_set=str(params.get("prompt_set", "ohne")),
        tiles=tiles,
        detections=items,
        object_set=params.get("object_set"),
        image_size=(width, height),
        merged=dropped,
    )
    return payload, {}
