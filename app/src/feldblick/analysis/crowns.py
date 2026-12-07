"""Baumkronen: Übernahme mit Geokoordinaten, Kronenflächen, Kronen je Hektar.

DeepForest liefert achsparallele Rahmen. Gespeichert wird jeder Rahmen in Pixeln,
bei georeferenzierten Bildern zusätzlich als Polygon im Bezugssystem des Bildes und
in WGS84. Die Kronenfläche ist die Fläche der Ellipse im Rahmen (π/4 · Breite ·
Höhe), weil Kronen eher rund als eckig sind und der Rahmen sie umschließt.

Die Bodenauflösung kommt aus der Georeferenz oder aus einer Angabe von Fachleuten.
Ohne Bodenauflösung gibt es Zahl und Intervall, aber keine Flächen und keine Dichte.
Flächen rechnen mit der Bodenfläche eines Pixels, die bei georeferenzierten Bildern
aus der Georeferenz kommt (`GeoInfo.pixel_area_m2`), nicht aus der quadrierten Auflösung.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal, cast

import numpy as np
from geoalchemy2.elements import WKTElement
from pyproj import Transformer
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis import counting
from feldblick.analysis.detections import calibration_for, corrected, in_current_analysis
from feldblick.db.models import (
    CountResult,
    Detection,
    DetectionKind,
    Job,
    Photo,
    Provenance,
    ResultStatus,
)
from feldblick.jobs.results import StoredFile, handles
from feldblick.photos.geotiff import GeoInfo
from feldblick_protokoll import CrownPayload, ResultEnvelope

CROWN_SET = "kronen"
CROWN_GROUP = "krone"
CROWN_CLASS = "krone"
TASK = "crowns"
DISPLAY_THRESHOLD = 0.3
GROUP_LABEL = {"de": "Baumkronen", "en": "Tree crowns"}
CLASS_LABEL = {"de": "Baumkrone", "en": "Tree crown"}
# Klassengrenzen der Kronenfläche in Quadratmetern, die letzte Klasse ist offen.
HISTOGRAM_EDGES_M2 = (0.0, 5.0, 10.0, 20.0, 40.0, 80.0, 160.0, 320.0)
MIN_RESOLUTION_M = 0.005
MAX_RESOLUTION_M = 10.0

ASSUMPTIONS = [
    {
        "de": "Die Wahrscheinlichkeit einer Markierung gilt als Wahrscheinlichkeit, dass sie "
        "eine echte Krone zeigt.",
        "en": "The probability of a marking is taken as the probability that it shows a real "
        "crown.",
    },
    {
        "de": "Überlappende und von höheren Bäumen verdeckte Kronen fehlen in der Zählung.",
        "en": "Overlapping crowns and crowns hidden by taller trees are missing from the count.",
    },
    {
        "de": "Die Kronenfläche ist die Ellipse im erkannten Rahmen.",
        "en": "The crown area is the ellipse inside the detected box.",
    },
    {
        "de": "Die ganze Bildfläche gilt als erfasste Fläche. Ränder ohne Bilddaten verringern "
        "die Dichte.",
        "en": "The whole image counts as the surveyed area. Borders without image data lower "
        "the density.",
    },
]


@dataclass(frozen=True)
class Resolution:
    # Kantenlänge eines Pixels für die Arbeitsgröße der Erkennung
    metres: float
    source: Literal["georeferenz", "angabe"]
    # Bodenfläche eines Pixels für Kronenflächen und Bildfläche
    pixel_area_m2: float


def georeference(photo: Photo) -> GeoInfo | None:
    return GeoInfo.from_json(dict(photo.geo or {}), photo.width, photo.height)


def resolution_of(photo: Photo) -> Resolution | None:
    geo = georeference(photo)
    if geo is not None:
        return Resolution(geo.ground_resolution_m(), "georeferenz", geo.pixel_area_m2())
    stated = (photo.geo or {}).get("bodenaufloesung_m")
    if stated is None:
        return None
    return Resolution(float(stated), "angabe", float(stated) ** 2)


def crown_area_m2(bbox: list[float], pixel_area_m2: float) -> float:
    x0, y0, x1, y1 = (float(v) for v in bbox)
    return math.pi / 4 * (x1 - x0) * (y1 - y0) * pixel_area_m2


def image_area_ha(photo: Photo, pixel_area_m2: float) -> float:
    return photo.width * photo.height * pixel_area_m2 / 10_000


def _corners(bbox: list[float]) -> list[tuple[float, float]]:
    x0, y0, x1, y1 = (float(v) for v in bbox)
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


class Shapes:
    """Rechnet Rahmen in Pixeln in Polygone im Bezugssystem des Bildes und in WGS84 um."""

    def __init__(self, geo: GeoInfo) -> None:
        self.geo = geo
        self.transformer = Transformer.from_crs(geo.epsg, 4326, always_xy=True)

    def crs(self, bbox: list[float]) -> list[list[float]]:
        return [[round(v, 3) for v in self.geo.pixel_to_crs(c, r)] for c, r in _corners(bbox)]

    def wgs84(self, ring: list[list[float]]) -> list[list[float]]:
        xs = np.asarray([p[0] for p in ring])
        ys = np.asarray([p[1] for p in ring])
        lons, lats = self.transformer.transform(xs, ys)
        return [
            [round(float(lon), 8), round(float(lat), 8)]
            for lon, lat in zip(lons, lats, strict=True)
        ]

    @staticmethod
    def wkt(ring: list[list[float]]) -> str:
        return "POLYGON((" + ", ".join(f"{x} {y}" for x, y in ring) + "))"


def apply_shape(row: Detection, shapes: Shapes | None, resolution: Resolution | None) -> None:
    """Setzt Polygon, Geometrie und Fläche einer Kronenmarkierung aus ihrem Rahmen."""
    bbox = [float(v) for v in row.bbox]
    if shapes is not None:
        ring = shapes.crs(bbox)
        row.polygon = ring
        row.geom = WKTElement(shapes.wkt(shapes.wgs84(ring)), srid=4326)
    row.area_m2 = round(crown_area_m2(bbox, resolution.pixel_area_m2), 3) if resolution else None


@handles("crowns")
async def take_crowns(
    db: AsyncSession, job: Job, envelope: ResultEnvelope, _files: dict[str, StoredFile]
) -> None:
    payload = cast(CrownPayload, envelope.payload)
    if job.photo_id is None:
        return
    photo = await db.get(Photo, job.photo_id)
    if photo is None:
        return
    geo = georeference(photo)
    shapes = Shapes(geo) if geo else None
    resolution = resolution_of(photo)
    calibration = await calibration_for(db, envelope.model.name, TASK)
    probabilities: list[float] = []
    for item in payload.crowns:
        probability = calibration.probability(item.score)
        probabilities.append(probability)
        row = Detection(
            photo_id=photo.id,
            job_id=job.id,
            kind=DetectionKind.CROWN,
            label=CROWN_CLASS,
            object_set=CROWN_SET,
            group_name=CROWN_GROUP,
            score=item.score,
            probability=round(probability, 6),
            bbox=[item.box.x0, item.box.y0, item.box.x1, item.box.y1],
            origin=Provenance.MODEL,
            model=envelope.model.name,
            model_revision=envelope.model.revision,
        )
        apply_shape(row, shapes, resolution)
        db.add(row)
    await db.execute(
        update(CountResult)
        .where(
            CountResult.photo_id == photo.id,
            CountResult.object_set == CROWN_SET,
            CountResult.current,
        )
        .values(current=False)
    )
    estimate = counting.estimate(probabilities)
    params: dict[str, Any] = dict(envelope.params) | {
        "kacheln": payload.tiles,
        "zusammengefuehrt": payload.merged,
        "bildgroesse": list(payload.image_size) if payload.image_size else None,
        "bodenaufloesung_m": payload.ground_resolution_m,
        "arbeitsfaktor": payload.working_scale,
        "bezugssystem": f"EPSG:{geo.epsg}" if geo else None,
        "kalibrierung": calibration.version,
    }
    db.add(
        CountResult(
            photo_id=photo.id,
            job_id=job.id,
            object_set=CROWN_SET,
            group_name=CROWN_GROUP,
            kind=DetectionKind.CROWN,
            model=envelope.model.name,
            model_revision=envelope.model.revision,
            params=params,
            seed=envelope.seed,
            code_version=envelope.code_version,
            detections=len(probabilities),
            expected=round(estimate.expected, 4),
            lower=estimate.lower,
            upper=estimate.upper,
            level=estimate.level,
            method=estimate.method,
            display_threshold=DISPLAY_THRESHOLD,
            above_threshold=sum(1 for p in probabilities if p >= DISPLAY_THRESHOLD),
            calibrated=calibration.calibrated,
        )
    )
    await db.flush()


async def current_count(db: AsyncSession, photo_id: Any) -> CountResult | None:
    return cast(
        CountResult | None,
        await db.scalar(
            select(CountResult).where(
                CountResult.photo_id == photo_id,
                CountResult.object_set == CROWN_SET,
                CountResult.current,
            )
        ),
    )


async def markings(db: AsyncSession, photo_id: Any) -> list[Detection]:
    """Kronen der aktuellen Zählung und von Fachleuten ergänzte Kronen, auch verworfene.

    Dieselbe Auswahl gilt für Karte und Export (`in_current_analysis`)."""
    return list(
        await db.scalars(
            select(Detection)
            .where(
                Detection.photo_id == photo_id,
                Detection.object_set == CROWN_SET,
                in_current_analysis(),
            )
            .order_by(Detection.created_at, Detection.id)
        )
    )


def weight(row: Detection) -> float:
    """Gewicht einer Markierung in Histogramm und Zählung: sicher oder ihre Wahrscheinlichkeit."""
    if row.status is ResultStatus.REJECTED:
        return 0.0
    if row.origin is Provenance.REVIEW or row.status in (
        ResultStatus.CONFIRMED,
        ResultStatus.CORRECTED,
    ):
        return 1.0
    return float(row.probability if row.probability is not None else row.score or 0.0)


def histogram(rows: list[Detection], pixel_area_m2: float) -> list[dict[str, Any]]:
    """Verteilung der Kronenflächen als erwartete Zahl je Klasse und Zahl über der Schwelle."""
    edges = list(HISTOGRAM_EDGES_M2)
    expected = [0.0] * len(edges)
    above = [0] * len(edges)
    for row in rows:
        w = weight(row)
        if w <= 0:
            continue
        area = crown_area_m2([float(v) for v in row.bbox], pixel_area_m2)
        index = max(i for i, low in enumerate(edges) if area >= low)
        expected[index] += w
        if w >= DISPLAY_THRESHOLD:
            above[index] += 1
    uppers: list[float | None] = [*edges[1:], None]
    return [
        {
            "lower_m2": edges[i],
            "upper_m2": uppers[i],
            "expected": round(expected[i], 3),
            "above_threshold": above[i],
        }
        for i in range(len(edges))
    ]


def per_hectare(values: dict[str, Any], area_ha: float) -> dict[str, float]:
    return {
        "expected": round(float(values["expected"]) / area_ha, 3),
        "lower": round(float(values["lower"]) / area_ha, 3),
        "upper": round(float(values["upper"]) / area_ha, 3),
    }


def automatic(row: CountResult) -> dict[str, Any]:
    return {
        "expected": row.expected,
        "lower": row.lower,
        "upper": row.upper,
        "level": row.level,
        "method": row.method,
        "detections": row.detections,
        "display_threshold": row.display_threshold,
        "above_threshold": row.above_threshold,
    }


def summarize(photo: Photo, row: CountResult, rows: list[Detection]) -> dict[str, Any]:
    """Zahl, Kronen je Hektar und Flächenverteilung einer Kronenzählung."""
    resolution = resolution_of(photo)
    geo = georeference(photo)
    fixed = corrected(rows)
    result: dict[str, Any] = {
        "georeferenced": geo is not None,
        "crs": f"EPSG:{geo.epsg}" if geo else None,
        "ground_resolution_m": round(resolution.metres, 6) if resolution else None,
        "resolution_source": resolution.source if resolution else None,
        "area_ha": None,
        "automatic": automatic(row),
        "corrected": fixed,
        "per_hectare": None,
        "histogram": None,
        "assumptions": ASSUMPTIONS,
    }
    if resolution is None:
        return result
    area = image_area_ha(photo, resolution.pixel_area_m2)
    result["area_ha"] = round(area, 4)
    result["per_hectare"] = {
        "automatic": per_hectare(result["automatic"], area),
        "corrected": per_hectare(fixed, area) if fixed else None,
        "level": row.level,
    }
    result["histogram"] = histogram(rows, resolution.pixel_area_m2)
    return result


def feature_collection(photo: Photo, rows: list[Detection], calibrated: bool) -> dict[str, Any]:
    """Kronen als GeoJSON in WGS84 nach RFC 7946, verworfene Kronen fehlen."""
    geo = georeference(photo)
    if geo is None:
        raise ValueError("ohne Georeferenz")
    shapes = Shapes(geo)
    resolution = resolution_of(photo)
    features = []
    for row in rows:
        if row.status is ResultStatus.REJECTED:
            continue
        bbox = [float(v) for v in row.bbox]
        features.append(
            {
                "type": "Feature",
                "id": str(row.id),
                "geometry": {"type": "Polygon", "coordinates": [shapes.wgs84(shapes.crs(bbox))]},
                "properties": {
                    "status": row.status.value,
                    "origin": row.origin.value,
                    "probability": row.probability,
                    "score": row.score,
                    "area_m2": round(crown_area_m2(bbox, resolution.pixel_area_m2), 3)
                    if resolution
                    else None,
                    "bbox_px": bbox,
                    "model": row.model,
                    "model_revision": row.model_revision,
                    "automatic": row.origin is Provenance.MODEL,
                },
            }
        )
    return {
        "type": "FeatureCollection",
        "features": features,
        "properties": {
            "photo_id": str(photo.id),
            "source_crs": f"EPSG:{geo.epsg}",
            "calibrated": calibrated,
        },
    }
