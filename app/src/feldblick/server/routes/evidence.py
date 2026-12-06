"""Einzelne Belege mit Quelle, Zitierweise, Lizenz, Abrufzeit, Prüfsumme und Inhalt."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from feldblick import evidence
from feldblick.analysis import description as image_description
from feldblick.db.models import Evidence, HabitatContext, SpeciesPrediction
from feldblick.errors import NotFoundError
from feldblick.server.deps import (
    Access,
    ApiScope,
    CurrentPrincipal,
    DbSession,
    access,
    require_project,
)
from feldblick.server.routes.photos import load_photo

router = APIRouter(prefix="/api/v1", tags=["Belege"])


@router.get("/evidence/{evidence_id}", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def get_evidence(
    evidence_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> dict[str, Any]:
    """Ein Beleg. Belege eines Projekts sehen nur dessen Mitglieder."""
    row = await db.get(Evidence, evidence_id)
    if row is None:
        raise NotFoundError()
    if row.project_id is not None:
        await require_project(db, principal, row.project_id)
    return evidence.as_json(row) | {
        "content": row.content,
        "project_id": str(row.project_id) if row.project_id else None,
        "photo_id": str(row.photo_id) if row.photo_id else None,
    }


@router.get(
    "/photos/{photo_id}/image-description",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
)
async def photo_image_description(
    photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> dict[str, Any] | None:
    """Die neueste Bildbeschreibung eines Fotos durch ein Bild-Sprach-Modell.

    Sie ist automatisch erstellt und ungeprüft. Ohne Beschreibung ist die Antwort `null`."""
    photo = await load_photo(db, principal, photo_id)
    row = (await image_description.current(db, [photo.id])).get(photo.id)
    return image_description.as_json(row) if row is not None else None


@router.get("/photos/{photo_id}/evidence", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def photo_evidence(
    photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> list[dict[str, Any]]:
    """Alle Belege eines Fotos: eigene, die des Vorwissens und die des Kontexts.

    Jeder Beleg erscheint einmal, mit dem Hinweis, wofür er verwendet wurde."""
    photo = await load_photo(db, principal, photo_id)
    uses: dict[str, set[str]] = {}

    def note(ids: list[Any], use: str) -> None:
        for item in ids:
            uses.setdefault(str(item), set()).add(use)

    own = await db.scalars(select(Evidence.id).where(Evidence.photo_id == photo.id))
    note(list(own), "foto")
    for params in await db.scalars(
        select(SpeciesPrediction.params).where(
            SpeciesPrediction.photo_id == photo.id, SpeciesPrediction.current.is_(True)
        )
    ):
        note(list((params.get("vorwissen") or {}).get("belege", [])), "vorwissen")
    for ids in await db.scalars(
        select(HabitatContext.evidence_ids).where(
            HabitatContext.photo_id == photo.id, HabitatContext.current.is_(True)
        )
    ):
        note(list(ids), "kontext")
    rows = await evidence.load(db, list(uses))
    return sorted(
        (row | {"uses": sorted(uses[row["id"]])} for row in rows),
        key=lambda row: (row["kind"], row["retrieved_at"]),
    )
