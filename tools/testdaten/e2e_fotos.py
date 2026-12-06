"""Erzeugt die Testfotos der End-to-End-Tests in web/e2e/daten.

Die Bilder sind synthetisch (grüner Grund mit farbigen Flecken) und stehen unter CC0. Alle
bis auf `ohne-ort.jpg` und die Aufnahmen des Feldmodus tragen einen Ort im EXIF. Für den
Hauptweg kommen eine Nahaufnahme mit einem Köderort, eine Draufsicht mit Neigung der Kamera,
ein Luftbild als GeoTIFF und ein ZIP mit zwei weiteren Draufsichten dazu. Aufruf aus dem
Wurzelverzeichnis:

    uv run python tools/testdaten/e2e_fotos.py
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image, ImageDraw, ImageFilter
from pyproj import Transformer

ZIEL = Path(__file__).resolve().parents[2] / "web" / "e2e" / "daten"
GEBIET = [[12.3700, 51.3400], [12.3730, 51.3400], [12.3730, 51.3420], [12.3700, 51.3420]]
FOTOS = {
    "wiese-1.jpg": ((51.3405, 12.3708), 11),
    "wiese-2.jpg": ((51.3413, 12.3721), 12),
    "ohne-ort.jpg": (None, 13),
    "fall-1.jpg": ((51.3408, 12.3712), 21),
    "fall-2.jpg": ((51.3410, 12.3716), 22),
    "fall-3.jpg": ((51.3415, 12.3704), 23),
    # Aufnahmen des Feldmodus ohne eigenen Ort, der Ort kommt aus der Ortung des Geräts.
    "feld-1.jpg": (None, 51),
    "feld-2.jpg": (None, 52),
}
FARBEN = [(240, 220, 60), (250, 250, 245), (150, 90, 190), (230, 120, 40)]

# Köderort des Hauptwegs in der Mitte einer Probefläche und außerhalb des Luftbilds, damit
# keine Ecke des Rasters und keine Krone zufällig dieselben Ziffern trägt. Er darf außerhalb
# der Fachtabellen nur verallgemeinert erscheinen.
KOEDER_ORT = (51.3410237, 12.3709551)
HAUPTWEG = {
    "hauptweg-nah.jpg": (KOEDER_ORT, 31, None),
    "hauptweg-drauf.jpg": ((51.3409, 12.3718), 32, -90.0),
}
IM_ZIP = {"zip-1.jpg": ((51.3404, 12.3707), 33), "zip-2.jpg": ((51.3416, 12.3724), 34)}


def wiese(saat: int, breite: int = 960, hoehe: int = 720) -> Image.Image:
    rng = np.random.default_rng(saat)
    grund = rng.normal(0, 1, (hoehe // 8, breite // 8, 3))
    gruen = np.clip(np.array([70, 120, 50]) + grund * np.array([18, 26, 14]), 0, 255)
    bild = Image.fromarray(gruen.astype(np.uint8), "RGB").resize(
        (breite, hoehe), Image.Resampling.BICUBIC
    )
    zeichnen = ImageDraw.Draw(bild)
    for _ in range(140):
        x, y = rng.integers(0, breite), rng.integers(0, hoehe)
        r = int(rng.integers(4, 12))
        farbe = FARBEN[int(rng.integers(0, len(FARBEN)))]
        zeichnen.ellipse((x - r, y - r, x + r, y + r), fill=farbe)
    return bild.filter(ImageFilter.GaussianBlur(0.8))


def dms(wert: float) -> tuple[float, float, float]:
    grad = int(wert)
    minuten = int((wert - grad) * 60)
    return (float(grad), float(minuten), round(((wert - grad) * 60 - minuten) * 60, 4))


def jpeg(ort: tuple[float, float] | None, saat: int, neigung: float | None = None) -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "Feldkamera"
    exif[0x0110] = "Modell 1"
    exif[0x8769] = {0x9003: "2026:06:14 10:15:00", 0x920A: 4.25}
    if ort is not None:
        exif[0x8825] = {1: "N", 2: dms(ort[0]), 3: "E", 4: dms(ort[1]), 5: b"\x00", 6: 120.0}
    xmp = b""
    if neigung is not None:
        xmp = (
            '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description '
            f'drone-dji:GimbalPitchDegree="{neigung:+.1f}" drone-dji:RelativeAltitude="+1.80"/>'
            "</rdf:RDF></x:xmpmeta>"
        ).encode()
    puffer = io.BytesIO()
    wiese(saat).save(puffer, "JPEG", exif=exif.tobytes(), xmp=xmp, quality=82)
    return puffer.getvalue()


def luftbild(pfad: Path) -> None:
    """Luftbild mit 10 cm Bodenauflösung in ETRS89 UTM 32N über dem Testgebiet, mit Kronen."""
    rng = np.random.default_rng(41)
    breite, hoehe = 600, 400
    grund = rng.normal(0, 1, (hoehe // 8, breite // 8, 3))
    farbe = np.clip(np.array([96, 118, 70]) + grund * np.array([14, 18, 12]), 0, 255)
    bild = Image.fromarray(farbe.astype(np.uint8), "RGB").resize((breite, hoehe))
    zeichnen = ImageDraw.Draw(bild)
    for _ in range(9):
        x, y = int(rng.integers(40, breite - 40)), int(rng.integers(40, hoehe - 40))
        r = int(rng.integers(18, 34))
        zeichnen.ellipse((x - r, y - r, x + r, y + r), fill=(34, 70, 30))
        zeichnen.ellipse((x - r // 2, y - r // 2, x, y), fill=(52, 96, 40))
    nach_utm = Transformer.from_crs("EPSG:4326", "EPSG:25832", always_xy=True)
    ost, nord = nach_utm.transform(12.3706, 51.3414)
    geokeys = [1, 1, 0, 4, 1024, 0, 1, 1, 1025, 0, 1, 1, 3072, 0, 1, 25832, 3076, 0, 1, 9001]
    tifffile.imwrite(
        pfad,
        np.asarray(bild.filter(ImageFilter.GaussianBlur(1.2))),
        photometric="rgb",
        extratags=[
            (33550, 12, 3, (0.1, 0.1, 0.0), True),
            (33922, 12, 6, (0.0, 0.0, 0.0, round(ost, 2), round(nord, 2), 0.0), True),
            (34735, 3, len(geokeys), tuple(geokeys), True),
        ],
    )


def main() -> None:
    ZIEL.mkdir(parents=True, exist_ok=True)
    for name, (ort, saat) in FOTOS.items():
        (ZIEL / name).write_bytes(jpeg(ort, saat))
    for name, (ort, saat, neigung) in HAUPTWEG.items():
        (ZIEL / name).write_bytes(jpeg(ort, saat, neigung))
    luftbild(ZIEL / "hauptweg-luftbild.tif")
    with zipfile.ZipFile(ZIEL / "hauptweg.zip", "w", zipfile.ZIP_DEFLATED) as archiv:
        for name, (ort, saat) in IM_ZIP.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 6, 14, 10, 15, 0))
            archiv.writestr(info, jpeg(ort, saat, -90.0))
    gebiet = {
        "type": "Feature",
        "properties": {"name": "Testgebiet"},
        "geometry": {"type": "Polygon", "coordinates": [[*GEBIET, GEBIET[0]]]},
    }
    (ZIEL / "gebiet.geojson").write_text(json.dumps(gebiet, indent=2) + "\n", encoding="utf-8")
    (ZIEL / "LIZENZ.md").write_text(
        "# Testdaten\n\nDie Fotos und das Gebiet sind mit `tools/testdaten/e2e_fotos.py` erzeugt "
        "und stehen unter CC0 1.0.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
