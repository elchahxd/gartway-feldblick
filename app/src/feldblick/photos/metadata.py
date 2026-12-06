"""Auswahl der Metadaten aus EXIF und XMP und Bereinigung der Originale.

Gespeichert werden nur Aufnahmezeit, Ort, Höhe, Ausrichtung, Kameramodell,
Brennweite und bei Drohnen die Neigung der Kamera und die Flughöhe. Alle
anderen Angaben, etwa Seriennummern, Besitzernamen, Herstellernotizen und
Software, verlassen die Bildaufnahme nicht. Auch die abgelegte Originaldatei
trägt danach nur noch diese Auswahl.
"""

from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

from PIL import Image

from feldblick.config import TIMEZONE

# EXIF-Kennungen der erlaubten Auswahl
TAG_MAKE = 0x010F
TAG_MODEL = 0x0110
TAG_ORIENTATION = 0x0112
TAG_EXIF_IFD = 0x8769
TAG_GPS_IFD = 0x8825
TAG_DATETIME_ORIGINAL = 0x9003
TAG_OFFSET_ORIGINAL = 0x9011
TAG_FOCAL_LENGTH = 0x920A
TAG_FOCAL_35MM = 0xA405

GPS_LAT_REF, GPS_LAT, GPS_LON_REF, GPS_LON = 1, 2, 3, 4
GPS_ALT_REF, GPS_ALT = 5, 6
GPS_IMG_DIR_REF, GPS_IMG_DIR = 16, 17
GPS_H_ERROR = 31

KEEP_EXIF_SUB = (TAG_DATETIME_ORIGINAL, TAG_OFFSET_ORIGINAL, TAG_FOCAL_LENGTH, TAG_FOCAL_35MM)
KEEP_GPS = (
    0,
    GPS_LAT_REF,
    GPS_LAT,
    GPS_LON_REF,
    GPS_LON,
    GPS_ALT_REF,
    GPS_ALT,
    GPS_IMG_DIR_REF,
    GPS_IMG_DIR,
    GPS_H_ERROR,
)


@dataclass
class PhotoMetadata:
    """Gefilterte Angaben eines Fotos."""

    captured_at: datetime | None = None
    latitude: float | None = None
    longitude: float | None = None
    altitude_m: float | None = None
    accuracy_m: float | None = None
    orientation: int | None = None
    heading_deg: float | None = None
    camera: str | None = None
    focal_length_mm: float | None = None
    focal_length_35mm: float | None = None
    gimbal_pitch_deg: float | None = None
    relative_altitude_m: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def as_json(self) -> dict[str, Any]:
        """Auswahl für die Spalte `photo.exif`, ohne Koordinaten (die liegen als Geometrie vor)."""
        values = {
            "aufnahmezeit": self.captured_at.isoformat() if self.captured_at else None,
            "hoehe_m": self.altitude_m,
            "ausrichtung": self.orientation,
            "blickrichtung_grad": self.heading_deg,
            "kameramodell": self.camera,
            "brennweite_mm": self.focal_length_mm,
            "brennweite_kb_mm": self.focal_length_35mm,
            "kameraneigung_grad": self.gimbal_pitch_deg,
            "flughoehe_m": self.relative_altitude_m,
        }
        return {k: v for k, v in values.items() if v is not None}


def _num(value: Any) -> float | None:
    try:
        if isinstance(value, tuple) and len(value) == 2:
            return float(value[0]) / float(value[1]) if value[1] else None
        result = float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return result if result == result else None  # NaN ausschließen


def _dms(value: Any) -> float | None:
    if not isinstance(value, tuple | list) or len(value) != 3:
        return None
    parts = [_num(v) for v in value]
    if any(p is None for p in parts):
        return None
    deg, minutes, seconds = (float(p) for p in parts if p is not None)
    return deg + minutes / 60 + seconds / 3600


def _text(value: Any, limit: int = 80) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8", "ignore")
    text = str(value).replace("\x00", "").strip()
    return text[:limit] or None


