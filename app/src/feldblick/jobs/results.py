"""Übernahme von Ergebnissen der Analyse-Worker.

Ein Ergebnis wird gegen die Schemata des Protokolls geprüft, bevor es in die
Fachtabellen geht. Dateien werden am Inhalt erkannt und unter
`DATA_DIR/ergebnisse/<auftrag>/` abgelegt. Jede Analyseart trägt sich mit einer
Übernahmefunktion ein. Ein Ergebnis wird genau einmal übernommen. Dieselbe
Lieferung ein zweites Mal ergibt `bereits_uebernommen`, ein abweichendes Ergebnis
einen Konflikt.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.db.models import Job, JobStatus
from feldblick.errors import (
    DuplicateResultError,
    JobCancelledConflictError,
    LeaseLostError,
    ResultInvalidError,
)
from feldblick.jobs import queue
from feldblick.validation.workflows import link_of as validation_link
from feldblick_protokoll import ResultEnvelope

MAX_FILE_BYTES = 256 * 1024 * 1024
MAGIC = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\x93NUMPY": "application/x-npy",
}


@dataclass(frozen=True)
class StoredFile:
    name: str
    path: Path
    sha256: str
    media_type: str
    size_bytes: int


ResultHandler = Callable[
    [AsyncSession, Job, ResultEnvelope, dict[str, StoredFile]], Awaitable[None]
]
HANDLERS: dict[str, ResultHandler] = {}


def handles(kind: str) -> Callable[[ResultHandler], ResultHandler]:
    """Trägt die Übernahmefunktion einer Analyseart ein."""

    def register(handler: ResultHandler) -> ResultHandler:
        HANDLERS[kind] = handler
        return handler

    return register


def _load_handlers() -> None:
    """Trägt die Übernahmefunktionen der Analysearten ein."""
    import feldblick.analysis.capture
    import feldblick.analysis.crowns
    import feldblick.analysis.description
    import feldblick.analysis.detections
    import feldblick.analysis.habitat
    import feldblick.analysis.species
    import feldblick.analysis.structure  # noqa: F401


def result_dir(data_dir: Path, job_id: Any) -> Path:
    return data_dir / "ergebnisse" / str(job_id)


def sniff_result_file(path: Path) -> str | None:
    with path.open("rb") as handle:
        head = handle.read(16)
    for magic, media_type in MAGIC.items():
        if head.startswith(magic):
            return media_type
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.lstrip()[:1] in (b"{", b"["):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return "application/json"
    return None


def digest(raw: dict[str, Any], files: dict[str, str]) -> str:
    """Fingerabdruck einer Lieferung aus Ergebnis und Prüfsummen der Dateien."""
    content = json.dumps({"ergebnis": raw, "dateien": files}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _referenced(envelope: ResultEnvelope) -> set[str]:
    files = getattr(envelope.payload, "files", None)
    return set(files.values()) if isinstance(files, dict) else set()


def claimed_worker(raw_json: str) -> str | None:
    """Worker, den eine Lieferung nennt, auch wenn sie sonst nicht dem Schema entspricht."""
    try:
        raw = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return None
    worker_id = raw.get("worker_id") if isinstance(raw, dict) else None
    return worker_id if isinstance(worker_id, str) else None


def parse(raw_json: str) -> tuple[ResultEnvelope, dict[str, Any]]:
    try:
        raw = json.loads(raw_json)
        envelope = ResultEnvelope.model_validate(raw)
    except (json.JSONDecodeError, ValidationError, TypeError):
        raise ResultInvalidError("schema") from None
    return envelope, envelope.model_dump(mode="json", exclude={"worker_id"})


def check_files(envelope: ResultEnvelope, uploads: dict[str, StoredFile]) -> None:
    if set(envelope.files) != set(uploads):
        raise ResultInvalidError("dateien")
    if not _referenced(envelope) <= set(envelope.files):
        raise ResultInvalidError("verweis")
    for stored in uploads.values():
        if stored.media_type == "":
            raise ResultInvalidError("dateityp")


async def accept(
    db: AsyncSession,
    data_dir: Path,
    job_id: Any,
    raw_json: str,
    uploads: dict[str, StoredFile],
    settings: Settings | None = None,
) -> str:
    """Übernimmt ein Ergebnis. Liefert `uebernommen` oder `bereits_uebernommen`.

    Ein ungültiges Ergebnis des Workers, dem der Auftrag zugeteilt ist, zählt als gescheiterter
    Versuch. Der Aufrufer muss die Sitzung dann trotz Fehler festschreiben (siehe
    `ResultInvalidError.context`). Ein ungültiges Ergebnis eines anderen Workers ändert den
    Auftrag nicht."""
    _load_handlers()
    job = await queue.lock(db, job_id)
    try:
        envelope, raw = parse(raw_json)
    except ResultInvalidError:
        if job.status is JobStatus.RUNNING and claimed_worker(raw_json) == job.worker_id:
            await queue.record_failure(
                db, job, error_class="ergebnis_ungueltig", message="Schema", retryable=True
            )
            raise ResultInvalidError("schema", commit=True) from None
        raise
    fingerprint = digest(raw, {name: f.sha256 for name, f in sorted(uploads.items())})
    if job.status is JobStatus.SUCCEEDED:
        if job.result_digest == fingerprint:
            return "bereits_uebernommen"
        raise DuplicateResultError()
    if job.status is JobStatus.CANCELLED:
        raise JobCancelledConflictError()
    if job.status is not JobStatus.RUNNING or job.worker_id != envelope.worker_id:
        raise LeaseLostError()
    try:
        if envelope.payload.kind != job.kind:
            raise ResultInvalidError("art")
        check_files(envelope, uploads)
    except ResultInvalidError as exc:
        await queue.record_failure(
            db, job, error_class="ergebnis_ungueltig", message=exc.detail or "", retryable=True
        )
        raise ResultInvalidError(exc.detail, commit=True) from None

    target = result_dir(data_dir, job.id)
    target.mkdir(parents=True, exist_ok=True)
    stored: dict[str, StoredFile] = {}
    for name, item in uploads.items():
        final = target / name
        # Die hochgeladene Datei bleibt bis zum Ende der Anfrage liegen. So lässt sich die Annahme
        # nach einer Verklemmung der Datenbank wiederholen.
        final.unlink(missing_ok=True)
        try:
            os.link(item.path, final)
        except OSError:
            shutil.copyfile(item.path, final)
        stored[name] = StoredFile(name, final, item.sha256, item.media_type, item.size_bytes)
    try:
        if settings is not None and validation_link(job.params) is not None:
            from feldblick.validation.run import collect

            await collect(db, settings, job, envelope, stored)
        else:
            handler = HANDLERS.get(job.kind)
            if handler is not None:
                await handler(db, job, envelope, stored)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    now = await queue.db_now(db)
    job.status = JobStatus.SUCCEEDED
    job.finished_at = now
    job.lease_until = None
    job.progress = 1.0
    job.result = raw | {"dateien": {n: f.sha256 for n, f in stored.items()}}
    job.result_digest = fingerprint
    job.model_versions = {envelope.model.name: envelope.model.revision}
    job.code_version = envelope.code_version
    job.gpu_seconds = envelope.gpu_seconds if job.queue.value == "GPU" else 0.0
    await db.flush()
    from feldblick.analysis import chain

    await chain.after_success(db, job)
    return "uebernommen"
