"""Auswahl der Metadaten aus EXIF und XMP und Bereinigung der Originale.

Gespeichert werden nur Aufnahmezeit, Ort, Höhe, Ausrichtung, Kameramodell,
Brennweite und bei Drohnen die Neigung der Kamera und die Flughöhe. Alle
anderen Angaben, etwa Seriennummern, Besitzernamen, Herstellernotizen und
Software, verlassen die Bildaufnahme nicht. Auch die abgelegte Originaldatei
trägt danach nur noch diese Auswahl.
"""

from __future__ import annotations

import io
import re
import struct
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

from PIL import ExifTags, Image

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


_EARLIEST_YEAR = 1800
_LATEST_YEAR = 2999


def _datetime(value: Any, offset: Any) -> datetime | None:
    text = _text(value, 40)
    if not text:
        return None
    try:
        naive = datetime.strptime(text[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    # Eine Aufnahmezeit außerhalb von 1800 bis 2999 gilt als fehlend, das Foto bleibt. So
    # lässt sich jede gespeicherte Zeit in jede Zeitzone umrechnen.
    if not _EARLIEST_YEAR <= naive.year <= _LATEST_YEAR:
        return None
    off = _text(offset, 10)
    match = re.match(r"^([+-])(\d{2}):(\d{2})$", off or "")
    # Zeitzonen der Erde liegen zwischen -12:00 und +14:00. Ein Versatz außerhalb davon gilt
    # als fehlend, das Foto bleibt.
    if match and int(match.group(2)) <= 14 and int(match.group(3)) < 60:
        sign = 1 if match.group(1) == "+" else -1
        delta = timedelta(hours=int(match.group(2)), minutes=int(match.group(3)))
        return naive.replace(tzinfo=timezone(sign * delta))
    # Ohne gültige Zeitzone gilt die Ortszeit der Instanz.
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


# Segmente, die zum Dekodieren gehören: Bildrahmen (SOFn), Huffman-Tabellen, arithmetische
# Kodierung, Quantisierungstabellen, Zeilenzahl und Neustartabstand.
_JPEG_DECODING = frozenset(range(0xC0, 0xD0)) | {0xDB, 0xDC, 0xDD}
_JPEG_SOS = 0xDA
_JPEG_EOI = 0xD9
_JFIF = b"JFIF\x00"
_JFIF_HEADER = 12  # Kennung, Version, Einheit und Dichte, ohne Vorschaubild
_ICC = b"ICC_PROFILE\x00"
_ADOBE = b"Adobe"
_ADOBE_HEADER = 12  # Kennung, Version, zwei Kennzeichen und Farbumwandlung


@dataclass
class _JpegSegment:
    marker: int
    payload: bytes
    scan: bytes = b""  # entropiekodierte Daten hinter einem Start of Scan


def _scan_end(data: bytes, pos: int) -> int:
    """Position des ersten Markers hinter den entropiekodierten Daten ab `pos`.

    In den Daten folgt auf FF immer 00 oder ein Neustartmarker. Weitere FF davor sind Füllbytes.
    """
    while True:
        index = data.find(b"\xff", pos)
        if index < 0 or index + 1 >= len(data):
            return len(data)
        following = data[index + 1]
        if following == 0x00 or 0xD0 <= following <= 0xD7:
            pos = index + 2
        elif following == 0xFF:
            pos = index + 1
        else:
            return index


def _jpeg_segments(data: bytes) -> tuple[list[_JpegSegment], int | None]:
    """Zerlegt ein JPEG bis zum ersten Bildende.

    Liefert die Segmente und die Position hinter dem ersten Bildende, ohne Bildende `None`.
    """
    if not data.startswith(b"\xff\xd8"):
        raise ValueError("kein JPEG")
    segments: list[_JpegSegment] = []
    pos = 2
    while pos < len(data):
        if data[pos] != 0xFF or pos + 1 >= len(data):
            raise ValueError("JPEG-Struktur")
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker == _JPEG_EOI:
            return segments, pos + 2
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:
            pos += 2  # Marker ohne Länge außerhalb eines Scans tragen nichts zum Bild bei
            continue
        if marker == 0xD8 or pos + 4 > len(data):
            raise ValueError("JPEG-Struktur")
        (length,) = struct.unpack(">H", data[pos + 2 : pos + 4])
        if length < 2 or pos + 2 + length > len(data):
            raise ValueError("JPEG-Struktur")
        segment = _JpegSegment(marker, data[pos + 4 : pos + 2 + length])
        pos += 2 + length
        if marker == _JPEG_SOS:
            end = _scan_end(data, pos)
            segment.scan = data[pos:end]
            pos = end
        segments.append(segment)
    return segments, None


def _jpeg_segment(marker: int, payload: bytes) -> bytes:
    if len(payload) + 2 > 0xFFFF:
        raise ValueError("JPEG-Segment zu lang")
    return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload


def _app1(exif_bytes: bytes) -> bytes:
    payload = exif_bytes if exif_bytes.startswith(b"Exif\x00\x00") else b"Exif\x00\x00" + exif_bytes
    return _jpeg_segment(0xE1, payload)


def _clean_jpeg(data: bytes, exif_bytes: bytes) -> bytes:
    """Schreibt das JPEG bis zum ersten Bildende neu, nur mit den Segmenten zum Dekodieren.

    Erhalten bleiben Tabellen, Bildrahmen und Scans, der Kopf von JFIF ohne Vorschaubild, das
    Farbprofil und die Farbangabe von Adobe. Die erlaubte EXIF-Auswahl kommt neu dazu. Alles
    andere entfällt, auch alles hinter dem ersten Bildende wie Zweitbilder und Videos.
    """
    segments, _ = _jpeg_segments(data)
    if not any(s.marker == _JPEG_SOS for s in segments):
        raise ValueError("JPEG ohne Bilddaten")
    out = bytearray(b"\xff\xd8")
    jfif = next(
        (
            s
            for s in segments
            if s.marker == 0xE0 and s.payload.startswith(_JFIF) and len(s.payload) >= 14
        ),
        None,
    )
    if jfif is not None:
        out += _jpeg_segment(0xE0, jfif.payload[:_JFIF_HEADER] + b"\x00\x00")
    if exif_bytes:
        out += _app1(exif_bytes)
    for s in segments:
        if s.marker in _JPEG_DECODING or s.marker == _JPEG_SOS:
            out += _jpeg_segment(s.marker, s.payload) + s.scan
        elif s.marker == 0xE2 and s.payload.startswith(_ICC):
            out += _jpeg_segment(s.marker, s.payload)
        elif s.marker == 0xEE and s.payload.startswith(_ADOBE):
            out += _jpeg_segment(s.marker, s.payload[:_ADOBE_HEADER])
    out += b"\xff\xd9"
    return bytes(out)


def _verify_jpeg(data: bytes, exif_bytes: bytes) -> None:
    """Prüft ein bereinigtes JPEG gegen die erlaubten Segmente."""
    segments, end = _jpeg_segments(data)
    if end != len(data):
        raise ValueError("Daten hinter dem Bildende")
    exif_segment = _app1(exif_bytes) if exif_bytes else None
    for s in segments:
        allowed = (
            s.marker in _JPEG_DECODING
            or s.marker == _JPEG_SOS
            or (
                s.marker == 0xE0
                and s.payload.startswith(_JFIF)
                and s.payload[_JFIF_HEADER:] == b"\x00\x00"
            )
            or (s.marker == 0xE1 and _jpeg_segment(s.marker, s.payload) == exif_segment)
            or (s.marker == 0xE2 and s.payload.startswith(_ICC))
            or (s.marker == 0xEE and s.payload.startswith(_ADOBE) and len(s.payload) <= 12)
        )
        if not allowed:
            raise ValueError(f"JPEG-Segment {s.marker:#04x} nicht erlaubt")


_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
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


def _png_chunks(data: bytes) -> tuple[list[tuple[bytes, bytes]], int | None]:
    """Zerlegt ein PNG bis IEND. Liefert die Abschnitte samt Kopf und Prüfsumme und das Ende."""
    if not data.startswith(_PNG_SIGNATURE):
        raise ValueError("kein PNG")
    chunks: list[tuple[bytes, bytes]] = []
    pos = len(_PNG_SIGNATURE)
    while pos + 12 <= len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        if pos + 12 + length > len(data):
            raise ValueError("PNG-Struktur")
        chunks.append((kind, data[pos : pos + 12 + length]))
        pos += 12 + length
        if kind == b"IEND":
            return chunks, pos
    return chunks, None


def _png_exif(exif_bytes: bytes) -> bytes:
    body = exif_bytes[6:] if exif_bytes.startswith(b"Exif\x00\x00") else exif_bytes
    crc = zlib.crc32(b"eXIf" + body) & 0xFFFFFFFF
    return struct.pack(">I", len(body)) + b"eXIf" + body + struct.pack(">I", crc)


def _clean_png(data: bytes, exif_bytes: bytes) -> bytes:
    chunks, end = _png_chunks(data)
    if end is None:
        raise ValueError("PNG ohne Ende")
    out = bytearray(_PNG_SIGNATURE)
    pending = _png_exif(exif_bytes) if exif_bytes else b""
    for kind, chunk in chunks:
        if kind in (b"IDAT", b"IEND") and pending:
            # Vor den Bilddaten, damit Leser die Auswahl schon beim Öffnen finden
            out += pending
            pending = b""
        if kind in _PNG_KEEP:
            out += chunk
    return bytes(out)


def _verify_png(data: bytes, exif_bytes: bytes) -> None:
    chunks, end = _png_chunks(data)
    if end != len(data):
        raise ValueError("Daten hinter dem Bildende")
    exif_chunk = _png_exif(exif_bytes) if exif_bytes else None
    for kind, chunk in chunks:
        if kind not in _PNG_KEEP and not (kind == b"eXIf" and chunk == exif_chunk):
            raise ValueError(f"PNG-Abschnitt {kind!r} nicht erlaubt")


_WEBP_KEEP = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP"}
_WEBP_FLAG_EXIF, _WEBP_FLAG_XMP = 0x08, 0x04


def _webp_chunks(data: bytes) -> tuple[list[tuple[bytes, bytes]], int]:
    """Zerlegt ein WebP im Rahmen der angegebenen RIFF-Länge. Liefert Abschnitte und Ende."""
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("kein WebP")
    (riff_size,) = struct.unpack("<I", data[4:8])
    end = 8 + riff_size
    if riff_size < 4 or end > len(data):
        raise ValueError("WebP-Struktur")
    chunks: list[tuple[bytes, bytes]] = []
    pos = 12
    while pos < end:
        if pos + 8 > end:
            raise ValueError("WebP-Struktur")
        kind = data[pos : pos + 4]
        (size,) = struct.unpack("<I", data[pos + 4 : pos + 8])
        if pos + 8 + size > end:
            raise ValueError("WebP-Struktur")
        chunks.append((kind, data[pos + 8 : pos + 8 + size]))
        pos += 8 + size + (size & 1)
    return chunks, end


def _webp_chunk(kind: bytes, body: bytes) -> bytes:
    return kind + struct.pack("<I", len(body)) + body + (b"\x00" if len(body) & 1 else b"")


def _webp_exif_body(exif_bytes: bytes) -> bytes:
    return exif_bytes[6:] if exif_bytes.startswith(b"Exif\x00\x00") else exif_bytes


def _clean_webp(data: bytes, exif_bytes: bytes) -> bytes:
    chunks, _ = _webp_chunks(data)
    kept: list[bytes] = []
    has_vp8x = any(kind == b"VP8X" for kind, _ in chunks)
    for kind, body in chunks:
        if kind not in _WEBP_KEEP:
            continue
        if kind == b"VP8X" and body:
            flags = body[0] & ~(_WEBP_FLAG_EXIF | _WEBP_FLAG_XMP) & 0xFF
            if exif_bytes:
                flags |= _WEBP_FLAG_EXIF
            body = bytes((flags,)) + body[1:]
        kept.append(_webp_chunk(kind, body))
    if exif_bytes and has_vp8x:
        kept.append(_webp_chunk(b"EXIF", _webp_exif_body(exif_bytes)))
    payload = b"WEBP" + b"".join(kept)
    return b"RIFF" + struct.pack("<I", len(payload)) + payload


def _verify_webp(data: bytes, exif_bytes: bytes) -> None:
    chunks, end = _webp_chunks(data)
    if end != len(data):
        raise ValueError("Daten hinter dem Bildende")
    exif_body = _webp_exif_body(exif_bytes) if exif_bytes else None
    for kind, body in chunks:
        if kind == b"VP8X" and body and body[0] & _WEBP_FLAG_XMP:
            raise ValueError("WebP kündigt XMP an")
        if kind not in _WEBP_KEEP and not (kind == b"EXIF" and body == exif_body):
            raise ValueError(f"WebP-Abschnitt {kind!r} nicht erlaubt")


_CLEANERS = {
    "image/jpeg": (_clean_jpeg, _verify_jpeg),
    "image/png": (_clean_png, _verify_png),
    "image/webp": (_clean_webp, _verify_webp),
}
_ALLOWED_TOP = {TAG_MAKE, TAG_MODEL, TAG_ORIENTATION, TAG_EXIF_IFD, TAG_GPS_IFD}
_TEXT_INFO = ("xmp", "XML:com.adobe.xmp", "comment", "photoshop", "mp", "mpinfo")


def _verify_decoded(data: bytes) -> None:
    """Prüft das bereinigte Bild so, wie Pillow es liest: ein Bild, nur die erlaubte Auswahl."""
    with Image.open(io.BytesIO(data)) as image:
        if image.format == "MPO":
            raise ValueError("Zweitbilder vorhanden")
        if any(key in image.info for key in _TEXT_INFO):
            raise ValueError("Metadaten außerhalb der Auswahl")
        exif = image.getexif()
        if (
            set(exif) - _ALLOWED_TOP
            or set(exif.get_ifd(TAG_EXIF_IFD)) - set(KEEP_EXIF_SUB)
            or set(exif.get_ifd(TAG_GPS_IFD)) - set(KEEP_GPS)
            or exif.get_ifd(ExifTags.IFD.IFD1)
        ):
            raise ValueError("EXIF außerhalb der Auswahl")


def sanitize_file(path: Path, media_type: str, meta_source: Image.Image) -> None:
    """Schreibt die Datei ohne nicht erlaubte Metadaten neu. Bilddaten bleiben unverändert.

    Das Ergebnis wird vor dem Schreiben geprüft: Es enthält nur erlaubte Abschnitte, endet mit
    dem ersten Bild und trägt nur die erlaubte EXIF-Auswahl. Sonst wird die Datei abgelehnt.
    """
    if media_type not in _CLEANERS:
        raise ValueError("Bereinigung nur für JPEG, PNG und WebP")
    clean, verify = _CLEANERS[media_type]
    try:
        source_exif = meta_source.getexif()
    except Exception:
        source_exif = Image.Exif()
    meta = read_metadata(meta_source)
    exif_bytes = _allowed_exif(meta, source_exif)
    cleaned = clean(path.read_bytes(), exif_bytes)
    verify(cleaned, exif_bytes)
    _verify_decoded(cleaned)
    path.write_bytes(cleaned)


def rational(value: float) -> Fraction:
    """Hilfe für Tests und Werkzeuge: Zahl als EXIF-Bruch."""
    return Fraction(value).limit_denominator(10_000)
