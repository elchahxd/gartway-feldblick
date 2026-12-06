"""GeoTIFF lesen und bereinigen mit tifffile und pyproj, ohne GDAL.

Gelesen werden Bezugssystem (EPSG), Transformation von Bild- in Kartenkoordinaten,
Bodenauflösung und der Umriss in WGS84. Beim Bereinigen bleiben nur Bilddaten und
die Geo-Kennungen erhalten.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import tifffile
from pyproj import CRS, Transformer

GEO_TAGS = (33550, 33922, 34264, 34735, 34736, 34737, 42113)


@dataclass(frozen=True)
class GeoInfo:
    epsg: int
    # Affine Transformation (a, b, c, d, e, f): x = a*col + b*row + c, y = d*col + e*row + f
    transform: tuple[float, float, float, float, float, float]
    width: int
    height: int
    projected: bool

    @classmethod
    def from_json(cls, data: dict[str, Any], width: int, height: int) -> GeoInfo | None:
        """Georeferenz aus `Photo.geo` oder None, wenn das Foto keine trägt."""
        transform = data.get("transform")
        if not data.get("epsg") or not isinstance(transform, list) or len(transform) != 6:
            return None
        epsg = int(data["epsg"])
        projected = data.get("projected")
        if projected is None:
            projected = CRS.from_epsg(epsg).is_projected
        return cls(
            epsg=epsg,
            transform=tuple(float(v) for v in transform),  # type: ignore[arg-type]
            width=width,
            height=height,
            projected=bool(projected),
        )

    def pixel_to_crs(self, col: float, row: float) -> tuple[float, float]:
        a, b, c, d, e, f = self.transform
        return a * col + b * row + c, d * col + e * row + f

    def crs_to_pixel(self, x: float, y: float) -> tuple[float, float]:
        a, b, c, d, e, f = self.transform
        det = a * e - b * d
        col = (e * (x - c) - b * (y - f)) / det
        row = (-d * (x - c) + a * (y - f)) / det
        return col, row

    def to_wgs84(self, points: list[tuple[float, float]]) -> list[tuple[float, float]]:
        """Punkte im Bezugssystem des Bildes nach WGS84 (Länge, Breite)."""
        transformer = Transformer.from_crs(self.epsg, 4326, always_xy=True)
        return [tuple(transformer.transform(x, y)) for x, y in points]

    def pixels_to_wgs84(self, points: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return self.to_wgs84([self.pixel_to_crs(c, r) for c, r in points])

    def footprint(self) -> list[tuple[float, float]]:
        corners = [(0, 0), (self.width, 0), (self.width, self.height), (0, self.height), (0, 0)]
        return self.pixels_to_wgs84([(float(c), float(r)) for c, r in corners])

    def ground_resolution_m(self) -> float:
        """Kantenlänge eines Pixels in Metern."""
        a, b, _c, d, e, _f = self.transform
        size_x = math.hypot(a, d)
        size_y = math.hypot(b, e)
        size = (size_x + size_y) / 2
        if self.projected:
            unit = CRS.from_epsg(self.epsg).axis_info[0].unit_conversion_factor
            return size * unit
        _lon, lat = self.footprint()[0]
        return size * 111_320 * math.cos(math.radians(lat))

    def as_json(self) -> dict[str, Any]:
        lon, lat = self.pixels_to_wgs84([(self.width / 2, self.height / 2)])[0]
        return {
            "epsg": self.epsg,
            "projected": self.projected,
            "transform": list(self.transform),
            "bodenaufloesung_m": round(self.ground_resolution_m(), 6),
            "mitte": [lon, lat],
        }


def _key(tags: dict[str, Any], name: str) -> int | None:
    value = tags.get(name)
    if value is None:
        return None
    raw = getattr(value, "value", value)
    try:
        number = int(raw)
    except (TypeError, ValueError):
        return None
    return number if 1024 <= number < 32767 else None


def read_geoinfo(path: Path) -> GeoInfo | None:
    """Georeferenz eines TIFF oder None, wenn das Bild keine trägt."""
    with tifffile.TiffFile(path) as tif:
        page = tif.pages.first
        tags = page.geotiff_tags or {}
        width, height = int(page.imagewidth), int(page.imagelength)
    if not tags:
        return None
    projected = _key(tags, "ProjectedCSTypeGeoKey")
    geographic = _key(tags, "GeographicTypeGeoKey")
    epsg = projected or geographic
    if epsg is None:
        return None
    if "ModelTransformation" in tags:
        m = np.asarray(tags["ModelTransformation"], dtype=float).reshape(4, 4)
        transform = (m[0, 0], m[0, 1], m[0, 3], m[1, 0], m[1, 1], m[1, 3])
    elif "ModelPixelScale" in tags and "ModelTiepoint" in tags:
        sx, sy = float(tags["ModelPixelScale"][0]), float(tags["ModelPixelScale"][1])
        i, j, _k, x, y, _z = (float(v) for v in tags["ModelTiepoint"][:6])
        transform = (sx, 0.0, x - i * sx, 0.0, -sy, y + j * sy)
    else:
        return None
    return GeoInfo(
        epsg=epsg,
        transform=tuple(float(v) for v in transform),  # type: ignore[arg-type]
        width=width,
        height=height,
        projected=projected is not None,
    )


def read_rgb(path: Path) -> np.ndarray:
    """Bilddaten als RGB mit 8 Bit. Mehrkanalige Bilder liefern die ersten drei Kanäle."""
    data = tifffile.imread(path)
    if data.ndim == 2:
        data = np.stack([data] * 3, axis=-1)
    elif data.ndim == 3 and data.shape[0] in (3, 4) and data.shape[-1] not in (3, 4):
        data = np.moveaxis(data, 0, -1)
    if data.ndim != 3:
        raise ValueError("Bildform wird nicht unterstützt")
    data = data[..., :3]
    if data.dtype != np.uint8:
        values = data.astype(np.float32)
        low, high = np.percentile(values, [1, 99])
        scale = max(float(high - low), 1e-6)
        data = np.clip((values - low) / scale * 255, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(data)


def sanitize_tiff(path: Path) -> None:
    """Schreibt das TIFF neu, nur mit Bilddaten und Geo-Kennungen."""
    with tifffile.TiffFile(path) as tif:
        page = tif.pages.first
        data = page.asarray()
        extratags = []
        for code in GEO_TAGS:
            tag = page.tags.get(code)
            if tag is not None:
                extratags.append((code, int(tag.dtype), tag.count, tag.value, True))
        photometric = "rgb" if data.ndim == 3 and data.shape[-1] in (3, 4) else "minisblack"
        planar = page.planarconfig
    tile = (256, 256) if min(data.shape[0], data.shape[1]) >= 256 else None
    tifffile.imwrite(
        path,
        data,
        photometric=photometric,
        planarconfig=planar,
        compression="zlib",
        tile=tile,
        extratags=extratags,
        metadata=None,
    )
