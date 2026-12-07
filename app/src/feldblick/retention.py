"""Täglicher Löschjob nach den Aufbewahrungsfristen der Verwaltung.

Gelöscht werden abgelaufene oder alte Sitzungen, Anmeldeversuche und lange nicht
gesehene Worker nach der Frist für Protokolle, Einträge des Zwischenspeichers mit
ihren Dateien, Exportarchive und, falls eine Frist gesetzt ist, Fotos mit allen
Ergebnissen, Aufträgen und deren Ergebnisdateien. Dazu kommen Dateien der Ablage, auf die nach
einem Tag kein Foto verweist, etwa nach einem abgebrochenen Upload, und Ergebnisordner, deren
Auftrag nach einem Tag fehlt. Dateien, auf die eine gemeinsame Projektion der Erhebung verweist,
bleiben, bis die Projektion gelöscht ist. Das Audit bleibt unverändert, es ist unveränderlich
angelegt. Jeder Lauf steht mit seinen Zahlen im Audit, daraus ergibt sich auch der nächste Lauf.
"""

from __future__ import annotations

import asyncio
import shutil
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit, instance_store
from feldblick.config import Settings
from feldblick.db.models import (
    AuditEvent,
    ExternalCache,
    IdempotencyRecord,
    Job,
    LoginAttempt,
    Photo,
    Session,
    StructureProjection,
    WebhookDelivery,
    Worker,
)
from feldblick.export import run as export_run
from feldblick.external.cache import bytes_path
from feldblick.jobs import queue
from feldblick.jobs.results import result_dir
from feldblick.logs import get_logger
from feldblick.photos.storage import Storage

log = get_logger("feldblick.aufbewahrung")

INTERVAL = timedelta(days=1)
CHECK_EVERY_S = 600
BATCH = 500
_last_check = 0.0


@dataclass
class RetentionResult:
    logins: int = 0
    login_attempts: int = 0
    workers: int = 0
    cache_entries: int = 0
    exports: int = 0
    photos: int = 0
    idempotency_keys: int = 0
    webhook_deliveries: int = 0
    orphan_files: int = 0
    orphan_results: int = 0


def _remove_file(path: Path) -> None:
    path.unlink(missing_ok=True)


async def _prune_cache(db: AsyncSession, settings: Settings, cutoff: datetime) -> int:
    removed = 0
    while True:
        rows = (
            await db.execute(
                select(ExternalCache.key, ExternalCache.service)
                .where(ExternalCache.retrieved_at < cutoff)
                .limit(BATCH)
            )
        ).all()
        if not rows:
            return removed
        for key, service in rows:
            await asyncio.to_thread(_remove_file, bytes_path(settings, service, key))
        await db.execute(delete(ExternalCache).where(ExternalCache.key.in_([k for k, _ in rows])))
        removed += len(rows)


async def _kept_result_files(db: AsyncSession, job_ids: list[str]) -> dict[str, set[str]]:
    """Dateien in Ergebnisordnern, auf die eine gemeinsame Projektion noch verweist."""
    kept: dict[str, set[str]] = {}
    if not job_ids:
        return kept
    keys = await db.scalars(
        select(StructureProjection.file_key).where(
            func.split_part(StructureProjection.file_key, "/", 2).in_(job_ids)
        )
    )
    for key in keys:
        parts = key.split("/")
        if len(parts) == 3:
            kept.setdefault(parts[1], set()).add(parts[2])
    return kept


def _remove_result_dir(folder: Path, keep: set[str]) -> None:
    """Löscht einen Ergebnisordner bis auf die Dateien, die noch gebraucht werden."""
    if not folder.is_dir():
        return
    if not keep:
        shutil.rmtree(folder, ignore_errors=True)
        return
    for entry in folder.iterdir():
        if entry.name in keep:
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)