def _datetime(value: Any, offset: Any) -> datetime | None:
    text = _text(value, 40)
    if not text:
        return None
    try:
        naive = datetime.strptime(text[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    off = _text(offset, 10)
    match = re.match(r"^([+-])(\d{2}):(\d{2})$", off or "")
    if match:
        sign = 1 if match.group(1) == "+" else -1
        delta = timedelta(hours=int(match.group(2)), minutes=int(match.group(3)))
        return naive.replace(tzinfo=timezone(sign * delta))
    # Ohne Zeitzone gilt die Ortszeit der Instanz.
    return naive.replace(tzinfo=TIMEZONE)


_XMP_FIELDS = {
    "gimbal_pitch_deg": ("GimbalPitchDegree", "Pitch"),
    "relative_altitude_m": ("RelativeAltitude",),
    "absolute_altitude_m": ("AbsoluteAltitude",),
    "flight_yaw_deg": ("FlightYawDegree", "GimbalYawDegree"),
}


def parse_xmp(packet: bytes) -> dict[str, float]:
    """Liest wenige Zahlen von Drohnen aus einem XMP-Paket, ohne XML auszuwerten."""
    text = packet.decode("utf-8", "ignore")
    result: dict[str, float] = {}
    for key, names in _XMP_FIELDS.items():
        for name in names:
            pattern = rf'[\w-]+:{name}\s*=\s*"([+-]?[0-9.]+)"|<[\w-]+:{name}>([+-]?[0-9.]+)<'
            match = re.search(pattern, text)
            if match:
                value = _num(match.group(1) or match.group(2))
                if value is not None:
                    result[key] = value
                    break
    return result


def _xmp_from_image(image: Image.Image) -> bytes | None:
    info = image.info
    for key in ("xmp", "XML:com.adobe.xmp"):
        value = info.get(key)
        if isinstance(value, bytes):
            return value
        if isinstance(value, str):
            return value.encode("utf-8")
    return None


def read_metadata(image: Image.Image) -> PhotoMetadata:
    """Liest die erlaubte Auswahl aus einem geöffneten Bild."""
    meta = PhotoMetadata()
    try:
        exif = image.getexif()
    except Exception:
        exif = Image.Exif()
    make = _text(exif.get(TAG_MAKE), 40)
    model = _text(exif.get(TAG_MODEL), 60)
    if model and make and not model.lower().startswith(make.lower()):
        meta.camera = f"{make} {model}"
    else:
        meta.camera = model or make
    orientation = exif.get(TAG_ORIENTATION)
    meta.orientation = int(orientation) if isinstance(orientation, int) else None
    sub = exif.get_ifd(TAG_EXIF_IFD)
    meta.captured_at = _datetime(sub.get(TAG_DATETIME_ORIGINAL), sub.get(TAG_OFFSET_ORIGINAL))
    meta.focal_length_mm = _num(sub.get(TAG_FOCAL_LENGTH))
    meta.focal_length_35mm = _num(sub.get(TAG_FOCAL_35MM))
    gps = exif.get_ifd(TAG_GPS_IFD)
    lat, lon = _dms(gps.get(GPS_LAT)), _dms(gps.get(GPS_LON))
    if lat is not None and lon is not None:
        if _text(gps.get(GPS_LAT_REF), 2) == "S":
            lat = -lat
        if _text(gps.get(GPS_LON_REF), 2) == "W":
            lon = -lon
        if -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0):
            meta.latitude, meta.longitude = lat, lon
    alt = _num(gps.get(GPS_ALT))
    if alt is not None:
        ref = gps.get(GPS_ALT_REF)
        below = ref in (1, b"\x01")
        meta.altitude_m = -alt if below else alt
    meta.heading_deg = _num(gps.get(GPS_IMG_DIR))
    meta.accuracy_m = _num(gps.get(GPS_H_ERROR))
    xmp = _xmp_from_image(image)
    if xmp:
        values = parse_xmp(xmp)
        meta.gimbal_pitch_deg = values.get("gimbal_pitch_deg")
        meta.relative_altitude_m = values.get("relative_altitude_m")
        if meta.heading_deg is None:
            meta.heading_deg = values.get("flight_yaw_deg")
    return meta


# --- Bereinigung der Originale ---------------------------------------------------


def _allowed_exif(meta: PhotoMetadata, source: Image.Exif) -> bytes:
    """Neue EXIF-Daten nur mit der erlaubten Auswahl."""
    exif = Image.Exif()
    for tag in (TAG_MAKE, TAG_MODEL, TAG_ORIENTATION):
        if tag in source:
            exif[tag] = source[tag]
    old_sub = source.get_ifd(TAG_EXIF_IFD)
    sub = {tag: old_sub[tag] for tag in KEEP_EXIF_SUB if tag in old_sub}
    old_gps = source.get_ifd(TAG_GPS_IFD)
    gps = {tag: old_gps[tag] for tag in KEEP_GPS if tag in old_gps}
    if sub:
        exif[TAG_EXIF_IFD] = sub
    if gps:
        exif[TAG_GPS_IFD] = gps
    if len(exif) == 0:
        return b""
    data: bytes = exif.tobytes()
    return data


def _clean_jpeg(data: bytes, exif_bytes: bytes) -> bytes:
    """Entfernt APP1 (EXIF, XMP), APP13, Kommentare und Herstellersegmente verlustfrei."""
    if not data.startswith(b"\xff\xd8"):
        raise ValueError("kein JPEG")
    out = bytearray(b"\xff\xd8")
    keep_markers = {0xE0, 0xE2, 0xEE}  # JFIF, ICC-Profil, Adobe
    inserted = False
    pos = 2
    while pos < len(data):
        if data[pos] != 0xFF:
            raise ValueError("JPEG-Struktur")
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker == 0xDA:  # Start of Scan: Rest unverändert übernehmen
            if not inserted and exif_bytes:
                out += _app1(exif_bytes)
            out += data[pos:]
            return bytes(out)
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:
            out += data[pos : pos + 2]
            pos += 2
            continue
        (length,) = struct.unpack(">H", data[pos + 2 : pos + 4])
        segment = data[pos : pos + 2 + length]
        is_app = 0xE0 <= marker <= 0xEF
        if marker == 0xFE or (is_app and marker not in keep_markers):
            pass
        else:
            out += segment
            if marker == 0xE0 and not inserted and exif_bytes:
                out += _app1(exif_bytes)
                inserted = True
        pos += 2 + length
    raise ValueError("JPEG ohne Bilddaten")


def _app1(exif_bytes: bytes) -> bytes:
    payload = exif_bytes if exif_bytes.startswith(b"Exif\x00\x00") else b"Exif\x00\x00" + exif_bytes
    return b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload


_PNG_KEEP = {
    b"IHDR",
    b"PLTE",
    b"IDAT",
    b"IEND",
    b"tRNS",
    b"gAMA",
    b"cHRM",
    b"sRGB",
    b"iCCP",
    b"sBIT",
    b"pHYs",
}


def _clean_png(data: bytes, exif_bytes: bytes) -> bytes:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("kein PNG")
    out = bytearray(data[:8])
    pos = 8
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        chunk = data[pos : pos + 12 + length]
        if kind == b"IEND" and exif_bytes:
            body = exif_bytes[6:] if exif_bytes.startswith(b"Exif\x00\x00") else exif_bytes
            crc = zlib.crc32(b"eXIf" + body) & 0xFFFFFFFF
            out += struct.pack(">I", len(body)) + b"eXIf" + body + struct.pack(">I", crc)
        if kind in _PNG_KEEP:
            out += chunk
        pos += 12 + length
        if kind == b"IEND":
            break
    return bytes(out)


def _clean_webp(data: bytes, exif_bytes: bytes) -> bytes:
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("kein WebP")
    chunks: list[bytes] = []
    pos = 12
    while pos + 8 <= len(data):
        kind = data[pos : pos + 4]
        (size,) = struct.unpack("<I", data[pos + 4 : pos + 8])
        padded = size + (size & 1)
        chunk = bytearray(data[pos : pos + 8 + padded])
        if kind == b"VP8X":
            chunk[8] &= ~0x0C & 0xFF  # Kennzeichen für EXIF und XMP löschen
            if exif_bytes:
                chunk[8] |= 0x08
        if kind not in (b"EXIF", b"XMP "):
            chunks.append(bytes(chunk))
        pos += 8 + padded
    has_vp8x = any(c[:4] == b"VP8X" for c in chunks)
    if exif_bytes and has_vp8x:
        body = exif_bytes[6:] if exif_bytes.startswith(b"Exif\x00\x00") else exif_bytes
        pad = b"\x00" if len(body) & 1 else b""
        chunks.append(b"EXIF" + struct.pack("<I", len(body)) + body + pad)
    payload = b"WEBP" + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(payload)) + payload


def sanitize_file(path: Path, media_type: str, meta_source: Image.Image) -> None:
    """Schreibt die Datei ohne nicht erlaubte Metadaten neu. Bilddaten bleiben unverändert."""
    try:
        source_exif = meta_source.getexif()
    except Exception:
        source_exif = Image.Exif()
    meta = read_metadata(meta_source)
    exif_bytes = _allowed_exif(meta, source_exif)
    data = path.read_bytes()
    if media_type == "image/jpeg":
        cleaned = _clean_jpeg(data, exif_bytes)
    elif media_type == "image/png":
        cleaned = _clean_png(data, exif_bytes)
    elif media_type == "image/webp":
        cleaned = _clean_webp(data, exif_bytes)
    else:
        raise ValueError("Bereinigung nur für JPEG, PNG und WebP")
    path.write_bytes(cleaned)


def rational(value: float) -> Fraction:
    """Hilfe für Tests und Werkzeuge: Zahl als EXIF-Bruch."""
    return Fraction(value).limit_denominator(10_000)
