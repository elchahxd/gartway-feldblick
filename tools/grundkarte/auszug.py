"""Auszug der Grundkarte basemap.de als PMTiles-Archiv für Entwicklung und Bildschirmfotos.

    uv run python tools/grundkarte/auszug.py [--mitte 52.0420,11.4400] [--ziel web/public/karten]

Der Entwicklungsbetrieb schickt keine Anfrage ins Netz. Damit Karten dort trotzdem eine echte
Grundkarte zeigen, lädt dieses Werkzeug einmalig die Vektorkacheln von basemap.de rund um die
angegebenen Orte, ohne Angabe um das Beispiel der Bildschirmfotos, und legt sie als
`grundkarte.pmtiles` mit der Stildatei `grundkarte.json` ab.
Der Stil ist der graue Stil von basemap.de ohne Beschriftungen und Symbole, so braucht er weder
Schriften noch Symbolgrafiken vom Server. Rund um jeden Ort liegen alle Zoomstufen bis 15, in
den mittleren Stufen nur die Kachel des Ortes.

Kacheln und Stil stehen unter CC BY 4.0, Namensnennung © basemap.de / BKG mit Datum der
Kacheln. Beide Dateien sind von git ausgenommen und entstehen bei Bedarf neu.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import math
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx

STIL = "https://sgx.geodatenzentrum.de/gdz_basemapde_vektor/styles/bm_web_gry.json"
TILEJSON = (
    "https://sgx.geodatenzentrum.de/gdz_basemapde_vektor/tiles/v2/bm_web_de_3857/"
    "bm_web_de_3857.json"
)
WURZEL = Path(__file__).resolve().parents[2]
# Umkreis in Kacheln je Zoomstufe. 0 heißt nur die Kachel des Ortes.
UMKREIS = {z: 0 for z in range(0, 5)} | {z: 1 for z in range(5, 11)}
UMKREIS |= {11: 0, 12: 0, 13: 1, 14: 1, 15: 1}
QUELLE = "grundkarte"


def kachel(lat: float, lon: float, z: int) -> tuple[int, int]:
    n = 2**z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


# --- PMTiles Version 3 ------------------------------------------------------------------------


def kachel_id(z: int, x: int, y: int) -> int:
    """Position auf der Hilbertkurve über alle Zoomstufen, wie im PMTiles-Format."""
    vorher = sum(4**i for i in range(z))
    n = 2**z
    d = 0
    s = n // 2
    while s > 0:
        rx = 1 if x & s else 0
        ry = 1 if y & s else 0
        d += s * s * ((3 * rx) ^ ry)
        if ry == 0:
            if rx == 1:
                x = s - 1 - (x & (s - 1))
                y = s - 1 - (y & (s - 1))
            x, y = y, x
        s //= 2
    return vorher + d


def _varint(wert: int, ziel: io.BytesIO) -> None:
    while True:
        teil = wert & 0x7F
        wert >>= 7
        if wert:
            ziel.write(bytes([teil | 0x80]))
        else:
            ziel.write(bytes([teil]))
            return


@dataclass(frozen=True)
class Eintrag:
    kachel_id: int
    versatz: int
    laenge: int


def _verzeichnis(eintraege: list[Eintrag]) -> bytes:
    puffer = io.BytesIO()
    _varint(len(eintraege), puffer)
    letzte = 0
    for e in eintraege:
        _varint(e.kachel_id - letzte, puffer)
        letzte = e.kachel_id
    for _ in eintraege:
        _varint(1, puffer)
    for e in eintraege:
        _varint(e.laenge, puffer)
    for i, e in enumerate(eintraege):
        vorige = eintraege[i - 1] if i else None
        anschluss = vorige is not None and e.versatz == vorige.versatz + vorige.laenge
        _varint(0 if anschluss else e.versatz + 1, puffer)
    return gzip.compress(puffer.getvalue(), mtime=0)


def pmtiles(
    kacheln: dict[tuple[int, int, int], bytes],
    metadaten: dict[str, object],
    grenzen: tuple[float, float, float, float],
    mitte: tuple[float, float, int],
) -> bytes:
    """Ein Archiv mit gzip-komprimierten Vektorkacheln und einem einzigen Verzeichnis."""
    geordnet = sorted((kachel_id(z, x, y), daten) for (z, x, y), daten in kacheln.items())
    eintraege: list[Eintrag] = []
    inhalt = io.BytesIO()
    for kid, daten in geordnet:
        eintraege.append(Eintrag(kid, inhalt.tell(), len(daten)))
        inhalt.write(daten)
    verzeichnis = _verzeichnis(eintraege)
    meta = gzip.compress(json.dumps(metadaten, ensure_ascii=False).encode(), mtime=0)
    kopf_laenge = 127
    zooms = [z for z, _, _ in kacheln]
    kopf = b"PMTiles" + bytes([3])
    kopf += struct.pack(
        "<QQQQQQQQQQQ",
        kopf_laenge,
        len(verzeichnis),
        kopf_laenge + len(verzeichnis),
        len(meta),
        kopf_laenge + len(verzeichnis) + len(meta),
        0,
        kopf_laenge + len(verzeichnis) + len(meta),
        inhalt.tell(),
        len(eintraege),
        len(eintraege),
        len(eintraege),
    )
    # Geordnet, Verzeichnis und Kacheln mit gzip, Vektorkacheln
    kopf += bytes([1, 2, 2, 1, min(zooms), max(zooms)])
    links, unten, rechts, oben = grenzen
    kopf += struct.pack(
        "<iiii", round(links * 1e7), round(unten * 1e7), round(rechts * 1e7), round(oben * 1e7)
    )
    kopf += struct.pack("<Bii", mitte[2], round(mitte[1] * 1e7), round(mitte[0] * 1e7))
    assert len(kopf) == kopf_laenge
    return kopf + verzeichnis + meta + inhalt.getvalue()


# --- Stil ---------------------------------------------------------------------------------------


def stil(vorlage: dict[str, object], namensnennung: str) -> dict[str, object]:
    """Grauer Stil von basemap.de ohne Beschriftungen, Symbole und Muster."""
    ebenen = []
    for ebene in vorlage["layers"]:  # type: ignore[union-attr]
        art = ebene.get("type")
        farbe = ebene.get("paint", {})
        if art not in {"background", "fill", "line"}:
            continue
        if "fill-pattern" in farbe or "line-pattern" in farbe:
            continue
        if art != "background":
            ebene = {**ebene, "source": QUELLE}
        ebenen.append(ebene)
    return {
        "version": 8,
        "name": "Grundkarte basemap.de grau, Auszug ohne Beschriftung",
        "metadata": {
            "beschreibung": (
                "Auszug aus basemap.de Web Vektor für Entwicklung und Bildschirmfotos. "
                "Erzeugt mit tools/grundkarte/auszug.py."
            )
        },
        "sources": {
            QUELLE: {
                "type": "vector",
                "url": "pmtiles:///karten/grundkarte.pmtiles",
                "attribution": namensnennung,
            }
        },
        "layers": ebenen,
    }


def main() -> int:
    teiler = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    teiler.add_argument("--mitte", action="append", help="Breite,Länge eines Ortes")
    teiler.add_argument("--ziel", default=str(WURZEL / "web" / "public" / "karten"))
    args = teiler.parse_args()
    orte = [tuple(float(w) for w in m.split(",")) for m in (args.mitte or ["52.0420,11.4400"])]
    ziel = Path(args.ziel)
    ziel.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=60.0, follow_redirects=True) as http:
        tilejson = http.get(TILEJSON).raise_for_status().json()
        vorlage = http.get(STIL).raise_for_status().json()
        adresse = tilejson["tiles"][0]
        stand = tilejson.get("description", "").rsplit("erstellt am ", 1)[-1].rstrip(")")
        namensnennung = f"© basemap.de / BKG {stand}, CC BY 4.0"
        gewuenscht: set[tuple[int, int, int]] = set()
        for lat, lon in orte:
            for z, r in UMKREIS.items():
                x, y = kachel(lat, lon, z)
                n = 2**z
                for dx in range(-r, r + 1):
                    for dy in range(-r, r + 1):
                        if 0 <= x + dx < n and 0 <= y + dy < n:
                            gewuenscht.add((z, x + dx, y + dy))
        kacheln: dict[tuple[int, int, int], bytes] = {}
        for nummer, (z, x, y) in enumerate(sorted(gewuenscht), start=1):
            antwort = http.get(adresse.format(z=z, x=x, y=y))
            if antwort.status_code == 404:
                continue
            antwort.raise_for_status()
            kacheln[(z, x, y)] = gzip.compress(antwort.content, mtime=0)
            if nummer % 20 == 0:
                print(f"{nummer} von {len(gewuenscht)} Kacheln", file=sys.stderr)

    breiten = [o[0] for o in orte]
    laengen = [o[1] for o in orte]
    metadaten = {
        "name": "Grundkarte basemap.de, Auszug",
        "attribution": namensnennung,
        "description": tilejson.get("description", ""),
        "vector_layers": tilejson.get("vector_layers", []),
    }
    archiv = pmtiles(
        kacheln,
        metadaten,
        (min(laengen) - 1.5, min(breiten) - 1.0, max(laengen) + 1.5, max(breiten) + 1.0),
        (breiten[0], laengen[0], 14),
    )
    (ziel / "grundkarte.pmtiles").write_bytes(archiv)
    (ziel / "grundkarte.json").write_text(
        json.dumps(stil(vorlage, namensnennung), ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )
    print(f"{len(kacheln)} Kacheln, {len(archiv) / 1e6:.1f} MB in {ziel / 'grundkarte.pmtiles'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
