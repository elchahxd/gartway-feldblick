"""Liste sensibler Taxa in der Verwaltung, von Hand oder aus einer Datei mit Quelle und Lizenz."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, File, Form, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from feldblick import audit
from feldblick.db.models import SensitiveTaxon, Taxon
from feldblick.errors import NotFoundError, SensitiveTaxonPresentError, ValidationFailedError
from feldblick.server.deps import Access, CurrentPrincipal, DbSession, access
from feldblick.server.inputs import MAX_ID
from feldblick.taxa import sensitive

router = APIRouter(prefix="/api/v1/admin", tags=["Verwaltung"])

FIELD_OF = {"lizenz_nicht_offen": "license", "quelle_fehlt": "source"}


class SensitiveInfo(BaseModel):
    id: str
    taxon_id: int
    gbif_key: int | None
    canonical_name: str
    name_de: str | None
    name_en: str | None
    origin: str
    source: str
    license: str | None
    note: str | None
    created_at: datetime


class SensitiveAdd(BaseModel):
    """Ein Taxon nach Namen oder GBIF-Schlüssel, mit einer kurzen Begründung."""

    name: str | None = Field(default=None, max_length=300)
    gbif_key: int | None = Field(default=None, ge=1, le=MAX_ID)
    note: str | None = Field(default=None, max_length=300)


class SensitiveImported(BaseModel):
    added: list[str]
    kept: list[str]
    unknown: list[str]


def sensitive_info(entry: SensitiveTaxon, taxon: Taxon) -> SensitiveInfo:
    return SensitiveInfo(
        id=str(entry.id),
        taxon_id=taxon.id,
        gbif_key=taxon.gbif_key,
        canonical_name=taxon.canonical_name,
        name_de=taxon.name_de,
        name_en=taxon.name_en,
        origin=entry.origin,
        source=entry.source,
        license=entry.license,
        note=entry.note,
        created_at=entry.created_at,
    )


@router.get("/sensitive-taxa", dependencies=[access(Access.ADMIN)])
async def list_sensitive(db: DbSession) -> list[SensitiveInfo]:
    """Alle sensiblen Taxa der Instanz nach Namen."""
    rows = await db.execute(
        select(SensitiveTaxon, Taxon)
        .join(Taxon, Taxon.id == SensitiveTaxon.taxon_id)
        .order_by(Taxon.canonical_name)
    )
    return [sensitive_info(entry, taxon) for entry, taxon in rows]


@router.post("/sensitive-taxa", status_code=201, dependencies=[access(Access.ADMIN)])
async def add_sensitive(
    payload: SensitiveAdd, principal: CurrentPrincipal, db: DbSession
) -> SensitiveInfo:
    """Nimmt ein bekanntes Taxon von Hand in die Liste auf."""
    entry = sensitive.Entry(
        " ".join(payload.name.split()) if payload.name else None, payload.gbif_key
    )
    if entry.name is None and entry.gbif_key is None:
        raise ValidationFailedError(fields=["name", "gbif_key"])
    taxon = await sensitive.find(db, entry)
    if taxon is None:
        raise ValidationFailedError(fields=["name" if entry.name else "gbif_key"])
    note = " ".join(payload.note.split()) if payload.note else None
    added = await sensitive.add(
        db,
        taxon,
        origin=sensitive.HAND,
        source="",
        license=None,
        note=note or None,
        actor=principal.account_id,
    )
    if added is None:
        raise SensitiveTaxonPresentError()
    await audit.record(
        db,
        actor=principal.account_id,
        action="sensibel.aufnehmen",
        object_type="taxon",
        object_id=None,
        after={"taxon": taxon.canonical_name},
    )
    return sensitive_info(added, taxon)


@router.post("/sensitive-taxa/import", dependencies=[access(Access.ADMIN)])
async def import_sensitive(
    principal: CurrentPrincipal,
    db: DbSession,
    file: Annotated[UploadFile, File(description="JSON oder CSV mit name oder gbif_key")],
    source: Annotated[str, Form(max_length=300)],
    license: Annotated[str, Form(max_length=40)],
) -> SensitiveImported:
    """Übernimmt eine Liste aus einer Datei. Unbekannte Taxa nennt die Antwort."""
    content = await file.read(sensitive.MAX_BYTES + 1)
    try:
        entries = sensitive.parse(content, file.filename or "liste.csv")
        result = await sensitive.import_entries(
            db, entries, source=source, license=license, actor=principal.account_id
        )
    except sensitive.ListError as error:
        raise ValidationFailedError(fields=[FIELD_OF.get(error.code, "file")]) from None
    await audit.record(
        db,
        actor=principal.account_id,
        action="sensibel.einlesen",
        object_type="taxon",
        object_id=None,
        after={
            "quelle": " ".join(source.split()),
            "lizenz": license,
            "aufgenommen": len(result.added),
            "unbekannt": len(result.unknown),
        },
    )
    return SensitiveImported(added=result.added, kept=result.kept, unknown=result.unknown)


@router.delete("/sensitive-taxa/{entry_id}", status_code=204, dependencies=[access(Access.ADMIN)])
async def remove_sensitive(
    entry_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> Response:
    """Nimmt ein Taxon aus der Liste. Bereits erstellte Exporte bleiben, wie sie sind."""
    entry = await db.get(SensitiveTaxon, entry_id)
    if entry is None:
        raise NotFoundError()
    taxon = await db.get(Taxon, entry.taxon_id)
    await sensitive.remove(db, entry)
    await audit.record(
        db,
        actor=principal.account_id,
        action="sensibel.entfernen",
        object_type="taxon",
        object_id=None,
        before={"taxon": taxon.canonical_name if taxon else None},
    )
    return Response(status_code=204)
