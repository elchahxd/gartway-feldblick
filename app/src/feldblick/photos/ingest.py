"""Bildaufnahme: Prüfung, Bereinigung, Ablage, Vorschaubilder und Datensatz.

Jede Datei durchläuft dieselben Schritte. Abgelehnte Dateien hinterlassen weder
Datensatz noch Datei. Die Prüfsumme in `photo.sha256` gilt der hochgeladenen
Datei und dient der Dublettenerkennung, abgelegt wird die bereinigte Fassung
unter ihrer eigenen Prüfsumme (`photo.storage_key`).
"""

from __future__ import annotations

import asyncio
import shutil
import uuid
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from geoalchemy2 import WKTElement
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis.pathways import QualityRules
from feldblick.db.models import Photo, PhotoStatus, Project, Provenance
from feldblick.db.retry import is_deadlock
from feldblick.errors import (
    AppError,
    ConcurrentUploadError,
    DuplicateFileError,
    FileRejectedError,
    FileTypeError,
    ImageTooLargeError,
)
from feldblick.photos import derivatives, geotiff, metadata, quality, sniff
from feldblick.photos.archive import extract
from feldblick.photos.storage import Storage, sha256_file

NEAR_DUPLICATE_BITS = 4
MAX_NAME = 200


@dataclass
class UploadOptions:
    project_id: uuid.UUID
    uploaded_by: uuid.UUID | None
    survey_id: uuid.UUID | None = None
    plot_id: uuid.UUID | None = None
    license: str | None = None
    creator: str | None = None
    source_url: str | None = None
    # Breite, Länge und Genauigkeit aus der Ortung des Geräts, nur für Dateien ohne eigenen Ort.
    device_location: tuple[float, float, float | None] | None = None
    quality: QualityRules = field(default_factory=QualityRules)


@dataclass
class FileResult:
    file_name: str
    status: str  # angenommen, dublette, abgelehnt
    photo_id: str | None = None
    duplicate_of: str | None = None
    code: str | None = None
    message: dict[str, str] | None = None
    findings: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Prepared:
    """Ergebnis der Prüfung einer einzelnen Bilddatei vor dem Speichern."""

    media_type: str
    upload_sha256: str
    image: Image.Image
    meta: metadata.PhotoMetadata
    geo: geotiff.GeoInfo | None


def _clean_name(name: str) -> str:
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip() or "foto"
    return "".join(c for c in base if c.isprintable())[:MAX_NAME]


def _check_pixels(width: int, height: int, max_pixels: int) -> None:
    if width <= 0 or height <= 0 or width * height > max_pixels:
        raise ImageTooLargeError("pixel")


def prepare(path: Path, max_pixels: int) -> Prepared:
    """Prüft Typ und Pixelzahl, liest Metadaten und bereinigt die Datei an Ort und Stelle."""
    media_type = sniff.sniff_file(path)
    if media_type == sniff.HEIC:
        raise FileTypeError("heic")
    if media_type not in sniff.ALLOWED_IMAGES:
        raise FileTypeError("typ")
    upload_sha = sha256_file(path)
    if media_type == sniff.TIFF:
        import tifffile

        try:
            with tifffile.TiffFile(path) as tif:
                page = tif.pages.first
                _check_pixels(int(page.imagewidth), int(page.imagelength), max_pixels)
            geo = geotiff.read_geoinfo(path)
            geotiff.sanitize_tiff(path)
            # Vorschau und Analyse lesen dieselbe neu geschriebene Datei.
            rgb = geotiff.read_rgb(path)
        except AppError:
            raise
        except Exception:
            raise FileRejectedError("tiff") from None
        image = Image.fromarray(rgb, "RGB")
        return Prepared(media_type, upload_sha, image, metadata.PhotoMetadata(), geo)
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as probe:
                _check_pixels(probe.width, probe.height, max_pixels)
                meta = metadata.read_metadata(probe)
                metadata.sanitize_file(path, media_type, probe)
            with Image.open(path) as cleaned:
                cleaned.load()
                image = derivatives.oriented_rgb(cleaned)
    except AppError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImageTooLargeError("bombe") from None
    except Exception:
        raise FileRejectedError("bild") from None
    return Prepared(media_type, upload_sha, image, meta, None)


