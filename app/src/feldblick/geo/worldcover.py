"""Landbedeckung aus ESA WorldCover 2021 über Bereichsabfragen auf Cloud-optimierte GeoTIFFs.

ESA WorldCover liegt in Kacheln von 3 mal 3 Grad mit 10 m Auflösung vor, jede Kachel
als GeoTIFF mit internen Kacheln von 1024 Pixeln. Gelesen werden nur der Kopf der
Datei und die internen Kacheln um den Ort. Beide liegen danach im Zwischenspeicher,
so reicht für weitere Orte derselben Gegend der Zwischenspeicher.

Ergebnis ist die Klasse am Ort und die Zusammensetzung im Umkreis, gewichtet mit der
Fläche jedes Pixels in der UTM-Zone des Ortes.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx
import numpy as np
import tifffile
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.external.cache import fetch_range
from feldblick.geo import to_utm

SERVICE = "worldcover"
HEADER_BYTES = 262_144
MAX_HEADER_BYTES = 4 * 1024 * 1024
DEFAULT_RADIUS_M = 250.0
LICENSE = "CC BY 4.0"
CITATION = (
    "© ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed "
    "by ESA WorldCover consortium. Zanaga, D. et al. (2022). ESA WorldCover 10 m 2021 v200. "
    "https://doi.org/10.5281/zenodo.7254221"
)

CLASSES: dict[int, tuple[str, str]] = {
    10: ("Baumbestand", "Tree cover"),
    20: ("Gebüsch", "Shrubland"),
    30: ("Grünland", "Grassland"),
    40: ("Ackerland", "Cropland"),
    50: ("Bebaute Fläche", "Built-up"),
    60: ("Vegetationsarme Fläche", "Bare or sparse vegetation"),
    70: ("Schnee und Eis", "Snow and ice"),
    80: ("Gewässer", "Permanent water bodies"),
    90: ("Krautiges Feuchtgebiet", "Herbaceous wetland"),
    95: ("Mangroven", "Mangroves"),
    100: ("Moos und Flechten", "Moss and lichen"),
}


def tile_name(lat: float, lon: float) -> str:
    """Name der 3-Grad-Kachel nach ihrer südwestlichen Ecke, etwa N51E012."""
    lat0 = math.floor(lat / 3) * 3
    lon0 = math.floor(lon / 3) * 3
    ns = "N" if lat0 >= 0 else "S"
    ew = "E" if lon0 >= 0 else "W"
    return f"{ns}{abs(lat0):02d}{ew}{abs(lon0):03d}"


@dataclass
class Landcover:
    point_class: int | None
    shares: dict[int, float]
    areas_m2: dict[int, float]
    radius_m: float
    url: str
    tile: str
    retrieved_at: datetime
    checksums: list[str] = field(default_factory=list)
    from_cache: bool = False
    clipped: bool = False

    def as_json(self) -> dict[str, Any]:
        return {
            "klasse": self.point_class,
            "klasse_name": _label(self.point_class),
            "umkreis_m": self.radius_m,
            "anteile": {str(k): round(v, 6) for k, v in sorted(self.shares.items())},
            "flaechen_m2": {str(k): round(v, 1) for k, v in sorted(self.areas_m2.items())},
            "namen": {str(k): _label(k) for k in sorted(self.shares)},
            "kachel": self.tile,
            "am_rand_beschnitten": self.clipped,
        }


def _label(code: int | None) -> dict[str, str] | None:
    if code is None or code not in CLASSES:
        return None
    de, en = CLASSES[code]
    return {"de": de, "en": en}


@dataclass(frozen=True)
class _Layout:
    page: Any
    width: int
    height: int
    tile_width: int
    tile_height: int
    origin_x: float
    origin_y: float
    size_x: float
    size_y: float

    @property
    def tiles_across(self) -> int:
        return math.ceil(self.width / self.tile_width)


def _layout(header: bytes) -> _Layout:
    tif = tifffile.TiffFile(io.BytesIO(header))
    page = tif.pages.first
    if not page.is_tiled:
        raise ValueError("GeoTIFF ohne interne Kacheln")
    scale = page.tags[33550].value
    tie = page.tags[33922].value
    offsets = page.dataoffsets
    counts = page.databytecounts
    if len(offsets) != len(counts) or not len(offsets):
        raise ValueError("Kachelverzeichnis unvollständig")
    i, j, _k, x, y, _z = (float(v) for v in tie[:6])
    return _Layout(
        page=page,
        width=int(page.imagewidth),
        height=int(page.imagelength),
        tile_width=int(page.tilewidth),
        tile_height=int(page.tilelength),
        origin_x=x - i * float(scale[0]),
        origin_y=y + j * float(scale[1]),
        size_x=float(scale[0]),
        size_y=float(scale[1]),
    )


def _pixel_areas(layout: _Layout, rows: range, cols: range, transform: Any) -> np.ndarray:
    """Fläche jedes Pixels in Quadratmetern aus seinen vier Ecken in UTM (Gaußsche Trapezformel)."""
    lons = layout.origin_x + np.arange(cols.start, cols.stop + 1) * layout.size_x
    lats = layout.origin_y - np.arange(rows.start, rows.stop + 1) * layout.size_y
    grid_lon, grid_lat = np.meshgrid(lons, lats)
    x, y = transform.transform(grid_lon, grid_lat)
    x, y = np.asarray(x), np.asarray(y)
    x0, y0 = x[:-1, :-1], y[:-1, :-1]
    x1, y1 = x[:-1, 1:], y[:-1, 1:]
    x2, y2 = x[1:, 1:], y[1:, 1:]
    x3, y3 = x[1:, :-1], y[1:, :-1]
    twice = (x0 * y1 - x1 * y0) + (x1 * y2 - x2 * y1) + (x2 * y3 - x3 * y2) + (x3 * y0 - x0 * y3)
    areas: np.ndarray = np.abs(twice) / 2
    return areas


async def read_landcover(
    db: AsyncSession,
    settings: Settings,
    http: httpx.AsyncClient,
    lat: float,
    lon: float,
    radius_m: float = DEFAULT_RADIUS_M,
) -> Landcover:
    """Klasse am Ort und Flächenanteile der Klassen im Umkreis."""
    tile = tile_name(lat, lon)
    url = settings.worldcover_url.format(tile=tile)
    size = HEADER_BYTES
    while True:
        header = await fetch_range(db, settings, http, SERVICE, url, 0, size)
        try:
            layout = _layout(header.content)
            break
        except (ValueError, KeyError, IndexError, tifffile.TiffFileError):
            if size >= MAX_HEADER_BYTES or len(header.content) < size:
                raise
            size *= 4
    checksums = [header.sha256]
    from_cache = header.from_cache
    col = (lon - layout.origin_x) / layout.size_x
    row = (layout.origin_y - lat) / layout.size_y
    margin_rows = radius_m / (111_320 * layout.size_y) + 2
    margin_cols = radius_m / (111_320 * math.cos(math.radians(lat)) * layout.size_x) + 2
    r0, r1 = math.floor(row - margin_rows), math.ceil(row + margin_rows)
    c0, c1 = math.floor(col - margin_cols), math.ceil(col + margin_cols)
    clipped = r0 < 0 or c0 < 0 or r1 > layout.height or c1 > layout.width
    r0, r1 = max(r0, 0), min(r1, layout.height)
    c0, c1 = max(c0, 0), min(c1, layout.width)
    if r1 <= r0 or c1 <= c0:
        raise ValueError("Ort liegt außerhalb der Kachel")
    window = np.zeros((r1 - r0, c1 - c0), dtype=np.uint8)
    th, tw = layout.tile_height, layout.tile_width
    for tr in range(r0 // th, (r1 - 1) // th + 1):
        for tc in range(c0 // tw, (c1 - 1) // tw + 1):
            index = tr * layout.tiles_across + tc
            offset = int(layout.page.dataoffsets[index])
            count = int(layout.page.databytecounts[index])
            part = await fetch_range(db, settings, http, SERVICE, url, offset, count)
            checksums.append(part.sha256)
            from_cache = from_cache and part.from_cache
            decoded, _indices, _shape = layout.page.decode(part.content, index)
            block = np.asarray(decoded).reshape(th, tw)
            top, left = tr * th, tc * tw
            ys = slice(max(r0, top), min(r1, top + th))
            xs = slice(max(c0, left), min(c1, left + tw))
            window[ys.start - r0 : ys.stop - r0, xs.start - c0 : xs.stop - c0] = block[
                ys.start - top : ys.stop - top, xs.start - left : xs.stop - left
            ]
    transform = to_utm(lon, lat)
    px, py = transform.transform(lon, lat)
    centers_lon = layout.origin_x + (np.arange(c0, c1) + 0.5) * layout.size_x
    centers_lat = layout.origin_y - (np.arange(r0, r1) + 0.5) * layout.size_y
    grid_lon, grid_lat = np.meshgrid(centers_lon, centers_lat)
    cx, cy = transform.transform(grid_lon, grid_lat)
    inside = np.hypot(np.asarray(cx) - px, np.asarray(cy) - py) <= radius_m
    areas = _pixel_areas(layout, range(r0, r1), range(c0, c1), transform)
    valid = inside & (window > 0)
    totals: dict[int, float] = {}
    for code in np.unique(window[valid]):
        totals[int(code)] = float(areas[valid & (window == code)].sum())
    total = sum(totals.values())
    shares = {k: v / total for k, v in totals.items()} if total > 0 else {}
    pr, pc = math.floor(row) - r0, math.floor(col) - c0
    point_value = (
        int(window[pr, pc]) if 0 <= pr < window.shape[0] and 0 <= pc < window.shape[1] else 0
    )
    return Landcover(
        point_class=point_value or None,
        shares=shares,
        areas_m2=totals,
        radius_m=radius_m,
        url=url,
        tile=tile,
        retrieved_at=header.retrieved_at,
        checksums=checksums,
        from_cache=from_cache,
        clipped=clipped,
    )
