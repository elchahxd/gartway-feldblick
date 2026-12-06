"""Baumkronen in RGB-Luftbildern mit DeepForest in überlappenden Kacheln.

Das Modell von DeepForest wurde an Orthofotos mit etwa 10 cm Bodenauflösung
trainiert. Ist die Bodenauflösung bekannt, bringt die Analyse das Bild vorab auf
diese Auflösung. Danach zerlegt sie es in Kacheln von 400 Pixeln mit Überlappung,
erkennt die Kronen je Kachel, rechnet die Rahmen in Pixel des Originalbildes zurück
und führt doppelte Rahmen an Kachelgrenzen zusammen.
"""

from __future__ import annotations

import asyncio
from typing import Any

from PIL import Image

from feldblick_analyse.analyses.detection import (
    Found,
    merge,
    original_size,
    tile_boxes,
    touches_inner_edge,
)
from feldblick_analyse.images import load_image
from feldblick_analyse.interfaces import CrownDetector
from feldblick_analyse.kinds import Context, Files, register
from feldblick_protokoll import CrownPayload
from feldblick_protokoll.loop import AnalysisError, JobControl
from feldblick_protokoll.payloads import Box, DetectionItem

TARGET_RESOLUTION_M = 0.1
# Innerhalb dieses Faktors um die Zielauflösung bleibt das Bild unverändert.
RESAMPLE_TOLERANCE = 1.3
MAX_CROWNS = 50_000
DEFAULTS: dict[str, Any] = {
    "tile_size": 400,
    "tile_overlap": 0.25,
    "min_score": 0.1,
    "nms_iou": 0.15,
    "max_side": 16_384,
}


def working_scale(resolution_m: float | None, width: int, height: int, max_side: int) -> float:
    """Faktor von Original- auf Arbeitsgröße.

    Werte über 1 vergrößern ein gröberes Bild, Werte unter 1 verkleinern ein feineres.
    Ohne bekannte Bodenauflösung bleibt das Bild in Originalgröße, höchstens aber
    `max_side` Pixel an der langen Seite."""
    factor = 1.0
    if resolution_m is not None and resolution_m > 0:
        wanted = resolution_m / TARGET_RESOLUTION_M
        if not 1 / RESAMPLE_TOLERANCE <= wanted <= RESAMPLE_TOLERANCE:
            factor = wanted
    longest = max(width, height) * factor
    if longest > max_side:
        factor *= max_side / longest
    return factor


def detect_crowns(
    image: Image.Image, detector: CrownDetector, params: dict[str, Any], control: JobControl
) -> tuple[list[Found], int]:
    boxes = tile_boxes(
        image.width, image.height, int(params["tile_size"]), float(params["tile_overlap"])
    )
    minimum = float(params["min_score"])
    found: list[Found] = []
    for index, (x0, y0, x1, y1) in enumerate(boxes):
        control.raise_if_cancelled()
        for hit in detector.detect(image.crop((x0, y0, x1, y1))):
            if hit.score < minimum:
                continue
            bx0, by0, bx1, by1 = hit.box
            cut = touches_inner_edge(hit.box, (x0, y0, x1, y1), image.width, image.height)
            found.append(
                Found("Krone", "krone", hit.score, (bx0 + x0, by0 + y0, bx1 + x0, by1 + y0), cut)
            )
        control.report((index + 1) / len(boxes) * 0.95)
    return found, len(boxes)


def _resolution(context: Context) -> float | None:
    explicit = context.job.params.get("ground_resolution_m")
    geo = context.job.context.get("geo") or {}
    value = explicit if explicit is not None else geo.get("bodenaufloesung_m")
    return float(value) if value is not None else None


def to_original(
    box: tuple[float, float, float, float], scale: tuple[float, float], width: int, height: int
) -> Box:
    """Rahmen aus Pixeln der Arbeitsgröße in Pixel des Originals, auf das Bild begrenzt."""
    x0, y0, x1, y1 = box[0] / scale[0], box[1] / scale[1], box[2] / scale[0], box[3] / scale[1]
    x0, y0 = min(max(x0, 0.0), width - 0.1), min(max(y0, 0.0), height - 0.1)
    x1, y1 = min(max(x1, x0 + 0.1), float(width)), min(max(y1, y0 + 0.1), float(height))
    return Box(x0=round(x0, 1), y0=round(y0, 1), x1=round(x1, 1), y1=round(y1, 1))


@register("crowns", ("deepforest-tree",))
async def crowns(context: Context) -> tuple[CrownPayload, Files]:
    params = DEFAULTS | dict(context.job.params)
    image_path = context.inputs.get("bild")
    if image_path is None:
        raise AnalysisError("Bild fehlt", "eingabe", retryable=False)
    width, height = await asyncio.to_thread(original_size, image_path)
    resolution = _resolution(context)
    scale = working_scale(resolution, width, height, int(params["max_side"]))
    target = (max(1, round(width * scale)), max(1, round(height * scale)))
    image = await asyncio.to_thread(load_image, image_path, max(width, height))
    if image.size != target:
        image = await asyncio.to_thread(image.resize, target, Image.Resampling.BICUBIC)
    scale_x, scale_y = image.width / width, image.height / height
    detector = context.store.get(context.model)
    found, tiles = await asyncio.to_thread(detect_crowns, image, detector, params, context.control)
    kept, dropped = merge(found, float(params["nms_iou"]))
    items = [
        DetectionItem(
            label="Krone",
            score=round(min(max(f.score, 0.0), 1.0), 5),
            box=to_original(f.box, (scale_x, scale_y), width, height),
        )
        for f in kept[:MAX_CROWNS]
    ]
    context.control.report(1.0)
    payload = CrownPayload(
        tiles=tiles,
        crowns=items,
        image_size=(width, height),
        merged=dropped,
        ground_resolution_m=resolution,
        working_scale=round(scale_x, 6),
    )
    return payload, {}
