"""Geodaten für den Lebensraumkontext: Landbedeckung und Schutzgebiete.

Abstände und Flächen rechnet das Paket in der UTM-Zone des Ortes.
"""

from __future__ import annotations

from pyproj import Transformer


def utm_epsg(lon: float, lat: float) -> int:
    """EPSG-Code der UTM-Zone in WGS84 für einen Ort."""
    zone = min(int((lon + 180) // 6) + 1, 60)
    return (32600 if lat >= 0 else 32700) + zone


def to_utm(lon: float, lat: float) -> Transformer:
    return Transformer.from_crs(4326, utm_epsg(lon, lat), always_xy=True)
