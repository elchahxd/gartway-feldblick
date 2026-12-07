"""Personen und Kennzeichen in Fotos für öffentliche Ansichten unkenntlich machen.

Eine Freigabe reiht für jedes Foto der Erhebung eine Erkennung mit dem Objektsatz
`privatsphaere` ein (Open-Vocabulary-Erkennung mit Beschreibungen für Personen, Gesichter und
Kennzeichen). Kommt ein Foto später in eine aktiv freigegebene Erhebung oder verliert es die
interne Lizenz, folgt sein Auftrag sofort. Erst wenn die Erkennung für ein Foto abgeschlossen
ist, liefert die öffentliche Ansicht das Foto aus, und zwar als neu geschriebenes WebP ohne
Metadaten, in dem jeder erkannte Rahmen großzügig verwischt und vergröbert ist. Das Original
und die internen Vorschaubilder bleiben unverändert.

Die Schwelle liegt bewusst niedrig. Ein verwischter Grashalm stört weniger als eine erkennbare
Person.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageFilter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis import objects
from feldblick.db.models import Detection, Job, JobStatus, Photo, Queue, SurveyShare
from feldblick.export.texts import INTERNAL
from feldblick.jobs import queue

PRIVACY_SET = objects.PRIVACY_SET
PRIORITY = 90
MARGIN = 0.15
PUBLIC_EDGE = 1280


@dataclass(frozen=True)
class State:
    """Stand der Erkennung für ein Foto: `bereit`, `wartet` oder `fehlgeschlagen`."""

    status: str
    job_id: uuid.UUID | None = None


async def latest_job(db: AsyncSession, photo_id: uuid.UUID) -> Job | None:
    return await db.scalar(
        select(Job)
        .where(
            Job.photo_id == photo_id,
            Job.kind == "detection",
            Job.params["object_set"].astext == PRIVACY_SET,
        )
        .order_by(Job.created_at.desc())
        .limit(1)
    )


async def state(db: AsyncSession, photo_id: uuid.UUID) -> State:
    job = await latest_job(db, photo_id)
    if job is None or job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        return State("wartet", job.id if job else None)
    if job.status == JobStatus.SUCCEEDED:
        return State("bereit", job.id)
    return State("fehlgeschlagen", job.id)


async def ensure_jobs(
    db: AsyncSession, photos: list[Photo], created_by: uuid.UUID | None
) -> list[Job]:
    """Reiht die Erkennung für jedes Foto ein, das noch keine laufende oder fertige hat."""
    known = objects.active().sets.get(PRIVACY_SET)
    if known is None:
        return []
    jobs: list[Job] = []
    for photo in photos:
        current = await state(db, photo.id)
        if current.status in ("bereit", "wartet") and current.job_id is not None:
            continue
        jobs.append(
            await queue.enqueue(
                db,
                queue=Queue.GPU,
                kind="detection",
                params=known.job_params(PRIVACY_SET) | {"pathway": "privatsphaere"},
                priority=PRIORITY,
                photo_id=photo.id,
                project_id=photo.project_id,
                created_by=created_by,
            )
        )
    return jobs


async def lock_survey(db: AsyncSession, survey_id: uuid.UUID) -> None:
    """Hält Freigaben und neue Fotos einer Erhebung bis zum Ende der Transaktion an.

    Freigabe, Upload und Lizenzänderung prüfen danach Freigaben und Aufträge. Wer zuerst sperrt,
    schreibt zuerst, der andere sieht danach dessen Freigabe, Foto oder Auftrag. So bekommt jedes
    freigabefähige Foto genau einen Auftrag, auch wenn zwei Freigaben gleichzeitig entstehen."""
    await db.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(f"freigabe:{survey_id}", 0)))
    )


async def ensure_for_shared(
    db: AsyncSession, photos: list[Photo], created_by: uuid.UUID | None
) -> list[Job]:
    """Reiht die Erkennung für Fotos ein, die in einer aktiv freigegebenen Erhebung
    freigabefähig sind, also nicht intern lizenziert."""
    by_survey: dict[uuid.UUID, list[Photo]] = {}
    for photo in photos:
        if photo.survey_id is not None and photo.license != INTERNAL:
            by_survey.setdefault(photo.survey_id, []).append(photo)
    jobs: list[Job] = []
    for survey_id in sorted(by_survey):
        await lock_survey(db, survey_id)
        shared = await db.scalar(
            select(SurveyShare.id)
            .where(SurveyShare.survey_id == survey_id, SurveyShare.revoked_at.is_(None))
            .limit(1)
        )
        if shared is not None:
            jobs += await ensure_jobs(db, by_survey[survey_id], created_by)
    return jobs


async def boxes(db: AsyncSession, photo_id: uuid.UUID, job_id: uuid.UUID) -> list[list[float]]:
    """Rahmen der Erkennung in Pixeln des Fotos, ab der Mindestwahrscheinlichkeit des Satzes."""
    known = objects.active().sets.get(PRIVACY_SET)
    floor = known.min_score if known else 0.05
    rows = await db.scalars(
        select(Detection).where(
            Detection.photo_id == photo_id,
            Detection.job_id == job_id,
            Detection.object_set == PRIVACY_SET,
        )
    )
    return [list(r.bbox) for r in rows if (r.probability or r.score or 0.0) >= floor]


def obscure(image: Image.Image, frames: list[list[float]], scale: float) -> Image.Image:
    """Verwischt und vergröbert jeden Rahmen mit Rand. Die Rahmen gelten in Pixeln des Fotos."""
    result = image.convert("RGB")
    width, height = result.size
    for x0, y0, x1, y1 in frames:
        pad_x, pad_y = (x1 - x0) * MARGIN, (y1 - y0) * MARGIN
        box = (
            max(0, int((x0 - pad_x) * scale)),
            max(0, int((y0 - pad_y) * scale)),
            min(width, int((x1 + pad_x) * scale) + 1),
            min(height, int((y1 + pad_y) * scale) + 1),
        )
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            continue
        part = result.crop(box)
        cells = max(1, min(part.size) // 8)
        coarse = part.resize(
            (max(1, part.width // cells), max(1, part.height // cells)),
            Image.Resampling.BILINEAR,
        ).resize(part.size, Image.Resampling.NEAREST)
        result.paste(coarse.filter(ImageFilter.GaussianBlur(max(2, cells // 2))), box[:2])
    return result


def public_file(target: Path, source: Path, photo: Photo, frames: list[list[float]]) -> Path:
    """Schreibt das öffentliche Bild einmal je Erkennung und liefert den Pfad.

    Das Bild entsteht aus dem mittleren Vorschaubild und wird ohne EXIF, XMP und ICC neu
    gespeichert."""
    if target.exists():
        return target
    with Image.open(source) as opened:
        opened.load()
        image = opened.copy()
    image.thumbnail((PUBLIC_EDGE, PUBLIC_EDGE), Image.Resampling.LANCZOS)
    scale = image.width / photo.width if photo.width else 1.0
    clean = obscure(image, frames, scale)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".teil")
    clean.save(partial, "WEBP", quality=80, method=4)
    partial.replace(target)
    return target