def _polygon_wkt(points: list[tuple[float, float]]) -> str:
    return "POLYGON((" + ", ".join(f"{x:.8f} {y:.8f}" for x, y in points) + "))"


def _write_derivatives(
    storage: Storage, key: str, image: Image.Image
) -> tuple[dict[str, list[int]], bool]:
    """Vorschaubilder und bei großen Bildern die Kachelpyramide, beides aus dem Original."""
    target = storage.derived_dir(key)
    previews = derivatives.write_previews(image, target)
    has_tiles = max(image.width, image.height) > derivatives.PYRAMID_FROM
    if has_tiles:
        derivatives.write_pyramid(image, target / "kacheln")
    return previews, has_tiles


def _store(
    storage: Storage, path: Path, image: Image.Image
) -> tuple[str, dict[str, list[int]], str, bool, int]:
    """Legt Original, Vorschaubilder und bei großen Bildern die Kachelpyramide ab."""
    key = storage.store_original(path)
    previews, has_tiles = _write_derivatives(storage, key, image)
    size = storage.original_path(key).stat().st_size
    return key, previews, derivatives.perceptual_hash(image), has_tiles, size


def _stored_image(path: Path, media_type: str, max_pixels: int) -> Image.Image:
    """Bilddaten eines abgelegten Originals, wie `prepare` sie aus der bereinigten Datei liest."""
    if media_type == sniff.TIFF:
        return Image.fromarray(geotiff.read_rgb(path), "RGB")
    Image.MAX_IMAGE_PIXELS = max_pixels
    with Image.open(path) as source:
        source.load()
        return derivatives.oriented_rgb(source)


def _derivatives_complete(storage: Storage, key: str, has_tiles: bool) -> bool:
    names = [f"{name}.webp" for name in derivatives.SIZES]
    if has_tiles:
        # Die Beschreibung der Pyramide entsteht nach allen Kacheln.
        names.append("kacheln/pyramide.json")
    return all(storage.derived_path(key, name).exists() for name in names)


def _renew(storage: Storage, key: str, media_type: str, has_tiles: bool, max_pixels: int) -> str:
    if _derivatives_complete(storage, key, has_tiles):
        return "vorhanden"
    original = storage.original_path(key)
    if not original.exists():
        return "fehlt"
    _write_derivatives(storage, key, _stored_image(original, media_type, max_pixels))
    return "erneuert"


@dataclass
class RenewResult:
    renewed: int = 0
    present: int = 0
    missing: list[str] = field(default_factory=list)


async def renew_derivatives(db: AsyncSession, storage: Storage, max_pixels: int) -> RenewResult:
    """Schreibt fehlende Vorschaubilder und Kachelpyramiden aus den Originalen neu.

    Abgeleitete Dateien gehören nicht in die Sicherung. Nach einer Wiederherstellung entstehen
    sie hier wieder, mit denselben Größen wie bei der Aufnahme.
    """
    rows = (
        await db.execute(
            select(Photo.storage_key, Photo.media_type, Photo.has_tiles)
            .distinct()
            .order_by(Photo.storage_key)
        )
    ).all()
    result = RenewResult()
    for row in rows:
        outcome = await asyncio.to_thread(
            _renew, storage, row.storage_key, row.media_type, row.has_tiles, max_pixels
        )
        if outcome == "erneuert":
            result.renewed += 1
        elif outcome == "vorhanden":
            result.present += 1
        else:
            result.missing.append(row.storage_key)
    return result


@dataclass
class ResanitizeResult:
    checked: int = 0
    rewritten: int = 0
    missing: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)


def _resanitize(storage: Storage, key: str, media_type: str, max_pixels: int) -> tuple[str, int]:
    """Bereinigt ein abgelegtes Original nach den aktuellen Regeln in eine neue Datei.

    Liefert Schlüssel und Größe der bereinigten Fassung. Gleicht sie dem Original, bleibt der
    Schlüssel derselbe, und es entsteht keine neue Datei.
    """
    temp = storage.new_temp()
    try:
        shutil.copyfile(storage.original_path(key), temp)
        Image.MAX_IMAGE_PIXELS = max_pixels
        with Image.open(temp) as probe:
            metadata.sanitize_file(temp, media_type, probe)
        new_key = sha256_file(temp)
        size = temp.stat().st_size
        if new_key != key:
            storage.store_original(temp)
        return new_key, size
    finally:
        temp.unlink(missing_ok=True)


