"""Projekte lesen, das Vorwissen je Projekt schalten und eine Kandidatenliste festlegen.
Anlegen folgt mit den Erhebungen."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import select

from feldblick import audit
from feldblick.analysis.species import PRIOR_TASK
from feldblick.db.models import CandidateList, Project, Queue
from feldblick.errors import NotFoundError, ValidationFailedError
from feldblick.jobs import queue
from feldblick.server.deps import (
    Access,
    ApiScope,
    CurrentPrincipal,
    DbSession,
    access,
    require_project,
    visible_project_ids,
)

router = APIRouter(prefix="/api/v1/projects", tags=["Projekte"])


class ProjectInfo(BaseModel):
    id: str
    name: str
    description: str
    default_license: str
    prior_enabled: bool
    candidate_list: str | None
    created_at: datetime


def project_info(project: Project, lists: dict[uuid.UUID, str] | None = None) -> ProjectInfo:
    listed = project.candidate_list_id
    return ProjectInfo(
        id=str(project.id),
        name=project.name,
        description=project.description,
        default_license=project.default_license,
        prior_enabled=project.prior_enabled,
        candidate_list=(lists or {}).get(listed) if listed else None,
        created_at=project.created_at,
    )


async def _list_slugs(db: DbSession) -> dict[uuid.UUID, str]:
    return {row.id: row.slug for row in await db.scalars(select(CandidateList))}


@router.get("", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def list_projects(principal: CurrentPrincipal, db: DbSession) -> list[ProjectInfo]:
    """Projekte, in denen das Konto Mitglied ist, für die Administration alle."""
    visible = await visible_project_ids(db, principal)
    query = select(Project).where(Project.archived.is_(False)).order_by(Project.name)
    if visible is not None:
        query = query.where(Project.id.in_(visible))
    lists = await _list_slugs(db)
    return [project_info(p, lists) for p in await db.scalars(query)]


@router.get("/{project_id}", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def get_project(
    project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> ProjectInfo:
    """Ein Projekt mit Standardlizenz, Einstellung für Vorwissen und festgelegter Liste."""
    await require_project(db, principal, project_id)
    project = await db.get(Project, project_id)
    if project is None:
        raise NotFoundError()
    return project_info(project, await _list_slugs(db))


class ProjectUpdate(BaseModel):
    prior_enabled: StrictBool | None = None
    candidate_list: str | None = Field(default=None, max_length=80)


class ProjectChange(BaseModel):
    project: ProjectInfo
    job_id: str | None


@router.patch("/{project_id}", dependencies=[access(Access.MANAGER, ApiScope.JOBS)])
async def update_project(
    project_id: uuid.UUID, payload: ProjectUpdate, principal: CurrentPrincipal, db: DbSession
) -> ProjectChange:
    """Schaltet das Vorwissen aus Standort und Jahreszeit für ein Projekt oder legt die
    Kandidatenliste der Artbestimmung fest.

    Nach dem Schalten des Vorwissens rechnet ein Auftrag des App-Workers die aktuellen
    Artvorschläge des Projekts mit oder ohne Vorwissen neu. Eine festgelegte Liste gilt für
    neue Bestimmungen, `null` gibt die Wahl wieder an die Bildzuordnung."""
    await require_project(db, principal, project_id)
    project = await db.get(Project, project_id)
    if project is None:
        raise NotFoundError()
    if "candidate_list" in payload.model_fields_set:
        if payload.prior_enabled is not None:
            raise ValidationFailedError(fields=["prior_enabled", "candidate_list"])
        return await _set_candidate_list(db, principal, project, payload.candidate_list)
    if payload.prior_enabled is None:
        raise ValidationFailedError(fields=["prior_enabled"])
    if payload.prior_enabled == project.prior_enabled:
        return ProjectChange(project=project_info(project, await _list_slugs(db)), job_id=None)
    before = {"prior_enabled": project.prior_enabled}
    project.prior_enabled = payload.prior_enabled
    job = await queue.enqueue(
        db,
        queue=Queue.APP,
        kind=PRIOR_TASK,
        params={"project_id": str(project.id)},
        priority=100,
        project_id=project.id,
        created_by=principal.account_id,
    )
    await audit.record(
        db,
        actor=principal.account_id,
        action="projekt.vorwissen_schalten",
        object_type="project",
        object_id=project.id,
        before=before,
        after={"prior_enabled": project.prior_enabled, "job_id": str(job.id)},
    )
    return ProjectChange(project=project_info(project, await _list_slugs(db)), job_id=str(job.id))


async def _set_candidate_list(
    db: DbSession, principal: CurrentPrincipal, project: Project, slug: str | None
) -> ProjectChange:
    lists = await _list_slugs(db)
    by_slug = {s: i for i, s in lists.items()}
    if slug is not None and slug not in by_slug:
        raise ValidationFailedError(fields=["candidate_list"])
    before = lists.get(project.candidate_list_id) if project.candidate_list_id else None
    if before != slug:
        project.candidate_list_id = by_slug[slug] if slug is not None else None
        await audit.record(
            db,
            actor=principal.account_id,
            action="projekt.kandidatenliste_festlegen",
            object_type="project",
            object_id=project.id,
            before={"kandidatenliste": before},
            after={"kandidatenliste": slug},
        )
    return ProjectChange(project=project_info(project, lists), job_id=None)
