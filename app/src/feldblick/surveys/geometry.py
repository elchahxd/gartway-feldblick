"""Ebene Geometrie für Stichprobenpläne in UTM, ohne GEOS.

Ein Gebiet besteht aus Polygonen mit Außenring und Löchern. Benötigt werden nur Punkt im
Gebiet, Quadrat vollständig im Gebiet, Fläche, Schwerpunkt, Grenzen und Drehung. Gültigkeit
und Flächen in der Datenbank prüft PostGIS.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

Point = tuple[float, float]
Ring = list[Point]


def _ring(raw: Any) -> Ring:
    points = [(float(p[0]), float(p[1])) for p in raw]
    if len(points) < 4 or points[0] != points[-1]:
        raise ValueError("Ein Ring braucht mindestens vier Punkte und muss geschlossen sein.")
    return points[:-1]


def _shoelace(ring: Ring) -> float:
    total = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        total += x1 * y2 - x2 * y1
    return total / 2


def _edges(ring: Ring) -> Iterator[tuple[Point, Point]]:
    yield from zip(ring, ring[1:] + ring[:1], strict=True)


def _inside_ring(x: float, y: float, ring: Ring) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in _edges(ring):
        if (y1 > y) != (y2 > y):
            crossing = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < crossing:
                inside = not inside
    return inside


def _orientation(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Echte Kreuzung zweier Strecken. Berührung zählt nicht."""
    d1, d2 = _orientation(c, d, a), _orientation(c, d, b)
    d3, d4 = _orientation(a, b, c), _orientation(a, b, d)
    return d1 * d2 < 0 and d3 * d4 < 0


@dataclass(frozen=True)
class Polygon:
    exterior: Ring
    holes: tuple[Ring, ...] = ()

    @property
    def rings(self) -> tuple[Ring, ...]:
        return (self.exterior, *self.holes)

    @property
    def area(self) -> float:
        return abs(_shoelace(self.exterior)) - sum(abs(_shoelace(h)) for h in self.holes)

    def contains_point(self, x: float, y: float) -> bool:
        return _inside_ring(x, y, self.exterior) and not any(
            _inside_ring(x, y, h) for h in self.holes
        )


@dataclass(frozen=True)
class Area:
    polygons: tuple[Polygon, ...]

    @classmethod
    def from_geojson(
        cls, geojson: dict[str, Any], project: Callable[[float, float], Point] | None = None
    ) -> Area:
        kind = geojson.get("type")
        coordinates = geojson.get("coordinates")
        if kind == "Polygon":
            raw = [coordinates]
        elif kind == "MultiPolygon":
            raw = list(coordinates or [])
        else:
            raise ValueError("Das Gebiet muss eine Fläche sein.")
        polygons = []
        for rings in raw:
            if not rings:
                raise ValueError("Das Gebiet muss eine Fläche sein.")
            parsed = [_ring(r) for r in rings]
            if project is not None:
                parsed = [[project(x, y) for x, y in r] for r in parsed]
            polygons.append(Polygon(parsed[0], tuple(parsed[1:])))
        if not polygons:
            raise ValueError("Das Gebiet muss eine Fläche sein.")
        return cls(tuple(polygons))

    @property
    def area(self) -> float:
        return sum(p.area for p in self.polygons)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        xs = [x for p in self.polygons for x, _ in p.exterior]
        ys = [y for p in self.polygons for _, y in p.exterior]
        return min(xs), min(ys), max(xs), max(ys)

    def centroid(self) -> Point:
        total, cx, cy = 0.0, 0.0, 0.0
        for polygon in self.polygons:
            for ring, sign in [(polygon.exterior, 1.0)] + [(h, -1.0) for h in polygon.holes]:
                signed = _shoelace(ring)
                if signed == 0:
                    continue
                factor = sign * (1 if signed > 0 else -1)
                for (x1, y1), (x2, y2) in _edges(ring):
                    step = x1 * y2 - x2 * y1
                    cx += factor * (x1 + x2) * step
                    cy += factor * (y1 + y2) * step
                total += factor * signed
        if total == 0:
            minx, miny, maxx, maxy = self.bounds
            return (minx + maxx) / 2, (miny + maxy) / 2
        return cx / (6 * total), cy / (6 * total)

    def contains_point(self, x: float, y: float) -> bool:
        return any(p.contains_point(x, y) for p in self.polygons)

    def contains_ring(self, corners: Ring) -> bool:
        """Ein konvexes Viereck liegt vollständig im Gebiet."""
        if not all(self.contains_point(x, y) for x, y in corners):
            return False
        square_edges = list(_edges(corners))
        for polygon in self.polygons:
            for ring in polygon.rings:
                for a, b in _edges(ring):
                    if any(_cross(a, b, c, d) for c, d in square_edges):
                        return False
                    if _strictly_inside_convex(a, corners):
                        return False
        return True

    def rotated(self, degrees: float, pivot: Point) -> Area:
        return Area(
            tuple(
                Polygon(
                    rotate_ring(p.exterior, degrees, pivot),
                    tuple(rotate_ring(h, degrees, pivot) for h in p.holes),
                )
                for p in self.polygons
            )
        )


def _strictly_inside_convex(point: Point, corners: Ring) -> bool:
    signs = [_orientation(a, b, point) for a, b in _edges(corners)]
    return all(s > 0 for s in signs) or all(s < 0 for s in signs)


def rotate(point: Point, degrees: float, pivot: Point) -> Point:
    angle = math.radians(degrees)
    dx, dy = point[0] - pivot[0], point[1] - pivot[1]
    return (
        pivot[0] + dx * math.cos(angle) - dy * math.sin(angle),
        pivot[1] + dx * math.sin(angle) + dy * math.cos(angle),
    )


def rotate_ring(ring: Ring, degrees: float, pivot: Point) -> Ring:
    return [rotate(p, degrees, pivot) for p in ring]


def square(center: Point, side: float, degrees: float = 0.0) -> Ring:
    """Ecken eines Quadrats gegen den Uhrzeigersinn, um `degrees` um die Mitte gedreht."""
    half = side / 2
    x, y = center
    corners = [
        (x - half, y - half),
        (x + half, y - half),
        (x + half, y + half),
        (x - half, y + half),
    ]
    return rotate_ring(corners, degrees, center) if degrees else corners


def polygon_wkt(ring: Ring) -> str:
    closed = [*ring, ring[0]]
    return "POLYGON((" + ", ".join(f"{x!r} {y!r}" for x, y in closed) + "))"


def polygon_geojson(ring: Ring) -> dict[str, Any]:
    closed = [*ring, ring[0]]
    return {"type": "Polygon", "coordinates": [[[x, y] for x, y in closed]]}
