"""Analysekette eines Fotos nach den Analysewegen.

Jeder Auftrag einer Kette trägt in `params` den Namen der Analyse (`pathway`) und
die Generation der Kette. Eine Korrektur der Bildzuordnung bricht offene Aufträge
der alten Generation ab und legt eine neue an. Abgeschlossene Ergebnisse bleiben
als Verlauf erhalten.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis.pathways import CaptureClass, Pathways, active
from feldblick.db.models import Job, JobStatus, Photo, Queue
from feldblick.jobs import queue

AUTOMATIC_GENERATION = 1
CAPTURE_KIND_PRIORITY = 50


async def enqueue_capture_kind(
    db: AsyncSession, photo: Photo, rules: Pathways | None = None
) -> Job:
    """Bildzuordnung als erster Auftrag eines Fotos, auf der CPU."""
    rules = rules or active()
    capture = rules.capture_kind
    params: dict[str, Any] = {"prompt_set": capture.prompt_set, "prompts": capture.prompts}
    if rules.species_lists.capture_kinds:
        # Das Motiv wählt die Kandidatenliste der Artbestimmung, siehe species_lists.
        params["subject_prompts"] = {
            name: list(subject.prompts) for name, subject in rules.species_lists.subjects.items()
        }
    return await queue.enqueue(
        db,
        queue=Queue.CPU,
        kind="capture_kind",
        params=params,
        priority=CAPTURE_KIND_PRIORITY,
        photo_id=photo.id,
        project_id=photo.project_id,
        created_by=photo.uploaded_by,
        idempotency_key=f"capture_kind:{photo.id}",
    )


async def _enqueue_step(
    db: AsyncSession,
    photo: Photo,
    name: str,
    rules: Pathways,
    generation: int,
    parent_id: uuid.UUID | None,
    created_by: uuid.UUID | None,
    key_suffix: str = "",
) -> Job:
    analysis = rules.analyses[name]
    params = {**analysis.params, "pathway": name, "generation": generation}
    if analysis.kind == "detection":
        from feldblick.analysis import objects

        object_set = str(analysis.params.get("object_set"))
        params |= objects.active().sets[object_set].job_params(object_set)
    if analysis.kind == "species":
        from feldblick.analysis import species_lists

        params |= (await species_lists.choose(db, rules.species_lists, photo)).params()
    if analysis.kind == "habitat":
        params |= {
            "prompt_set": rules.habitat.prompt_set,
            "prompts": {k: list(v) for k, v in rules.habitat.prompts.items()},
        }
    if analysis.kind == "structure":
        from feldblick.analysis.structure import latest_projection

        shared = await latest_projection(db, photo.survey_id)
        if shared is not None:
            params["projection_id"] = str(shared.id)
            params["projection_encoder"] = shared.encoder
            if shared.params.get("cluster_geteilt"):
                params["shared_clusters"] = True
    return await queue.enqueue(
        db,
        queue=Queue(analysis.queue),
        kind=analysis.kind,
        params=params,
        priority=analysis.priority,
        photo_id=photo.id,
        project_id=photo.project_id,
        parent_id=parent_id,
        created_by=created_by,
        idempotency_key=f"pathway:{photo.id}:{generation}:{name}{key_suffix}",
    )


async def start(
    db: AsyncSession,
    photo: Photo,
    capture_kind: CaptureClass,
    *,
    generation: int,
    parent_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
    rules: Pathways | None = None,
) -> list[Job]:
    """Legt die Analysen des Analysewegs für die Aufnahmeart an."""
    rules = rules or active()
    return [
        await _enqueue_step(db, photo, name, rules, generation, parent_id, created_by)
        for name in rules.pathways[capture_kind]
    ]


async def next_generation(db: AsyncSession, photo_id: uuid.UUID) -> int:
    current = await db.scalar(
        select(func.max(cast(Job.params["generation"].astext, Integer))).where(
            Job.photo_id == photo_id, Job.params.has_key("generation")
        )
    )
    return int(current or 0) + 1


async def cancel_open(db: AsyncSession, photo_id: uuid.UUID) -> list[uuid.UUID]:
    """Bricht wartende und laufende Aufträge der Analysekette eines Fotos ab."""
    open_jobs = (
        await db.scalars(
            select(Job.id).where(
                Job.photo_id == photo_id,
                Job.params.has_key("pathway"),
                Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)),
            )
        )
    ).all()
    for job_id in open_jobs:
        await queue.cancel(db, job_id)
    return list(open_jobs)


async def after_success(db: AsyncSession, job: Job) -> list[Job]:
    """Legt nach erfolgreichem Abschluss die Folgeanalysen derselben Generation an."""
    follow_ups = await _follow_ups(db, job)
    await queue.finished(db, job)
    return follow_ups


async def _follow_ups(db: AsyncSession, job: Job) -> list[Job]:
    name = job.params.get("pathway")
    if not name or job.photo_id is None:
        return []
    rules = active()
    analysis = rules.analyses.get(str(name))
    if analysis is None or not analysis.then:
        return []
    photo = await db.get(Photo, job.photo_id)
    if photo is None:
        return []
    generation = int(job.params.get("generation", AUTOMATIC_GENERATION))
    # Manuell angeforderte Analysen erhalten eigene Folgeaufträge je Lauf.
    suffix = f":{job.id}" if job.params.get("manuell") else ""
    return [
        await _enqueue_step(db, photo, follow, rules, generation, job.id, job.created_by, suffix)
        for follow in analysis.then
    ]
