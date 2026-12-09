"""Gebiet, das die Grundkarte abdeckt.

basemap.de liefert Kacheln nur für Deutschland. Außerhalb zeigt die Karte sonst eine leere
Fläche. Mit dem Gebiet erkennt die Oberfläche, ob ein Ausschnitt abgedeckt ist, und zeigt
dort einen Hinweis oder wechselt auf die zweite Grundkarte.

`BASEMAP_COVERAGE` nennt das Gebiet: `deutschland` für den mitgelieferten Umriss, `welt` für
eine Grundkarte ohne Grenze, vier Zahlen `West,Süd,Ost,Nord` in Grad oder den Pfad einer
GeoJSON-Datei mit einem Polygon oder Multipolygon in WGS 84. Ohne Angabe gilt der Umriss
Deutschlands, solange die Grundkarte basemap.de ist, sonst keine Grenze.

Der Umriss Deutschlands stammt aus den Verwaltungsgebieten 1:250 000 des BKG
(dl-de/by-2-0) und ist vereinigt und vereinfacht, siehe `tools/grundkarte/abdeckung.py`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

GERMANY_FILE = Path(__file__).with_name("daten") / "basemap-de.geojson"
#: Host und Pfadanfang der Stildateien von basemap.de. Nur dafür gilt der Umriss von selbst.
BASEMAP_DE = "sgx.geodatenzentrum.de/gdz_basemapde_"
#: Mehr Punkte prüft der Browser nicht bei jeder Bewegung der Karte.
MAX_POINTS = 20_000
MAX_BYTES = 2 * 1024 * 1024

GERMANY: Literal["deutschland"] = "deutschland"
WORLD = "welt"
CUSTOM: Literal["eigene"] = "eigene"


@dataclass(frozen=True)
class Coverage:
    #: `deutschland` für den mitgelieferten Umriss, sonst `eigene`.
    region: Literal["deutschland", "eigene"]
    geometry: dict[str, Any]


def is_basemap_de(url: str) -> bool:
    return BASEMAP_DE in url


def _ring(points: Any) -> list[list[float]]:
    if not isinstance(points, list) or len(points) < 4:
        raise ValueError("basemap_coverage")
    ring = []
    for point in points:
        if not isinstance(point, list) or len(point) < 2:
            raise ValueError("basemap_coverage")
        lon, lat = point[0], point[1]
        if isinstance(lon, bool) or isinstance(lat, bool):
            raise ValueError("basemap_coverage")
        if not isinstance(lon, int | float) or not isinstance(lat, int | float):
            raise ValueError("basemap_coverage")
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError("basemap_coverage")
        ring.append([float(lon), float(lat)])
    if ring[0] != ring[-1]:
        raise ValueError("basemap_coverage")
    return ring


def _geometry(data: Any) -> dict[str, Any]:
    """Polygon oder Multipolygon aus Geometrie, Feature oder Sammlung mit einem Feature."""
    if isinstance(data, dict) and data.get("type") == "FeatureCollection":
        features = data.get("features")
        if not isinstance(features, list) or len(features) != 1:
            raise ValueError("basemap_coverage")
        data = features[0]
    if isinstance(data, dict) and data.get("type") == "Feature":
        data = data.get("geometry")
    if not isinstance(data, dict):
        raise ValueError("basemap_coverage")
    kind, coordinates = data.get("type"), data.get("coordinates")
    if kind not in {"Polygon", "MultiPolygon"}:
        raise ValueError("basemap_coverage")
    polygons: Any = [coordinates] if kind == "Polygon" else coordinates
    if not isinstance(polygons, list) or not polygons:
        raise ValueError("basemap_coverage")
    result = []
    for polygon in polygons:
        if not isinstance(polygon, list) or not polygon:
            raise ValueError("basemap_coverage")
        result.append([_ring(ring) for ring in polygon])
    if sum(len(ring) for polygon in result for ring in polygon) > MAX_POINTS:
        raise ValueError("basemap_coverage_size")
    return {"type": "MultiPolygon", "coordinates": result}


def _box(value: str) -> dict[str, Any] | None:
    parts = [part.strip() for part in value.split(",")]
    if len(parts) != 4:
        return None
    try:
        west, south, east, north = (float(part) for part in parts)
    except ValueError:
        return None
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("basemap_coverage")
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {"type": "MultiPolygon", "coordinates": [[ring]]}


@lru_cache(maxsize=1)
def germany() -> Coverage:
    data = json.loads(GERMANY_FILE.read_text(encoding="utf-8"))
    return Coverage(GERMANY, _geometry(data))


@lru_cache(maxsize=8)
def _from_file(path: str, modified: float, size: int) -> Coverage:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError("basemap_coverage") from error
    return Coverage(CUSTOM, _geometry(data))


def resolve(value: str | None, basemap_url: str) -> Coverage | None:
    """Gebiet der Grundkarte, None ohne Grenze. Wirft ValueError mit dem Kürzel der Meldung."""
    text = (value or "").strip()
    if not text:
        return germany() if is_basemap_de(basemap_url) else None
    key = text.lower()
    if key == WORLD:
        return None
    if key == GERMANY:
        return germany()
    box = _box(text)
    if box is not None:
        return Coverage(CUSTOM, box)
    path = Path(text)
    try:
        status = path.stat()
    except OSError as error:
        raise ValueError("basemap_coverage") from error
    if not path.is_file() or status.st_size > MAX_BYTES:
        raise ValueError("basemap_coverage_size" if path.is_file() else "basemap_coverage")
    return _from_file(str(path), status.st_mtime, status.st_size)