def _move_derived(storage: Storage, old: str, new: str) -> None:
    source, target = storage.derived_dir(old), storage.derived_dir(new)
    if source.exists() and not target.exists():
        source.rename(target)
    else:
        shutil.rmtree(source, ignore_errors=True)


async def resanitize_originals(
    db: AsyncSession, storage: Storage, max_pixels: int
) -> ResanitizeResult:
    """Bereinigt abgelegte Originale erneut nach den aktuellen Regeln.

    Originale aus früheren Versionen können Angaben tragen, die die heutige Bereinigung
    entfernt. Ändert sich eine Datei, wechselt ihr Schlüssel für alle Fotos, die sie nutzen,
    die abgeleiteten Dateien ziehen mit, und die alte Fassung wird gelöscht. Ein zweiter Lauf
    ändert nichts mehr.
    """
    rows = (
        await db.execute(
            select(Photo.storage_key, Photo.media_type)
            .where(Photo.media_type.in_(("image/jpeg", "image/png", "image/webp")))
            .distinct()
            .order_by(Photo.storage_key)
        )
    ).all()
    await db.commit()
    result = ResanitizeResult()
    for row in rows:
        result.checked += 1
        if not storage.original_path(row.storage_key).exists():
            result.missing.append(row.storage_key)
            continue
        try:
            new_key, size = await asyncio.to_thread(
                _resanitize, storage, row.storage_key, row.media_type, max_pixels
            )
        except Exception:
            result.rejected.append(row.storage_key)
            continue
        if new_key == row.storage_key:
            continue
        await db.execute(
            update(Photo)
            .where(Photo.storage_key == row.storage_key)
            .values(storage_key=new_key, size_bytes=size)
        )
        await db.commit()
        await asyncio.to_thread(_move_derived, storage, row.storage_key, new_key)
        await asyncio.to_thread(_remove, storage.original_path(row.storage_key))
        result.rewritten += 1
    return result


def _remove(path: Path) -> None:
    path.unlink(missing_ok=True)


async def _duplicate(db: AsyncSession, project_id: uuid.UUID, upload_sha: str) -> uuid.UUID | None:
    found: uuid.UUID | None = await db.scalar(
        select(Photo.id).where(Photo.project_id == project_id, Photo.sha256 == upload_sha)
    )
    return found


async def _insert(db: AsyncSession, photo: Photo) -> None:
    """Legt das Foto an. Nimmt eine andere Anfrage dieselbe Datei gleichzeitig auf, wird es
    zur Dublette, und die übrigen Dateien der Anfrage laufen weiter."""
    try:
        async with db.begin_nested():
            db.add(photo)
            await db.flush()
    except IntegrityError:
        existing = await _duplicate(db, photo.project_id, photo.sha256)
        if existing is None:
            raise
        raise DuplicateFileError(duplicate_of=str(existing)) from None
    except DBAPIError as exc:
        # Laden zwei Anfragen dieselben Dateien in verschiedener Reihenfolge, wartet jede auf
        # die andere. PostgreSQL bricht eine Seite ab, die andere nimmt die Datei auf.
        if not is_deadlock(exc):
            raise
        raise ConcurrentUploadError() from None


async def _near_duplicates(db: AsyncSession, project_id: uuid.UUID, phash: str) -> list[uuid.UUID]:
    rows = await db.execute(
        select(Photo.id, Photo.phash).where(
            Photo.project_id == project_id, Photo.phash.is_not(None)
        )
    )
    return [
        row.id
        for row in rows
        if row.phash and derivatives.hamming(row.phash, phash) <= NEAR_DUPLICATE_BITS
    ]


