"""Bodenauflösung und Kronenflächen georeferenzierter Fotos aus der Georeferenz

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-07
"""

import math
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from pyproj import CRS, Geod, Proj, Transformer

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GEOD = Geod(ellps="WGS84")
SCALE_TOLERANCE = 0.01


def measure(geo: dict[str, Any], width: int, height: int) -> tuple[float, float] | None:
    """Bodenauflösung und Bodenfläche eines Pixels nach der Rechnung dieser Version.

    Die Rechnung steht hier für sich, damit die Migration auch nach späteren Änderungen am
    Code dasselbe ergibt. Sie entspricht `feldblick.photos.geotiff.GeoInfo` in 0.1.1.
    """
    epsg = int(geo["epsg"])
    a, b, c, d, e, f = (float(v) for v in geo["transform"])
    crs = CRS.from_epsg(epsg)
    projected = bool(geo.get("projected", crs.is_projected))
    to_wgs84 = Transformer.from_crs(epsg, 4326, always_xy=True)

    def wgs84(col: float, row: float) -> tuple[float, float]:
        lon, lat = to_wgs84.transform(a * col + b * row + c, d * col + e * row + f, errcheck=True)
        return float(lon), float(lat)

    cx, cy = width / 2, height / 2
    if projected:
        unit = float(crs.axis_info[0].unit_conversion_factor)
        lon, lat = wgs84(cx, cy)
        scale = float(Proj(crs).get_factors(lon, lat, errcheck=True).areal_scale)
        scale = scale if abs(scale - 1) > SCALE_TOLERANCE else 1.0
        resolution = math.sqrt(math.hypot(a, d) * math.hypot(b, e)) * unit / math.sqrt(scale)
        pixel = abs(a * e - b * d) * unit**2 / scale
    else:
        (lon, lat), (lon_x, lat_x), (lon_y, lat_y) = (
            wgs84(cx, cy),
            wgs84(cx + 1, cy),
            wgs84(cx, cy + 1),
        )
        resolution = math.sqrt(
            GEOD.inv(lon, lat, lon_x, lat_x)[2] * GEOD.inv(lon, lat, lon_y, lat_y)[2]
        )
        ring = [wgs84(0, 0), wgs84(width, 0), wgs84(width, height), wgs84(0, height)]
        ring.append(ring[0])
        area, _ = GEOD.polygon_area_perimeter([p[0] for p in ring], [p[1] for p in ring])
        pixel = abs(area) / (width * height)
    if not all(math.isfinite(v) and v > 0 for v in (resolution, pixel)):
        return None
    return resolution, pixel


_SELECT = (
    "SELECT id, geo, width, height FROM photo"
    " WHERE (geo -> 'epsg') IS NOT NULL AND (geo -> 'transform') IS NOT NULL"
    " AND width > 0 AND height > 0"
)
_FIRST = _SELECT + " ORDER BY id LIMIT :batch"
_NEXT = _SELECT + " AND id > :after ORDER BY id LIMIT :batch"


def recompute(bind: sa.engine.Connection, batch: int = 500) -> int:
    """Rechnet gespeicherte Bodenauflösung, Genauigkeit des Orts und Kronenflächen neu.

    Liest die Fotos in Stapeln nach Kennung. Ein zweiter Lauf ergibt dieselben Werte.
    """
    changed = 0
    after: Any = None
    while True:
        if after is None:
            rows = bind.execute(sa.text(_FIRST), {"batch": batch}).all()
        else:
            rows = bind.execute(sa.text(_NEXT), {"batch": batch, "after": after}).all()
        if not rows:
            return changed
        after = rows[-1][0]
        changed += _recompute_rows(bind, rows)


def _recompute_rows(bind: sa.engine.Connection, rows: Sequence[Any]) -> int:
    changed = 0
    for photo_id, geo, width, height in rows:
        try:
            values = measure(dict(geo), int(width), int(height))
        except Exception:
            values = None
        if values is None:
            continue
        resolution, pixel = values
        bind.execute(
            sa.text(
                "UPDATE photo SET geo = jsonb_set(geo, '{bodenaufloesung_m}', to_jsonb(CAST(:aufloesung AS double precision))),"
                " location_accuracy_m = CASE WHEN location_source = 'GEOTIFF'"
                " THEN CAST(:genauigkeit AS double precision) ELSE location_accuracy_m END WHERE id = :id"
            ),
            {
                "aufloesung": round(resolution, 6),
                "genauigkeit": round(resolution, 3),
                "id": photo_id,
            },
        )
        bind.execute(
            sa.text(
                "UPDATE detection SET area_m2 = round(CAST(pi() / 4"
                " * ((bbox->>2)::float - (bbox->>0)::float)"
                " * ((bbox->>3)::float - (bbox->>1)::float) * CAST(:pixel AS double precision) AS numeric), 3)"
                " WHERE photo_id = :id AND kind = 'CROWN'"
            ),
            {"pixel": pixel, "id": photo_id},
        )
        changed += 1
    return changed


def upgrade() -> None:
    # Frühere Versionen rechneten Flächen aus der quadrierten mittleren Pixelkante und bei
    # geografischen Rastern mit dem Kosinus der Breite auch in Nord-Süd-Richtung.
    recompute(op.get_bind())


def downgrade() -> None:
    # Die neu gerechneten Werte bleiben. Die vorige Version rechnet Flächen und Dichte beim
    # Lesen ohnehin aus der Transformation.
    pass