async def _prune_photos(db: AsyncSession, settings: Settings, cutoff: datetime) -> int:
    """Löscht Fotos samt Ergebnissen, Aufträgen und Dateien.

    Die Verweise auf Dateien werden vor dem Löschen der Zeilen erfasst, die Dateien erst nach
    dem Festschreiben gelöscht. Bricht das Löschen der Dateien ab, findet die Suche nach
    verwaisten Dateien den Rest. Eine Datei bleibt, solange ein anderes Foto oder eine gemeinsame
    Projektion sie nutzt."""
    storage = Storage(settings.data_dir)
    removed = 0
    while True:
        photos = (
            await db.execute(
                select(Photo.id, Photo.storage_key).where(Photo.created_at < cutoff).limit(BATCH)
            )
        ).all()
        if not photos:
            return removed
        ids = [photo_id for photo_id, _ in photos]
        keys = {key for _, key in photos}
        jobs = [str(j) for j in await db.scalars(select(Job.id).where(Job.photo_id.in_(ids)))]
        await db.execute(delete(Photo).where(Photo.id.in_(ids)))
        still_used = set(
            await db.scalars(select(Photo.storage_key).where(Photo.storage_key.in_(keys)))
        )
        kept = await _kept_result_files(db, jobs)
        await db.commit()
        for key in keys - still_used:
            await asyncio.to_thread(_remove_file, storage.original_path(key))
            await asyncio.to_thread(storage.remove_derived, key)
        for job_id in jobs:
            folder = result_dir(settings.data_dir, job_id)
            await asyncio.to_thread(_remove_result_dir, folder, kept.get(job_id, set()))
        removed += len(ids)


ORPHAN_AGE = timedelta(days=1)


def _stored_keys(storage: Storage, older_than: float) -> list[str]:
    """Schlüssel der Originale und abgeleiteten Ordner, die älter als die Schwelle sind."""
    found: set[str] = set()
    candidates = [
        *(storage.root / "originale").glob("*/*/*"),
        *(storage.root / "abgeleitet").glob("*"),
    ]
    for path in candidates:
        try:
            if path.stat().st_mtime < older_than:
                storage.original_path(path.name)
                found.add(path.name)
        except (OSError, ValueError):
            continue
    return sorted(found)


def _prune_temp(storage: Storage, older_than: float) -> None:
    for path in (storage.root / "tmp").glob("*"):
        try:
            if path.is_file() and path.stat().st_mtime < older_than:
                path.unlink(missing_ok=True)
        except OSError:
            continue


async def _prune_orphans(db: AsyncSession, settings: Settings, now: datetime) -> int:
    """Löscht Dateien ohne Foto. Ein Tag Abstand schützt Uploads, die gerade laufen.

    Die Ablage ist nach Inhalt adressiert. Ein abgebrochener Upload darf seine Datei deshalb
    nicht sofort löschen, ein paralleler Upload derselben Datei kann sie schon nutzen."""
    storage = Storage(settings.data_dir)
    older_than = (now - ORPHAN_AGE).timestamp()
    keys = await asyncio.to_thread(_stored_keys, storage, older_than)
    removed = 0
    for start in range(0, len(keys), BATCH):
        chunk = keys[start : start + BATCH]
        used = set(await db.scalars(select(Photo.storage_key).where(Photo.storage_key.in_(chunk))))
        for key in chunk:
            if key in used:
                continue
            await asyncio.to_thread(_remove_file, storage.original_path(key))
            await asyncio.to_thread(storage.remove_derived, key)
            removed += 1
    await asyncio.to_thread(_prune_temp, storage, older_than)
    return removed


def _result_folders(data_dir: Path, older_than: float) -> list[str]:
    """Ergebnisordner mit einer Auftragskennung als Namen, die älter als die Schwelle sind."""
    found: list[str] = []
    for path in (data_dir / "ergebnisse").glob("*"):
        try:
            if str(uuid.UUID(path.name)) != path.name:
                continue
            if path.is_dir() and path.stat().st_mtime < older_than:
                found.append(path.name)
        except (OSError, ValueError):
            continue
    return sorted(found)


