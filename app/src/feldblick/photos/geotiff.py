"""GeoTIFF lesen und bereinigen mit tifffile und pyproj, ohne GDAL.

Gelesen werden Bezugssystem (EPSG), Transformation von Bild- in Kartenkoordinaten,
Bodenauflösung und der Umriss in WGS84. Beim Bereinigen bleiben nur Bilddaten und
die Geo-Kennungen erhalten.

Flächen kommen bei projizierten Rastern aus der Determinante der Transformation und der
Einheit des Bezugssystems, bei geografischen aus dem Umriss auf dem Ellipsoid. Weicht der
Flächenmaßstab der Projektion in der Bildmitte um mehr als ein Prozent von 1 ab, etwa bei
Web Mercator, wird er herausgerechnet. Die Bodenauflösung für die Arbeitsgröße der Modelle
ist davon getrennt das geometrische Mittel der beiden Pixelkanten am Boden.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import tifffile
from PIL import Image
from pyproj import CRS, Geod, Proj, Transformer
from pyproj.exceptions import CRSError, ProjError

from feldblick.errors import GeoreferenceError

GEO_TAGS = (33550, 33922, 34264, 34735, 34736, 34737, 42113)
GEOD = Geod(ellps="WGS84")
# Ab dieser Abweichung des Flächenmaßstabs von 1 wird er herausgerechnet. UTM und
# Gauß-Krüger bleiben darunter, ihre Kartenmeter gelten als Bodenmeter.
SCALE_TOLERANCE = 0.01
MODEL_PROJECTED, MODEL_GEOGRAPHIC = 1, 2
USER_DEFINED = 32767


@lru_cache(maxsize=64)
def _crs(epsg: int) -> CRS:
    return CRS.from_epsg(epsg)


@lru_cache(maxsize=64)
def _proj(epsg: int) -> Proj:
    return Proj(_crs(epsg))


@lru_cache(maxsize=64)
def _to_wgs84(epsg: int) -> Transformer:
    return Transformer.from_crs(epsg, 4326, always_xy=True)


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
        transformer = _to_wgs84(self.epsg)
        return [tuple(transformer.transform(x, y, errcheck=True)) for x, y in points]

    def pixels_to_wgs84(self, points: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return self.to_wgs84([self.pixel_to_crs(c, r) for c, r in points])

    def footprint(self) -> list[tuple[float, float]]:
        corners = [(0, 0), (self.width, 0), (self.width, self.height), (0, self.height), (0, 0)]
        return self.pixels_to_wgs84([(float(c), float(r)) for c, r in corners])

    def center_wgs84(self) -> tuple[float, float]:
        return self.pixels_to_wgs84([(self.width / 2, self.height / 2)])[0]

    def _unit(self) -> float:
        return float(_crs(self.epsg).axis_info[0].unit_conversion_factor)

    def _areal_scale(self) -> float:
        """Flächenmaßstab der Projektion in der Bildmitte, 1 innerhalb der Toleranz."""
        lon, lat = self.center_wgs84()
        scale = float(_proj(self.epsg).get_factors(lon, lat, errcheck=True).areal_scale)
        return scale if abs(scale - 1) > SCALE_TOLERANCE else 1.0

    def pixel_edges_m(self) -> tuple[float, float]:
        """Länge eines Pixelschritts längs der Zeile und längs der Spalte am Boden, in der Mitte."""
        a, b, _c, d, e, _f = self.transform
        if self.projected:
            factor = self._unit() / math.sqrt(self._areal_scale())
            return math.hypot(a, d) * factor, math.hypot(b, e) * factor
        cx, cy = self.width / 2, self.height / 2
        (lon, lat), (lon_x, lat_x), (lon_y, lat_y) = self.pixels_to_wgs84(
            [(cx, cy), (cx + 1, cy), (cx, cy + 1)]
        )
        return GEOD.inv(lon, lat, lon_x, lat_x)[2], GEOD.inv(lon, lat, lon_y, lat_y)[2]

    def ground_resolution_m(self) -> float:
        """Bodenauflösung für die Arbeitsgröße der Modelle: geometrisches Mittel der Pixelkanten."""
        along_row, along_column = self.pixel_edges_m()
        return math.sqrt(along_row * along_column)

    def image_area_m2(self) -> float:
        """Bodenfläche des ganzen Bildes in Quadratmetern."""
        if self.projected:
            a, b, _c, d, e, _f = self.transform
            pixel = abs(a * e - b * d) * self._unit() ** 2 / self._areal_scale()
            return pixel * self.width * self.height
        ring = self.footprint()
        area, _ = GEOD.polygon_area_perimeter([p[0] for p in ring], [p[1] for p in ring])
        return abs(area)

    def pixel_area_m2(self) -> float:
        """Mittlere Bodenfläche eines Pixels in Quadratmetern."""
        return self.image_area_m2() / (self.width * self.height)

    def check(self) -> None:
        """Rechnet Mitte, Umriss, Fläche und Auflösung probeweise und prüft die Werte."""
        try:
            points = [*self.footprint(), self.center_wgs84()]
            values = [self.image_area_m2(), self.ground_resolution_m()]
        except (CRSError, ProjError, ArithmeticError, ValueError):
            raise GeoreferenceError("rechnung") from None
        for lon, lat in points:
            if not (math.isfinite(lon) and math.isfinite(lat)):
                raise GeoreferenceError("ort")
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise GeoreferenceError("ort")
        if not all(math.isfinite(v) and v > 0 for v in values):
            raise GeoreferenceError("flaeche")

    def as_json(self) -> dict[str, Any]:
        lon, lat = self.pixels_to_wgs84([(self.width / 2, self.height / 2)])[0]
        return {
            "epsg": self.epsg,
            "projected": self.projected,
            "transform": list(self.transform),
            "bodenaufloesung_m": round(self.ground_resolution_m(), 6),
            "mitte": [lon, lat],
        }


def _number(tags: dict[str, Any], name: str) -> int | None:
    value = tags.get(name)
    if value is None:
        return None
    raw = getattr(value, "value", value)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _code(tags: dict[str, Any], name: str) -> int | None:
    """EPSG-Code einer Geo-Kennung oder None, wenn sie fehlt oder benutzerdefiniert ist."""
    number = _number(tags, name)
    return number if number is not None and 1024 <= number < USER_DEFINED else None


def _epsg(tags: dict[str, Any]) -> tuple[int, bool]:
    """Bezugssystem nach dem Modelltyp des GeoTIFF. Unvollständige Angaben gelten als Fehler."""
    model = _number(tags, "GTModelTypeGeoKey")
    projected = _code(tags, "ProjectedCSTypeGeoKey")
    geographic = _code(tags, "GeographicTypeGeoKey")
    if model == MODEL_PROJECTED or (model is None and "ProjectedCSTypeGeoKey" in tags):
        if projected is None:
            raise GeoreferenceError("projektion")
        epsg, is_projected = projected, True
    elif model == MODEL_GEOGRAPHIC or (model is None and geographic is not None):
        if geographic is None:
            raise GeoreferenceError("bezugssystem")
        epsg, is_projected = geographic, False
    else:
        raise GeoreferenceError("modelltyp")
    try:
        crs = _crs(epsg)
    except CRSError:
        raise GeoreferenceError("epsg") from None
    if crs.is_projected != is_projected or not (crs.is_projected or crs.is_geographic):
        raise GeoreferenceError("modelltyp")
    return epsg, is_projected


def read_geoinfo(path: Path) -> GeoInfo | None:
    """Georeferenz eines TIFF oder None, wenn das Bild keine trägt.

    Trägt das Bild Geo-Kennungen und eine Transformation, die sich nicht auswerten lassen,
    etwa einen unbekannten EPSG-Code oder eine benutzerdefinierte Projektion, wird es mit
    `GeoreferenceError` abgelehnt.
    """
    with tifffile.TiffFile(path) as tif:
        page = tif.pages.first
        tags = page.geotiff_tags or {}
        width, height = int(page.imagewidth), int(page.imagelength)
    if not tags or not any(name.endswith("GeoKey") for name in tags):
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
    epsg, projected = _epsg(tags)
    values = tuple(float(v) for v in transform)
    a, b, _c, d, e, _f = values
    if not all(math.isfinite(v) for v in values) or a * e - b * d == 0:
        raise GeoreferenceError("transformation")
    info = GeoInfo(
        epsg=epsg,
        transform=values,  # type: ignore[arg-type]
        width=width,
        height=height,
        projected=projected,
    )
    info.check()
    return info


def read_rgb(path: Path) -> np.ndarray:
    """Bilddaten als RGB mit 8 Bit, nach Farbmodell und Anordnung der Kanäle der ersten Seite.

    Mehrkanalige Bilder liefern die ersten drei Kanäle, Graustufen und Paletten werden zu RGB.
    """
    with tifffile.TiffFile(path) as tif:
        page = tif.pages.first
        data = page.asarray()
        samples = int(page.samplesperpixel)
        separate = page.planarconfig == tifffile.PLANARCONFIG.SEPARATE
        photometric = page.photometric
        colormap = page.colormap
    if samples > 1 and separate:
        data = np.moveaxis(data, -3, -1)
    return _rgb8(data, photometric, colormap)


def _rgb8(data: np.ndarray, photometric: Any, colormap: Any) -> np.ndarray:
    """Kanäle in verschachtelter Anordnung als RGB mit 8 Bit.

    Werte mit mehr als 8 Bit und Gleitkommazahlen werden zwischen dem 1. und 99. Perzentil
    auf 0 bis 255 gestreckt.
    """
    if photometric == tifffile.PHOTOMETRIC.PALETTE and colormap is not None:
        table = np.asarray(colormap)
        shift = 8 if table.max() > 255 else 0
        data = np.moveaxis((table >> shift).astype(np.uint8)[:, data], 0, -1)
    elif (
        photometric == tifffile.PHOTOMETRIC.SEPARATED
        and data.dtype == np.uint8
        and data.ndim == 3
        and data.shape[-1] >= 4
    ):
        # Umrechnung wie im Bildlader des Workers, damit Vorschau und Analyse gleich sind.
        cmyk = Image.fromarray(np.ascontiguousarray(data[..., :4]), "CMYK")
        data = np.asarray(cmyk.convert("RGB"))
    elif data.ndim == 3 and data.shape[-1] < 3:
        data = data[..., 0]
    if data.ndim == 2:
        if photometric == tifffile.PHOTOMETRIC.MINISWHITE:
            data = np.iinfo(data.dtype).max - data if data.dtype.kind in "ui" else -data
        data = np.stack([data] * 3, axis=-1)
    if data.ndim != 3:
        raise ValueError("Bildform wird nicht unterstützt")
    data = data[..., :3]
    if data.dtype != np.uint8:
        values = data.astype(np.float32)
        low, high = np.percentile(values, [1, 99])
        scale = max(float(high - low), 1e-6)
        data = np.clip((values - low) / scale * 255, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(data)


_PHOTOMETRIC = {
    tifffile.PHOTOMETRIC.RGB: "rgb",
    tifffile.PHOTOMETRIC.MINISBLACK: "minisblack",
    tifffile.PHOTOMETRIC.MINISWHITE: "miniswhite",
    tifffile.PHOTOMETRIC.SEPARATED: "separated",
    # JPEG in YCbCr liefert tifffile schon als RGB.
    tifffile.PHOTOMETRIC.YCBCR: "rgb",
}


def sanitize_tiff(path: Path) -> None:
    """Schreibt das TIFF neu, nur mit Bilddaten und Geo-Kennungen.

    Die Kanäle stehen danach immer verschachtelt, Farbmodell und Zusatzkanäle bleiben. Getrennt
    gespeicherte Kanäle behalten so ihre Farben für jeden Leser. Bilder mit mehr als 8 Bit je
    Kanal oder mit Gleitkommazahlen werden zu RGB mit 8 Bit wie in `read_rgb`.
    """
    with tifffile.TiffFile(path) as tif:
        page = tif.pages.first
        data = page.asarray()
        photometric = tifffile.PHOTOMETRIC(page.photometric)
        if photometric not in _PHOTOMETRIC and photometric != tifffile.PHOTOMETRIC.PALETTE:
            raise ValueError("Farbmodell wird nicht unterstützt")
        samples = int(page.samplesperpixel)
        if samples > 1 and page.planarconfig == tifffile.PLANARCONFIG.SEPARATE:
            data = np.moveaxis(data, -3, -1)
        if data.ndim != (3 if samples > 1 else 2):
            raise ValueError("Bildform wird nicht unterstützt")
        extratags = []
        for code in GEO_TAGS:
            tag = page.tags.get(code)
            if tag is not None:
                extratags.append((code, int(tag.dtype), tag.count, tag.value, True))
        options: dict[str, Any] = {}
        if data.dtype != np.uint8:
            # Der Worker liest Bilder mit 8 Bit je Kanal. Mehr Bit und Gleitkommazahlen werden
            # deshalb hier so umgerechnet wie für die Vorschau, beide sehen dieselben Werte.
            data = _rgb8(data, photometric, page.colormap)
            samples = 3
            options = {"photometric": "rgb"}
        elif photometric == tifffile.PHOTOMETRIC.PALETTE:
            options = {"photometric": "palette", "colormap": page.colormap}
        else:
            options = {"photometric": _PHOTOMETRIC[photometric]}
        if page.extrasamples and samples == int(page.samplesperpixel):
            options["extrasamples"] = page.extrasamples
    tile = (256, 256) if min(data.shape[0], data.shape[1]) >= 256 else None
    tifffile.imwrite(
        path,
        np.ascontiguousarray(data),
        planarconfig="contig" if samples > 1 else None,
        compression="zlib",
        tile=tile,
        extratags=extratags,
        metadata=None,
        **options,
    )
