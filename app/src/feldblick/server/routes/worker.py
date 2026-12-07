"""Internes Worker-Protokoll für Analyse-Worker auf CPU und GPU.

Analyse-Worker melden sich mit einem Worker-Token an und brauchen keinen Zugang
zur Datenbank. Eingaben laden sie über kurzlebige signierte Adressen.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, File, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis import structure
from feldblick.config import Settings
from feldblick.db import retry
from feldblick.db.models import Job, JobStatus, Photo, Queue, StructureProjection, Worker
from feldblick.errors import (
    FileTooLargeError,
    ProtocolVersionError,
    ResultInvalidError,
    SignedUrlError,
)
from feldblick.jobs import queue, results, signing
from feldblick.jobs.results import StoredFile
from feldblick.photos.geotiff import GeoInfo
from feldblick.photos.storage import Storage
from feldblick.server.deps import Access, AppSettings, DbSession, access
from feldblick.taxa import candidates
from feldblick.validation import run as validation_run
from feldblick.validation import workflows as validation
from feldblick_protokoll import (
    PROTOKOLL_VERSION,
    Capabilities,
    ClaimedJob,
    ClaimRequest,
    Failure,
    Heartbeat,
    HeartbeatReply,
    IdleReport,
    InputFile,
    SubmitReply,
)

router = APIRouter(prefix="/api/intern/v1/worker", tags=["Worker intern"])

POLL_SECONDS = 0.5
RESULT_JSON_MAX_BYTES = 32 * 1024 * 1024
_FILE_NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,79}$")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")
# Angaben aus den Metadaten, die eine Analyse als Hinweis nutzen darf.
CONTEXT_METADATA = ("brennweite_mm", "brennweite_35mm", "kameraneigung_grad", "flughoehe_m")


async def _register(db: AsyncSession, caps: Capabilities) -> None:
    values: dict[str, Any] = {
        "id": caps.worker_id,
        "queues": list(caps.queues),
        "capabilities": {"kinds": list(caps.kinds), "models": dict(caps.models)},
        "device": caps.device,
        "code_version": caps.code_version,
    }
    statement = insert(Worker).values(**values)
    statement = statement.on_conflict_do_update(
        index_elements=["id"],
        set_={
            "queues": statement.excluded.queues,
            "capabilities": statement.excluded.capabilities,
            "device": statement.excluded.device,
            "code_version": statement.excluded.code_version,
            "last_seen_at": func.now(),
        },
    )
    await db.execute(statement)


async def _touch(db: AsyncSession, worker_id: str) -> None:
    worker = await db.get(Worker, worker_id)
    if worker is not None:
        worker.last_seen_at = await queue.db_now(db)


def _candidate_file(settings: Settings, job: Job) -> Path | None:
    slug = job.params.get("candidate_list")
    if job.kind != "species" or not isinstance(slug, str) or not _SLUG.match(slug):
        return None
    return candidates.worker_path(settings.data_dir, slug)


async def _projection_file(db: AsyncSession, settings: Settings, job: Job) -> Path | None:
    """Gemeinsame Projektion der Erhebung für eine Strukturanalyse, falls angegeben."""
    raw = job.params.get("projection_id")
    if job.kind != "structure" or not raw:
        return None
    try:
        projection = await db.get(StructureProjection, uuid.UUID(str(raw)))
    except ValueError:
        return None
    if projection is None:
        return None
    return structure.projection_path(settings.data_dir, projection.file_key)


_digests: dict[tuple[str, int, int], str] = {}


def _file_digest(path: Path) -> str:
    """Prüfsumme einer Eingabedatei, zwischengespeichert nach Pfad, Größe und Änderungszeit."""
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    if key not in _digests:
        _digests[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    return _digests[key]


async def _example_photos(db: AsyncSession, job: Job) -> dict[str, Photo]:
    """Beispielfotos eines Erkennungsauftrags nach Vorlage, je Eingabename.

    Nur Fotos aus dem Projekt des Auftrags gelten."""
    raw = job.params.get("beispiele")
    if job.kind != "detection" or not isinstance(raw, list) or job.project_id is None:
        return {}
    wanted: dict[str, uuid.UUID] = {}
    for example in raw:
        try:
            wanted.setdefault(str(example["eingabe"]), uuid.UUID(str(example["foto"])))
        except (KeyError, TypeError, ValueError):
            continue
    photos = {
        p.id: p
        for p in await db.scalars(
            select(Photo).where(
                Photo.id.in_(set(wanted.values())), Photo.project_id == job.project_id
            )
        )
    }
    return {name: photos[pid] for name, pid in wanted.items() if pid in photos}


async def _input_file(
    db: AsyncSession, settings: Settings, job: Job, name: str
) -> tuple[Path, str]:
    if name.startswith("beispiel-"):
        example = (await _example_photos(db, job)).get(name)
        if example is None:
            raise SignedUrlError()
        return Storage(settings.data_dir).original_path(example.storage_key), example.media_type
    if name == "kandidaten":
        path = _candidate_file(settings, job)
        if path is None:
            raise SignedUrlError()
        return path, "application/json"
    if name == "projektion":
        projection = await _projection_file(db, settings, job)
        if projection is None or not projection.exists():
            raise SignedUrlError()
        return projection, "application/json"
    if name == "bild" and validation.link_of(job.params) is not None:
        found = await validation_run.input_image(db, settings, job)
        if found is None:
            raise SignedUrlError()
        return found[0], found[1]
    if name != "bild" or job.photo_id is None:
        raise SignedUrlError()
    photo = await db.get(Photo, job.photo_id)
    if photo is None:
        raise SignedUrlError()
    return Storage(settings.data_dir).original_path(photo.storage_key), photo.media_type


async def _validation_inputs(db: AsyncSession, settings: Settings, job: Job) -> list[InputFile]:
    """Eingaben eines Validierungsauftrags. Kontext aus Metadaten gibt es dabei nicht."""
    found = await validation_run.input_image(db, settings, job)
    if found is None:
        return []
    path, media_type, digest = found
    stat = await asyncio.to_thread(path.stat)
    inputs = [
        InputFile(
            name="bild",
            url=signing.input_path(settings, str(job.id), "bild"),
            sha256=digest or await asyncio.to_thread(_file_digest, path),
            media_type=media_type,
            size_bytes=stat.st_size,
        )
    ]
    candidate_file = _candidate_file(settings, job)
    if candidate_file is not None and await asyncio.to_thread(candidate_file.exists):
        inputs.append(
            InputFile(
                name="kandidaten",
                url=signing.input_path(settings, str(job.id), "kandidaten"),
                sha256=await asyncio.to_thread(_file_digest, candidate_file),
                media_type="application/json",
                size_bytes=(await asyncio.to_thread(candidate_file.stat)).st_size,
            )
        )
    return inputs


async def describe_claim(db: AsyncSession, settings: Settings, job: Job) -> ClaimedJob:
    inputs: list[InputFile] = []
    context: dict[str, Any] = {}
    if validation.link_of(job.params) is not None:
        inputs = await _validation_inputs(db, settings, job)
    if job.photo_id is not None:
        photo = await db.get(Photo, job.photo_id)
        if photo is not None:
            inputs.append(
                InputFile(
                    name="bild",
                    url=signing.input_path(settings, str(job.id), "bild"),
                    sha256=photo.storage_key,
                    media_type=photo.media_type,
                    size_bytes=photo.size_bytes,
                )
            )
            candidate_file = _candidate_file(settings, job)
            if candidate_file is not None and await asyncio.to_thread(candidate_file.exists):
                stat = await asyncio.to_thread(candidate_file.stat)
                inputs.append(
                    InputFile(
                        name="kandidaten",
                        url=signing.input_path(settings, str(job.id), "kandidaten"),
                        sha256=await asyncio.to_thread(_file_digest, candidate_file),
                        media_type="application/json",
                        size_bytes=stat.st_size,
                    )
                )
            projection_file = await _projection_file(db, settings, job)
            if projection_file is not None and await asyncio.to_thread(projection_file.exists):
                stat = await asyncio.to_thread(projection_file.stat)
                inputs.append(
                    InputFile(
                        name="projektion",
                        url=signing.input_path(settings, str(job.id), "projektion"),
                        sha256=await asyncio.to_thread(_file_digest, projection_file),
                        media_type="application/json",
                        size_bytes=stat.st_size,
                    )
                )
            for name, example in sorted((await _example_photos(db, job)).items()):
                inputs.append(
                    InputFile(
                        name=name,
                        url=signing.input_path(settings, str(job.id), name),
                        sha256=example.storage_key,
                        media_type=example.media_type,
                        size_bytes=example.size_bytes,
                    )
                )
            context = {
                "width": photo.width,
                "height": photo.height,
                "capture_kind": photo.capture_kind.value if photo.capture_kind else None,
                "geo": _geo_context(photo),
                "metadata": {k: photo.exif[k] for k in CONTEXT_METADATA if k in photo.exif},
            }
    return ClaimedJob(
        job_id=str(job.id),
        kind=job.kind,
        queue=job.queue.value,
        params=dict(job.params),
        seed=job.seed,
        attempt=job.attempts,
        lease_seconds=queue.LEASE_SECONDS,
        heartbeat_seconds=queue.HEARTBEAT_SECONDS,
        inputs=inputs,
        context=context,
    )


def _geo_context(photo: Photo) -> dict[str, Any]:
    """Georeferenz für den Worker, die Bodenauflösung neu aus der Transformation gerechnet.

    So arbeiten auch Fotos, die eine frühere Version mit anderer Rechnung abgelegt hat, mit der
    Auflösung, die Kronenflächen und Dichte verwenden."""
    geo = dict(photo.geo)
    try:
        info = GeoInfo.from_json(geo, photo.width, photo.height)
        if info is not None:
            geo["bodenaufloesung_m"] = round(info.ground_resolution_m(), 6)
    except Exception:
        return geo
    return geo


@router.post(
    "/claim",
    dependencies=[access(Access.WORKER)],
    responses={200: {"model": ClaimedJob}, 204: {"description": "Kein passender Auftrag"}},
)
async def claim_job(payload: ClaimRequest, db: DbSession, settings: AppSettings) -> Response:
    """Teilt den nächsten passenden Auftrag zu und wartet höchstens `wait_seconds` darauf."""
    if payload.protocol != PROTOKOLL_VERSION:
        raise ProtocolVersionError()
    caps = payload.capabilities
    deadline = time.monotonic() + payload.wait_seconds
    while True:
        await _register(db, caps)
        await queue.reap_expired(db)
        job = await queue.claim(
            db,
            queues=[Queue(q) for q in caps.queues],
            kinds=caps.kinds,
            worker_id=caps.worker_id,
            models=list(caps.models) if caps.models else None,
        )
        if job is not None:
            claimed = await describe_claim(db, settings, job)
            return JSONResponse(claimed.model_dump(mode="json"))
        await db.commit()
        if time.monotonic() >= deadline:
            return Response(status_code=204)
        await asyncio.sleep(POLL_SECONDS)


@router.post("/jobs/{job_id}/heartbeat", dependencies=[access(Access.WORKER)])
async def job_heartbeat(job_id: uuid.UUID, payload: Heartbeat, db: DbSession) -> HeartbeatReply:
    """Verlängert den Lease und meldet einen Abbruch zurück."""
    cancel = await queue.heartbeat(db, job_id, payload.worker_id, payload.progress)
    await _touch(db, payload.worker_id)
    return HeartbeatReply(cancel=cancel, lease_seconds=queue.LEASE_SECONDS)


async def _save(upload: UploadFile, storage: Storage, limit: int) -> tuple[Path, str, int]:
    target = storage.new_temp()
    digest = hashlib.sha256()
    written = 0
    with target.open("wb") as sink:
        while chunk := await upload.read(1024 * 1024):
            written += len(chunk)
            if written > limit:
                sink.close()
                target.unlink(missing_ok=True)
                raise FileTooLargeError()
            digest.update(chunk)
            sink.write(chunk)
    return target, digest.hexdigest(), written


@router.post("/jobs/{job_id}/result", dependencies=[access(Access.WORKER)])
async def job_result(
    job_id: uuid.UUID,
    db: DbSession,
    settings: AppSettings,
    result: Annotated[UploadFile | None, File(description="Ergebnis als JSON")] = None,
    files: Annotated[list[UploadFile] | None, File(description="Ergebnisdateien")] = None,
) -> SubmitReply:
    """Nimmt ein Ergebnis mit Dateien an. Wiederholte gleiche Lieferungen sind unschädlich."""
    if result is None:
        raise ResultInvalidError("fehlt")
    storage = Storage(settings.data_dir)
    uploads: dict[str, StoredFile] = {}
    try:
        raw = await result.read(RESULT_JSON_MAX_BYTES + 1)
        if len(raw) > RESULT_JSON_MAX_BYTES:
            raise FileTooLargeError()
        for upload in files or []:
            name = upload.filename or ""
            if not _FILE_NAME.match(name) or name in uploads:
                raise ResultInvalidError("name")
            path, sha, size = await _save(upload, storage, results.MAX_FILE_BYTES)
            media = await asyncio.to_thread(results.sniff_result_file, path)
            uploads[name] = StoredFile(name, path, sha, media or "", size)

        async def accept_and_commit() -> str:
            accepted = await results.accept(
                db, settings.data_dir, job_id, raw.decode("utf-8", "replace"), uploads, settings
            )
            await db.commit()
            return accepted

        status = await retry.after_deadlock(db, accept_and_commit)
    except ResultInvalidError as exc:
        if exc.context.get("commit"):
            await db.commit()
        raise
    finally:
        for item in uploads.values():
            item.path.unlink(missing_ok=True)
    return SubmitReply(status=status)


@router.post("/jobs/{job_id}/failure", dependencies=[access(Access.WORKER)], status_code=204)
async def job_failure(job_id: uuid.UUID, payload: Failure, db: DbSession) -> Response:
    """Meldet einen gescheiterten Versuch. Wiederholbare Fehler gehen mit Rückstellung zurück."""
    await queue.fail(
        db,
        job_id,
        payload.worker_id,
        error_class=payload.error_class,
        message=payload.message,
        retryable=payload.retryable,
    )
    return Response(status_code=204)


@router.post("/idle", dependencies=[access(Access.WORKER)], status_code=204)
async def worker_idle(payload: IdleReport, db: DbSession) -> Response:
    """Ein Worker meldet Leerlauf, bevor er sich beendet. Die GPU-Steuerung stoppt dann."""
    worker = await db.get(Worker, payload.worker_id)
    if worker is not None:
        now = await queue.db_now(db)
        worker.idle_reported_at = now
        worker.last_seen_at = now
    return Response(status_code=204)


@router.get(
    "/input/{job_id}/{name}",
    dependencies=[access(Access.SIGNED)],
    response_class=FileResponse,
)
async def job_input(
    job_id: uuid.UUID,
    name: str,
    db: DbSession,
    settings: AppSettings,
    expires: int = 0,
    sig: str = "",
) -> FileResponse:
    """Eingabe eines laufenden Auftrags über eine signierte, kurz gültige Adresse."""
    if not signing.verify(settings, str(job_id), name, expires, sig):
        raise SignedUrlError()
    job = await db.get(Job, job_id)
    if job is None or job.status is not JobStatus.RUNNING:
        raise SignedUrlError()
    path, media_type = await _input_file(db, settings, job, name)
    if not await asyncio.to_thread(path.exists):
        raise SignedUrlError()
    return FileResponse(path, media_type=media_type, headers={"cache-control": "no-store"})