async def ingest_file(
    db: AsyncSession,
    storage: Storage,
    path: Path,
    file_name: str,
    options: UploadOptions,
    max_pixels: int,
) -> FileResult:
    """Nimmt eine Bilddatei auf oder lehnt sie mit Grund ab."""
    name = _clean_name(file_name)
    try:
        prepared = await asyncio.to_thread(prepare, path, max_pixels)
        existing = await _duplicate(db, options.project_id, prepared.upload_sha256)
        if existing is not None:
            raise DuplicateFileError(duplicate_of=str(existing))
        project = await db.get(Project, options.project_id)
        if project is None:
            raise FileRejectedError("projekt")
        image = prepared.image
        key, previews, phash, has_tiles, size = await asyncio.to_thread(
            _store, storage, path, image
        )
        checks = await asyncio.to_thread(quality.assess, image, options.quality)
        near = await _near_duplicates(db, options.project_id, phash)
        photo = Photo(
            id=uuid.uuid4(),
            project_id=options.project_id,
            survey_id=options.survey_id,
            plot_id=options.plot_id,
            plot_source=Provenance.REVIEW if options.plot_id else None,
            sha256=prepared.upload_sha256,
            storage_key=key,
            file_name=name,
            media_type=prepared.media_type,
            width=image.width,
            height=image.height,
            size_bytes=size,
            exif=prepared.meta.as_json() | {"vorschau": previews},
            captured_at=prepared.meta.captured_at,
            altitude_m=prepared.meta.altitude_m,
            license=options.license or project.default_license,
            creator=options.creator or project.default_creator,
            source_url=options.source_url,
            phash=phash,
            status=PhotoStatus.UPLOADED,
            has_tiles=has_tiles,
            uploaded_by=options.uploaded_by,
        )
        findings: list[dict[str, Any]] = []
        meta = prepared.meta
        if meta.latitude is not None and meta.longitude is not None:
            photo.location = WKTElement(f"POINT({meta.longitude} {meta.latitude})", srid=4326)
            photo.location_source = Provenance.EXIF
            photo.location_accuracy_m = meta.accuracy_m
        if prepared.geo is not None:
            geo = prepared.geo
            photo.geo = geo.as_json()
            photo.footprint = WKTElement(_polygon_wkt(geo.footprint()), srid=4326)
            center = geo.as_json()["mitte"]
            photo.location = WKTElement(f"POINT({center[0]} {center[1]})", srid=4326)
            photo.location_source = Provenance.GEOTIFF
            photo.location_accuracy_m = round(geo.ground_resolution_m(), 3)
        if photo.location is None and options.device_location is not None:
            lat, lon, accuracy = options.device_location
            photo.location = WKTElement(f"POINT({lon} {lat})", srid=4326)
            photo.location_source = Provenance.DEVICE
            photo.location_accuracy_m = accuracy
        if near:
            findings.append({"code": "moegliche_dublette", "fotos": [str(n) for n in near]})
        findings.extend(checks)
        photo.quality_findings = findings
        await _insert(db, photo)
        return FileResult(name, "angenommen", photo_id=str(photo.id), findings=findings)
    except DuplicateFileError as exc:
        return FileResult(
            name,
            "dublette",
            duplicate_of=exc.context.get("duplicate_of"),
            code=exc.code,
            message={"de": exc.message_de, "en": exc.message_en},
        )
    except FileRejectedError as exc:
        return FileResult(
            name, "abgelehnt", code=exc.code, message={"de": exc.message_de, "en": exc.message_en}
        )
    finally:
        await asyncio.to_thread(_remove, path)


async def ingest_upload(
    db: AsyncSession,
    storage: Storage,
    path: Path,
    file_name: str,
    options: UploadOptions,
    max_bytes: int,
    max_pixels: int,
) -> list[FileResult]:
    """Nimmt eine hochgeladene Datei auf. Ein ZIP wird entpackt und Datei für Datei geprüft."""
    if sniff.sniff_file(path) != sniff.ZIP:
        return [await ingest_file(db, storage, path, file_name, options, max_pixels)]
    folder = storage.tmp / f"zip-{uuid.uuid4().hex}"
    results: list[FileResult] = []
    try:
        for entry in extract(path, folder, max_bytes):
            if sniff.sniff_file(entry.path) == sniff.ZIP:
                entry.path.unlink(missing_ok=True)
                results.append(
                    FileResult(
                        _clean_name(entry.name),
                        "abgelehnt",
                        code="archiv_abgelehnt",
                        message={
                            "de": "Verschachtelte Archive werden nicht entpackt.",
                            "en": "Nested archives are not extracted.",
                        },
                    )
                )
                continue
            results.append(
                await ingest_file(db, storage, entry.path, entry.name, options, max_pixels)
            )
    except FileRejectedError as exc:
        results.append(
            FileResult(
                _clean_name(file_name),
                "abgelehnt",
                code=exc.code,
                message={"de": exc.message_de, "en": exc.message_en},
            )
        )
    finally:
        await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)
        await asyncio.to_thread(_remove, path)
    return results
