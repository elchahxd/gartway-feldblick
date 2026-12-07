"""Selbst erzeugte Testbilder mit bekannten Metadaten."""

from __future__ import annotations

import io
import struct
import zlib
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image

SERIENNUMMER = "SN-KOEDER-4711"
BESITZER = "Koeder Besitzerin"
FOTOGRAF = "Koeder Fotograf"


def _bild(breite: int = 640, hoehe: int = 480, saat: int = 1) -> Image.Image:
    rng = np.random.default_rng(saat)
    grund = rng.integers(0, 255, (hoehe // 16 + 1, breite // 16 + 1, 3), dtype=np.uint8)
    gross = np.kron(grund, np.ones((16, 16, 1), dtype=np.uint8))[:hoehe, :breite]
    return Image.fromarray(gross, "RGB")


def jpeg_mit_exif(
    *,
    ort: tuple[float, float] | None = (52.512345, 13.401234),
    ausrichtung: int = 1,
    breite: int = 640,
    hoehe: int = 480,
    saat: int = 1,
    versatz: str = "+02:00",
    aufnahme: str = "2026:06:14 10:15:00",
) -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "Kamerahersteller"
    exif[0x0110] = "Modell X"
    exif[0x0112] = ausrichtung
    exif[0x013B] = FOTOGRAF
    exif[0x0131] = "Bildbearbeitung 1.0"
    exif[0x8769] = {
        0x9003: aufnahme,
        0x9011: versatz,
        0x920A: 4.25,
        0xA405: 26,
        0xA430: BESITZER,
        0xA431: SERIENNUMMER,
        0xA435: SERIENNUMMER + "-OBJEKTIV",
    }
    if ort is not None:
        lat, lon = ort

        def dms(wert: float) -> tuple[float, float, float]:
            grad = int(wert)
            minuten = int((wert - grad) * 60)
            sekunden = round(((wert - grad) * 60 - minuten) * 60, 4)
            return (float(grad), float(minuten), sekunden)

        exif[0x8825] = {1: "N", 2: dms(lat), 3: "E", 4: dms(lon), 5: b"\x00", 6: 42.5}
    xmp = (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description '
        f'aux:SerialNumber="{SERIENNUMMER}" drone-dji:GimbalPitchDegree="-90.0" '
        'drone-dji:RelativeAltitude="+30.50"/></rdf:RDF></x:xmpmeta>'
    ).encode()
    puffer = io.BytesIO()
    _bild(breite, hoehe, saat).save(puffer, "JPEG", exif=exif.tobytes(), xmp=xmp, quality=90)
    return puffer.getvalue()


def png_bombe() -> bytes:
    """PNG mit 100000 mal 100000 Pixeln im Kopf und winzigem Inhalt."""

    def chunk(art: bytes, daten: bytes) -> bytes:
        return (
            struct.pack(">I", len(daten))
            + art
            + daten
            + struct.pack(">I", zlib.crc32(art + daten) & 0xFFFFFFFF)
        )

    kopf = struct.pack(">IIBBBBB", 100_000, 100_000, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", kopf)
        + chunk(b"IDAT", zlib.compress(b"\x00" * 1000))
        + chunk(b"IEND", b"")
    )


UTM_SCHLUESSEL = [1, 1, 0, 4, 1024, 0, 1, 1, 1025, 0, 1, 1, 3072, 0, 1, 25832, 3076, 0, 1, 9001]


def geotiff(
    pfad: Path,
    aufloesung: float = 0.5,
    kompression: str | None = None,
    *,
    schluessel: list[int] | None = None,
    skala: tuple[float, float] | None = None,
    ecke: tuple[float, float] = (800000.0, 5820100.0),
    transformation: tuple[float, float, float, float, float, float] | None = None,
    daten: np.ndarray | None = None,
    planar: bool = False,
) -> None:
    """GeoTIFF in UTM 32N mit bekannter Bodenauflösung, 300 mal 200 Pixel. Luftbilder aus
    offenen Quellen sind oft mit LZW komprimiert.

    `schluessel` ersetzt die Geo-Kennungen, `skala` und `ecke` Pixelgröße und linke obere Ecke,
    `transformation` (a, b, c, d, e, f) beides durch eine affine Transformation, etwa für ein
    gedrehtes Raster. `daten` ersetzt das Bild, `planar` speichert die Farbkanäle getrennt."""
    bild = np.asarray(_bild(300, 200, 7)) if daten is None else daten
    geokeys = UTM_SCHLUESSEL if schluessel is None else schluessel
    if transformation is None:
        sx, sy = skala or (aufloesung, aufloesung)
        lage = [
            (33550, 12, 3, (sx, sy, 0.0), True),
            (33922, 12, 6, (0.0, 0.0, 0.0, ecke[0], ecke[1], 0.0), True),
        ]
    else:
        a, b, c, d, e, f = transformation
        matrix = (a, b, 0.0, c, d, e, 0.0, f, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)
        lage = [(34264, 12, 16, matrix, True)]
    tifffile.imwrite(
        pfad,
        np.moveaxis(bild, -1, 0).copy() if planar else bild,
        photometric="rgb",
        planarconfig="separate" if planar else "contig",
        compression=kompression,
        extratags=[
            *lage,
            (34735, 3, len(geokeys), tuple(geokeys), True),
            (315, 2, 0, "Koeder Software " + SERIENNUMMER, True),
        ],
    )
