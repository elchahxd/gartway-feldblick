"""Synthetische Geodaten für den Entwicklungsbetrieb.

`Landbedeckung` beantwortet Bereichsabfragen auf eine Kachel im Format von ESA WorldCover,
die nur einen kleinen Ausschnitt um die Testfotos abdeckt. Die Klassen sind erfunden und
geometrisch einfach (Grünland, Acker, ein Auwaldstreifen am Fluss, eine Ortslage), damit
Karte, Kontext und Lebensraumabgleich etwas zu zeigen haben. `Schutzgebiete` beantwortet
GetFeature-Anfragen wie der WFS des BfN mit zwei Beispielgebieten, deren Namen sie als
Attrappe ausweisen. Keine dieser Angaben beschreibt die wirkliche Landschaft.

Dieselben Formen liegen ein zweites Mal um das Beispiel der Bildschirmfotos, das gegenüber den
Testfotos um `VERSATZ` in offene Ackerlandschaft verschoben ist, siehe
`tools/testdaten/bildschirmfotos.py`.
"""

from __future__ import annotations

import io
import re
from typing import Any

import httpx
import numpy as np
import tifffile

PIXEL = 1 / 12000
WEST, NORTH = 12.33, 51.37
# Breite und Länge, um die das Beispiel der Bildschirmfotos verschoben ist
VERSATZ = (0.7009, -0.931)
# Ursprung des Ausschnitts je WorldCover-Kachel, die zweite enthält das Beispiel
URSPRUNG = {
    "N51E012": (WEST, NORTH),
    "N51E009": (round(WEST + VERSATZ[1], 4), round(NORTH + VERSATZ[0], 4)),
}
KACHEL = 256
BREITE = 1024


def _klassen() -> np.ndarray:
    """Erfundene Landbedeckung mit festen Formen, gleich bei jedem Start."""
    zeilen, spalten = np.mgrid[0:BREITE, 0:BREITE]
    werte = np.full((BREITE, BREITE), 30, np.uint8)
    werte[:, 520:] = 40
    werte[(spalten > 640) & (zeilen < 260)] = 30
    fluss = 450 + 40 * np.sin(zeilen / 90.0)
    werte[np.abs(spalten - fluss) < 30] = 10
    werte[np.abs(spalten - fluss) < 6] = 80
    werte[(zeilen > 760) & (spalten > 700)] = 50
    werte[(zeilen > 820) & (spalten < 180)] = 90
    return werte


def landbedeckung_tif(west: float = WEST, north: float = NORTH) -> bytes:
    geokeys = (1, 1, 0, 3, 1024, 0, 1, 2, 1025, 0, 1, 1, 2048, 0, 1, 4326)
    puffer = io.BytesIO()
    tifffile.imwrite(
        puffer,
        _klassen(),
        tile=(KACHEL, KACHEL),
        compression="zlib",
        extratags=[
            (33550, "d", 3, (PIXEL, PIXEL, 0.0), True),
            (33922, "d", 6, (0.0, 0.0, 0.0, west, north, 0.0), True),
            (34735, "H", len(geokeys), geokeys, True),
        ],
    )
    return puffer.getvalue()


class Landbedeckung:
    """Liefert je WorldCover-Datei den kleinen Ausschnitt ihres Ursprungs, sonst den ersten."""

    def __init__(self) -> None:
        self.inhalte = {name: landbedeckung_tif(*ort) for name, ort in URSPRUNG.items()}

    def antwort(self, request: httpx.Request) -> httpx.Response:
        name = re.search(r"[NS]\d{2}[EW]\d{3}", request.url.path)
        inhalt = self.inhalte.get(name[0] if name else "", self.inhalte["N51E012"])
        treffer = re.fullmatch(r"bytes=(\d+)-(\d+)", request.headers.get("range", ""))
        if treffer is None:
            return httpx.Response(200, content=inhalt)
        start = int(treffer[1])
        ende = min(int(treffer[2]), len(inhalt) - 1)
        return httpx.Response(
            206,
            content=inhalt[start : ende + 1],
            headers={"content-range": f"bytes {start}-{ende}/{len(inhalt)}"},
        )


def _rechteck(west: float, sued: float, ost: float, nord: float) -> list[list[float]]:
    return [[west, sued], [ost, sued], [ost, nord], [west, nord], [west, sued]]


def _verschoben(ring: list[list[float]]) -> list[list[float]]:
    return [[round(x + VERSATZ[1], 6), round(y + VERSATZ[0], 6)] for x, y in ring]


def _gebiet(kennung: str, name: str, ring: list[list[float]]) -> dict[str, Any]:
    return {
        "type": "Feature",
        "id": kennung,
        "geometry": {"type": "Polygon", "coordinates": [ring]},
        "properties": {"NAME": name, "CDDA_CODE": kennung},
    }


AUENWIESE = _rechteck(12.3665, 51.3395, 12.3745, 51.3445)
FLUSSAUE = _rechteck(12.3500, 51.3300, 12.3620, 51.3480)
GEBIETE: dict[str, list[dict[str, Any]]] = {
    "bfn_sch_Schutzgebiet:Fauna_Flora_Habitat_Gebiete": [
        _gebiet("ATTRAPPE-FFH-1", "Beispielgebiet Auenwiese (Attrappe)", AUENWIESE),
        _gebiet("ATTRAPPE-FFH-2", "Beispielgebiet Feldflur (Attrappe)", _verschoben(AUENWIESE)),
    ],
    "bfn_sch_Schutzgebiet:Naturschutzgebiete": [
        _gebiet("ATTRAPPE-NSG-1", "Beispielgebiet Flussaue (Attrappe)", FLUSSAUE),
        _gebiet("ATTRAPPE-NSG-2", "Beispielgebiet Bachaue (Attrappe)", _verschoben(FLUSSAUE)),
    ],
}


class Schutzgebiete:
    """Beantwortet GetFeature je Ebene mit den Beispielgebieten."""

    def antwort(self, request: httpx.Request) -> httpx.Response:
        werte = dict(request.url.params)
        objekte = GEBIETE.get(werte.get("TYPENAMES", ""), [])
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
