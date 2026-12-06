"""App-Aufgabe `export`: baut das ZIP-Archiv, prüft es mit SHA-256 und trägt es ins Audit ein.

Archive liegen unter `DATA_DIR/exporte/<auftrag>.zip` und werden nach der Frist
`retention.exports_days` gelöscht. Alle Einträge tragen den Zeitpunkt der Anforderung statt
der Bauzeit. Ein wiederholter Bau desselben Auftrags mit unveränderten Daten ergibt so dieselbe
Prüfsumme.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import __version__, audit
from feldblick.analysis import species
from feldblick.config import Settings
from feldblick.db.models import Job
from feldblick.export import dwca, tables
from feldblick.export.collect import Data, Options, collect
from feldblick.export.texts import INTERNAL
from feldblick.photos.storage import Storage, sha256_file
from feldblick.worker import app_task

KIND = "export"
PHOTO_VARIANT = "gross.webp"


def directory(settings: Settings) -> Path:
    path = settings.data_dir / "exporte"
    path.mkdir(parents=True, exist_ok=True)
    return path


def archive_path(settings: Settings, job_id: uuid.UUID) -> Path:
    return directory(settings) / f"{job_id}.zip"


def _entry(name: str, stamp: datetime, stored: bool = False) -> zipfile.ZipInfo:
    moment = stamp.astimezone(UTC)
    info = zipfile.ZipInfo(name, date_time=moment.timetuple()[:6])
    info.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    return info


def _photos(data: Data, storage: Storage) -> tuple[dict[uuid.UUID, Path], list[str]]:
    """Anzeigefassung je Foto ohne Metadaten. Interne Fotos bleiben im System."""
    files: dict[uuid.UUID, Path] = {}
    hints: list[str] = []
    if not data.options.include_photos:
        return files, hints
    internal = missing = 0
    for item in data.photos:
        photo = item.photo
        if photo.license == INTERNAL:
            internal += 1
            continue
        path = storage.derived_path(photo.storage_key, PHOTO_VARIANT)
        if not path.exists():
            missing += 1
            continue
        files[photo.id] = path
    if internal:
        hints.append(f"fotos_intern_nicht_exportiert:{internal}")
    if missing:
        hints.append(f"fotos_ohne_anzeigefassung:{missing}")
    return files, hints


def _manifest(
    data: Data,
    job: Job,
    entries: list[tuple[str, bytes]],
    photo_files: dict[uuid.UUID, Path],
    names: dict[uuid.UUID, str],
    counts: dict[str, int],
    hints: list[str],
) -> bytes:
    listing = [
        {"pfad": name, "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}
        for name, body in entries
    ]
    for photo_id, path in sorted(photo_files.items(), key=lambda kv: names[kv[0]]):
        listing.append(
            {"pfad": names[photo_id], "sha256": sha256_file(path), "bytes": path.stat().st_size}
        )
    body = {
        "export_id": str(job.id),
        "angefordert": job.created_at.astimezone(UTC).isoformat(),
        "codeversion": __version__,
        "umfang": data.scope,
        "kennung": str(data.scope_id),
        "projekt_id": str(data.project.id),
        "optionen": data.options.as_json(),
        "verallgemeinert": data.generalized,
        "rasterzelle_grad": data.cell_degrees if data.generalized else None,
        "anzahl": counts,
        "hinweise": hints,
        "dateien": listing,
    }
    return (json.dumps(body, ensure_ascii=False, indent=1) + "\n").encode()


def write_archive(
    target: Path,
    stamp: datetime,
    entries: list[tuple[str, bytes]],
    photos: list[tuple[str, Path]],
) -> None:
    partial = target.with_suffix(".teil")
    with zipfile.ZipFile(partial, "w") as archive:
        for name, body in entries:
            archive.writestr(_entry(name, stamp), body)
        for name, path in photos:
            with path.open("rb") as source, archive.open(_entry(name, stamp, True), "w") as out:
                while chunk := source.read(1024 * 1024):
                    out.write(chunk)
    os.replace(partial, target)


@app_task(KIND)
async def run(db: AsyncSession, settings: Settings, job: Job) -> dict[str, Any]:
    params = job.params
    options = Options.from_params(params)
    instance = await species.instance_settings(db)
    data = await collect(
        db,
        scope=params["scope"],
        scope_id=uuid.UUID(params["scope_id"]),
        options=options,
        cell_degrees=instance.sensitive_grid_degrees,
    )
    storage = Storage(settings.data_dir)
    photo_paths, photo_hints = _photos(data, storage)
    names = {photo_id: f"fotos/{p.parent.name}.webp" for photo_id, p in photo_paths.items()}
    hints = data.hints + photo_hints
    if options.format == "dwca":
        entries, counts = dwca.build(data, names, job.created_at, job.id)
    elif options.format == "csv":
        entries = tables.csv_files(data, names)
        counts = {name: body.count(b"\n") - 1 for name, body in entries}
    else:
        entries = tables.geojson_files(data)
        counts = {name: len(json.loads(body)["features"]) for name, body in entries}
    counts["fotos"] = len(photo_paths)
    entries.append(
        (
            "manifest.json",
            _manifest(data, job, entries, photo_paths, names, counts, hints),
        )
    )
    target = archive_path(settings, job.id)
    write_archive(
        target,
        job.created_at,
        entries,
        sorted(((names[i], p) for i, p in photo_paths.items()), key=lambda kv: kv[0]),
    )
    digest = sha256_file(target)
    size = target.stat().st_size
    job.result_digest = digest
    await audit.record(
        db,
        actor=job.created_by,
        action=audit.EXPORT,
        object_type=KIND,
        object_id=job.id,
        after={
            "format": options.format,
            "umfang": data.scope,
            "kennung": str(data.scope_id),
            "sha256": digest,
            "bytes": size,
            "optionen": options.as_json(),
            "verallgemeinert": data.generalized,
        },
    )
    return {
        "format": options.format,
        "sha256": digest,
        "bytes": size,
        "anzahl": counts,
        "hinweise": hints,
        "verallgemeinert": data.generalized,
    }


def prune(settings: Settings, days: int, now: float | None = None) -> list[str]:
    """Löscht Archive, die älter als die Aufbewahrungsfrist sind."""
    limit = (now if now is not None else time.time()) - timedelta(days=days).total_seconds()
    removed: list[str] = []
    for path in sorted(directory(settings).glob("*.zip")):
        if path.stat().st_mtime < limit:
            path.unlink(missing_ok=True)
            removed.append(path.stem)
    return removed