async def _prune_result_orphans(db: AsyncSession, settings: Settings, now: datetime) -> int:
    """Löscht Ergebnisordner ohne Auftrag, bis auf Dateien gemeinsamer Projektionen."""
    older_than = (now - ORPHAN_AGE).timestamp()
    names = await asyncio.to_thread(_result_folders, settings.data_dir, older_than)
    removed = 0
    for start in range(0, len(names), BATCH):
        chunk = names[start : start + BATCH]
        existing = {
            str(j)
            for j in await db.scalars(
                select(Job.id).where(Job.id.in_([uuid.UUID(n) for n in chunk]))
            )
        }
        missing = [name for name in chunk if name not in existing]
        kept = await _kept_result_files(db, missing)
        for name in missing:
            folder = result_dir(settings.data_dir, name)
            await asyncio.to_thread(_remove_result_dir, folder, kept.get(name, set()))
            if name not in kept:
                removed += 1
    return removed


async def run(db: AsyncSession, settings: Settings, now: datetime) -> RetentionResult:
    """Ein Lauf mit der Uhr `now`. Tests stellen die Uhr, der Takt nimmt die Datenbankzeit."""
    retention = (await instance_store.current(db)).retention
    result = RetentionResult()
    expired = await db.execute(
        delete(Session).where(
            (Session.expires_at < now)
            | (Session.last_seen_at < now - timedelta(days=retention.sessions_days))
        )
    )
    result.logins = int(getattr(expired, "rowcount", 0) or 0)
    logs_cutoff = now - timedelta(days=retention.logs_days)
    attempts = await db.execute(delete(LoginAttempt).where(LoginAttempt.attempted_at < logs_cutoff))
    result.login_attempts = int(getattr(attempts, "rowcount", 0) or 0)
    workers = await db.execute(delete(Worker).where(Worker.last_seen_at < logs_cutoff))
    result.workers = int(getattr(workers, "rowcount", 0) or 0)
    result.cache_entries = await _prune_cache(
        db, settings, now - timedelta(days=retention.external_cache_days)
    )
    result.exports = len(
        await asyncio.to_thread(export_run.prune, settings, retention.exports_days, now.timestamp())
    )
    from feldblick.server.idempotency import LIFETIME

    keys = await db.execute(
        delete(IdempotencyRecord).where(IdempotencyRecord.created_at < now - LIFETIME)
    )
    result.idempotency_keys = int(getattr(keys, "rowcount", 0) or 0)
    deliveries = await db.execute(
        delete(WebhookDelivery).where(WebhookDelivery.created_at < logs_cutoff)
    )
    result.webhook_deliveries = int(getattr(deliveries, "rowcount", 0) or 0)
    if retention.photos_days > 0:
        result.photos = await _prune_photos(
            db, settings, now - timedelta(days=retention.photos_days)
        )
    result.orphan_files = await _prune_orphans(db, settings, now)
    result.orphan_results = await _prune_result_orphans(db, settings, now)
    await audit.record(
        db,
        actor=None,
        action=audit.RETENTION,
        object_type="aufbewahrung",
        after={**asdict(result), "fristen": retention.model_dump()},
    )
    return result


async def last_run(db: AsyncSession) -> datetime | None:
    return await db.scalar(
        select(func.max(AuditEvent.at)).where(AuditEvent.action == audit.RETENTION)
    )


def due(last: datetime | None, now: datetime) -> bool:
    return last is None or now - last >= INTERVAL


async def tick(settings: Settings) -> None:
    """Takt des App-Workers. Prüft alle zehn Minuten, gelöscht wird einmal am Tag."""
    global _last_check
    if time.monotonic() - _last_check < CHECK_EVERY_S:
        return
    _last_check = time.monotonic()
    from feldblick.db import session as db_session

    async with db_session.session_scope() as db:
        now = await queue.db_now(db)
        if not due(await last_run(db), now):
            return
        result = await run(db, settings, now)
    log.info("aufbewahrung", extra=asdict(result))
