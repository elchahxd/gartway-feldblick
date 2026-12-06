"""Kleine Landbedeckungsdatei und Attrappen für Bereichsabfragen und WFS."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import tifffile
from pyproj import Transformer

from feldblick.geo import utm_epsg

PIXEL = 1 / 12000
WEST, NORTH = 12.0, 51.6
KACHEL = 256
GROESSE = 1024
# Mitte der Kachel in Zeile 1, Spalte 0: Grünland mit Abstand zu allen Grenzen.
ORT_GRUENLAND = (NORTH - (KACHEL + KACHEL / 2) * PIXEL, WEST + (KACHEL / 2) * PIXEL)
# Auf der Grenze zwischen Grünland und Acker, an der Ecke von vier Kacheln.
ORT_GRENZE = (NORTH - 2 * KACHEL * PIXEL, WEST + 2 * KACHEL * PIXEL)
WFS_DATEI = Path(__file__).parent / "daten" / "bfn" / "getfeature-naturschutzgebiete.json"


def landbedeckung_tif() -> bytes:
    """GeoTIFF wie ESA WorldCover mit internen Kacheln, links Grünland, rechts Acker."""
    werte = np.full((GROESSE, GROESSE), 30, np.uint8)
    werte[:, GROESSE // 2 :] = 40
    werte[:64, :64] = 80
    geokeys = (1, 1, 0, 3, 1024, 0, 1, 2, 1025, 0, 1, 1, 2048, 0, 1, 4326)
    puffer = io.BytesIO()
    tifffile.imwrite(
        puffer,
        werte,
        tile=(KACHEL, KACHEL),
        compression="zlib",
        extratags=[
            (33550, "d", 3, (PIXEL, PIXEL, 0.0), True),
            (33922, "d", 6, (0.0, 0.0, 0.0, WEST, NORTH, 0.0), True),
            (34735, "H", len(geokeys), geokeys, True),
        ],
    )
    return puffer.getvalue()


class Bereichsdienst:
    """Liefert Dateien mit HTTP-Range und merkt sich jede Anfrage."""

    def __init__(self, dateien: dict[str, bytes]) -> None:
        self.dateien = dateien
        self.anfragen: list[tuple[str, int, int]] = []

    def antwort(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        inhalt = self.dateien.get(name)
        if inhalt is None:
            return httpx.Response(404)
        treffer = re.fullmatch(r"bytes=(\d+)-(\d+)", request.headers.get("range", ""))
        if treffer is None:
            return httpx.Response(200, content=inhalt)
        start, ende = int(treffer[1]), min(int(treffer[2]), len(inhalt) - 1)
        self.anfragen.append((name, start, ende - start + 1))
        return httpx.Response(
            206,
            content=inhalt[start : ende + 1],
            headers={"content-range": f"bytes {start}-{ende}/{len(inhalt)}"},
        )

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.antwort)


class WfsDienst:
    """Beantwortet GetFeature je Ebene seitenweise aus festen GeoJSON-Objekten."""

    def __init__(self, ebenen: dict[str, list[dict[str, Any]]]) -> None:
        self.ebenen = ebenen
        self.anfragen: list[dict[str, str]] = []

    def antwort(self, request: httpx.Request) -> httpx.Response:
        werte = dict(request.url.params)
        self.anfragen.append(werte)
        objekte = self.ebenen.get(werte.get("TYPENAMES", ""), [])
        start = int(werte.get("STARTINDEX", "0"))
        anzahl = int(werte.get("COUNT", "1000"))
        seite = objekte[start : start + anzahl]
        return httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": seite,
                "numberMatched": len(objekte),
                "numberReturned": len(seite),
            },
        )

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.antwort)


def wfs_objekte() -> list[dict[str, Any]]:
    return list(json.loads(WFS_DATEI.read_text("utf-8"))["features"])


def utm_rechteck(
    lat: float, lon: float, ost: tuple[float, float], nord: tuple[float, float]
) -> list[list[float]]:
    """Rechteck in Metern relativ zum Ort in dessen UTM-Zone, als Ring in WGS84."""
    epsg = utm_epsg(lon, lat)
    hin = Transformer.from_crs(4326, epsg, always_xy=True)
    zurueck = Transformer.from_crs(epsg, 4326, always_xy=True)
    x0, y0 = hin.transform(lon, lat)
    ecken = [
        (x0 + ost[0], y0 + nord[0]),
        (x0 + ost[1], y0 + nord[0]),
        (x0 + ost[1], y0 + nord[1]),
        (x0 + ost[0], y0 + nord[1]),
        (x0 + ost[0], y0 + nord[0]),
    ]
    return [list(zurueck.transform(x, y)) for x, y in ecken]


def gebiet(kennung: str, name: str, ring: list[list[float]]) -> dict[str, Any]:
    return {
        "type": "Feature",
        "id": kennung,
        "geometry": {"type": "Polygon", "coordinates": [ring]},
        "properties": {"NAME": name, "CDDA_CODE": kennung},
    }
