"""Stichprobenpläne für Probeflächen: systematisches Raster und zufällige Punkte.

Gerechnet wird in der UTM-Zone des Gebietsmittelpunkts. Probeflächen sind Quadrate mit
der angegebenen Fläche und liegen vollständig im Gebiet.

- Raster: Mittelpunkte im festen Abstand, der Ursprung des Rasters ist mit dem Startwert
  zufällig verschoben (systematische Stichprobe mit zufälligem Start). Das Raster lässt
  sich drehen, die Quadrate drehen mit.
- Zufall: Mittelpunkte gleichverteilt im Gebiet, Ablehnung bei zu geringem Abstand zu
  einem gezogenen Punkt oder wenn das Quadrat nicht ins Gebiet passt.

Gleicher Startwert, gleiches Gebiet und gleiche Parameter ergeben denselben Plan.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from pyproj import Transformer

from feldblick.geo import utm_epsg
from feldblick.surveys.geometry import Area, Point, Ring, rotate, square

MAX_PLOTS = 2000
ATTEMPTS_PER_PLOT = 200


@dataclass
class Plan:
    design: str
    epsg: int
    plot_size_m2: float
    seed: int
    rotation_deg: float = 0.0
    centers: list[Point] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)
    hints: list[str] = field(default_factory=list)

    @property
    def side_m(self) -> float:
        return math.sqrt(self.plot_size_m2)

    def squares(self) -> list[Ring]:
        return [square(c, self.side_m, self.rotation_deg) for c in self.centers]

    def as_json(self, area_m2: float) -> dict[str, Any]:
        return {
            "art": self.design,
            "epsg": self.epsg,
            "flaeche_m2": self.plot_size_m2,
            "startwert": self.seed,
            "anzahl": len(self.centers),
            "gebiet_m2": round(area_m2, 1),
            "hinweise": self.hints,
            **self.params,
        }


@dataclass(frozen=True)
class Projected:
    area: Area
    epsg: int
    back: Transformer

    def to_wgs84(self, ring: Ring) -> Ring:
        xs, ys = self.back.transform([x for x, _ in ring], [y for _, y in ring])
        return list(zip(map(float, xs), map(float, ys), strict=True))


def area_in_utm(geojson: dict[str, Any]) -> Projected:
    """Gebiet aus GeoJSON in WGS84 in die UTM-Zone seines Mittelpunkts."""
    plain = Area.from_geojson(geojson)
    lon, lat = plain.centroid()
    epsg = utm_epsg(lon, lat)
    forward = Transformer.from_crs(4326, epsg, always_xy=True)
    area = Area.from_geojson(geojson, lambda x, y: forward.transform(x, y))
    return Projected(area, epsg, Transformer.from_crs(epsg, 4326, always_xy=True))


def grid(
    area: Area,
    *,
    spacing_m: float,
    plot_size_m2: float,
    seed: int,
    epsg: int,
    rotation_deg: float = 0.0,
) -> Plan:
    """Systematisches Raster mit zufällig verschobenem Ursprung."""
    if spacing_m <= 0 or plot_size_m2 <= 0:
        raise ValueError("Abstand und Fläche müssen positiv sein.")
    side = math.sqrt(plot_size_m2)
    if side > spacing_m:
        raise ValueError("Die Probeflächen sind größer als der Rasterabstand.")
    rng = np.random.default_rng(seed)
    offset = rng.uniform(0, spacing_m, size=2)
    pivot = area.centroid()
    working = area.rotated(-rotation_deg, pivot) if rotation_deg else area
    minx, miny, maxx, maxy = working.bounds
    plan = Plan(
        "systematisch",
        epsg,
        plot_size_m2,
        seed,
        rotation_deg=rotation_deg,
        params={
            "abstand_m": spacing_m,
            "drehung_grad": rotation_deg,
            "versatz_m": [round(float(offset[0]), 3), round(float(offset[1]), 3)],
        },
    )
    rows = math.ceil((maxy - miny) / spacing_m) + 2
    columns = math.ceil((maxx - minx) / spacing_m) + 2
    for row in range(rows):
        y = miny - spacing_m + float(offset[1]) + row * spacing_m
        for column in range(columns):
            x = minx - spacing_m + float(offset[0]) + column * spacing_m
            if not working.contains_ring(square((x, y), side)):
                continue
            if len(plan.centers) >= MAX_PLOTS:
                plan.hints.append("hoechstzahl_erreicht")
                return plan
            plan.centers.append(rotate((x, y), rotation_deg, pivot) if rotation_deg else (x, y))
    if not plan.centers:
        plan.hints.append("keine_flaeche_passt")
    return plan


def random_points(
    area: Area,
    *,
    count: int,
    min_distance_m: float,
    plot_size_m2: float,
    seed: int,
    epsg: int,
) -> Plan:
    """Zufällige Mittelpunkte mit Mindestabstand, Quadrate vollständig im Gebiet."""
    if count < 1 or count > MAX_PLOTS:
        raise ValueError("Die Zahl der Probeflächen liegt zwischen 1 und 2000.")
    if plot_size_m2 <= 0 or min_distance_m < 0:
        raise ValueError("Fläche und Mindestabstand sind nicht gültig.")
    side = math.sqrt(plot_size_m2)
    # Quadrate dürfen sich nicht überlappen. Ohne größeren Mindestabstand gilt deshalb
    # die Diagonale als Abstand der Mittelpunkte.
    distance = max(min_distance_m, side * math.sqrt(2))
    rng = np.random.default_rng(seed)
    minx, miny, maxx, maxy = area.bounds
    plan = Plan(
        "zufaellig",
        epsg,
        plot_size_m2,
        seed,
        params={
            "angefordert": count,
            "mindestabstand_m": min_distance_m,
            "wirksamer_abstand_m": round(distance, 3),
        },
    )
    attempts = 0
    limit = count * ATTEMPTS_PER_PLOT
    while len(plan.centers) < count and attempts < limit:
        attempts += 1
        x, y = float(rng.uniform(minx, maxx)), float(rng.uniform(miny, maxy))
        if any(math.hypot(x - cx, y - cy) < distance for cx, cy in plan.centers):
            continue
        if area.contains_ring(square((x, y), side)):
            plan.centers.append((x, y))
    plan.params["versuche"] = attempts
    if len(plan.centers) < count:
        plan.hints.append("weniger_als_angefordert")
    return plan
