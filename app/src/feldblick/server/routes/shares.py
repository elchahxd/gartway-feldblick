"""Öffentliche Freigabe einer Erhebung als Leseansicht.

Die Projektleitung legt eine Freigabe an und erhält einmal eine Adresse mit zufälligem Zugang.
Gespeichert ist nur dessen Hash. Die Leseansicht nennt Erhebung, Artenliste und Fotos mit
Lizenz und Urheber. Sie enthält keine EXIF-Angaben, keine Dateinamen, keine Konten und keine
Kommentare. Kommt in der Erhebung ein sensibles Taxon vor, stehen alle Orte als Mitte einer
Rasterzelle der Größe `sensitive_grid_degrees`, und das Gebiet entfällt, wie im Export.

Fotos liefert die Leseansicht erst aus, wenn die Erkennung von Personen und Kennzeichen für sie
abgeschlossen ist, dann als neu geschriebenes WebP mit unkenntlich gemachten Stellen. Fotos mit der
Lizenz `intern` erscheinen wie im Export ohne Bild.
"""

from __future__ import annotations

import json
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select

from feldblick import audit
from feldblick.analysis.species import instance_settings
from feldblick.config import hash_token, to_local
from feldblick.db.models import Photo, Project, Survey, SurveyShare, Taxon
from feldblick.errors import NotFoundError
from feldblick.export.collect import Place
from feldblick.export.texts import INTERNAL
from feldblick.photos import privacy
from feldblick.server.deps import (
    Access,
    ApiScope,
    AppSettings,
    CurrentPrincipal,
    DbSession,
    access,
    one_time_secret,
)
from feldblick.server.routes.composition import load_survey
from feldblick.server.routes.photos import storage_for
from feldblick.summary.package import tally_taxa
from feldblick.taxa import sensitive

router = APIRouter(prefix="/api/v1", tags=["Freigabe"])

PUBLIC_PATH = "/oeffentlich/"


class ShareCreated(BaseModel):
    id: str
    survey_id: str
    path: str
    created_at: datetime
    privacy_jobs: int


class ShareInfo(BaseModel):
    id: str
    survey_id: str
    created_at: datetime
    revoked_at: datetime | None


class PublicPlace(BaseModel):
    lon: float
    lat: float
    uncertainty_m: float | None
    generalized: bool


class PublicPhoto(BaseModel):
    id: str
    number: int
    captured_on: str | None
    license: str
    creator: str | None
    place: PublicPlace | None
    image: str


class PublicTaxon(BaseModel):
    canonical_name: str
    name_de: str | None
    name_en: str | None
    family: str | None
    photos: int
    confirmed: bool
    sensitive: bool


class PublicSurvey(BaseModel):
    name: str
    description: str
    method: str
    start_date: str | None
    end_date: str | None
    license: str
    photos: list[PublicPhoto]
    taxa: list[PublicTaxon]
    generalized: bool
    grid_degrees: float | None
    area: dict[str, Any] | None


def share_info(row: SurveyShare) -> ShareInfo:
    return ShareInfo(
        id=str(row.id),
        survey_id=str(row.survey_id),
        created_at=row.created_at,
        revoked_at=row.revoked_at,
    )


@router.post(
    "/surveys/{survey_id}/shares",
    status_code=201,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def create_share(
    survey_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> ShareCreated:
    """Legt eine Freigabe an. Die Adresse steht nur in dieser Antwort.

    Für jedes Foto ohne Erkennung von Personen und Kennzeichen reiht sie einen Auftrag ein."""
    survey = await load_survey(db, principal, survey_id)
    await privacy.lock_survey(db, survey.id)
    token = secrets.token_urlsafe(24)
    row = SurveyShare(
        survey_id=survey.id, token_hash=hash_token(token), created_by=principal.account_id
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    photos = list(
        await db.scalars(
            select(Photo).where(Photo.survey_id == survey.id, Photo.license != INTERNAL)
        )
    )
    jobs = await privacy.ensure_jobs(db, photos, principal.account_id)
    await audit.record(
        db,
        actor=principal.account_id,
        action="freigabe.anlegen",
        object_type="survey",
        object_id=survey.id,
        after={"freigabe": str(row.id), "auftraege": len(jobs)},
    )
    one_time_secret(share_info(row))
    return ShareCreated(
        id=str(row.id),
        survey_id=str(survey.id),
        path=f"{PUBLIC_PATH}{token}",
        created_at=row.created_at,
        privacy_jobs=len(jobs),
    )


@router.get("/surveys/{survey_id}/shares", dependencies=[access(Access.MANAGER, ApiScope.READ)])
async def list_shares(
    survey_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> list[ShareInfo]:
    """Freigaben der Erhebung ohne Zugang, die neueste zuerst."""
    survey = await load_survey(db, principal, survey_id)
    rows = await db.scalars(
        select(SurveyShare)
        .where(SurveyShare.survey_id == survey.id)
        .order_by(SurveyShare.created_at.desc())
    )
    return [share_info(r) for r in rows]


@router.delete(
    "/shares/{share_id}", status_code=204, dependencies=[access(Access.MANAGER, ApiScope.JOBS)]
)
async def revoke_share(share_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> Response:
    """Widerruft eine Freigabe. Die Adresse antwortet danach mit 404."""
    row = await db.get(SurveyShare, share_id)
    if row is None:
        raise NotFoundError()
    survey = await load_survey(db, principal, row.survey_id)
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        await audit.record(
            db,
            actor=principal.account_id,
            action="freigabe.widerrufen",
            object_type="survey",
            object_id=survey.id,
            before={"freigabe": str(row.id)},
        )
    return Response(status_code=204)


async def _active(db: DbSession, token: str) -> SurveyShare:
    if not 16 <= len(token) <= 64:
        raise NotFoundError()
    row = await db.scalar(select(SurveyShare).where(SurveyShare.token_hash == hash_token(token)))
    if row is None or row.revoked_at is not None:
        raise NotFoundError()
    return row


@router.get("/public/{token}", dependencies=[access(Access.PUBLIC)])
async def public_survey(token: str, db: DbSession) -> PublicSurvey:
    """Leseansicht einer freigegebenen Erhebung ohne Anmeldung.

    Wie alle Antworten der Schnittstelle wird sie nicht zwischengespeichert, ein Widerruf gilt
    sofort."""
    return await load_public_survey(db, await _active(db, token))


async def load_public_survey(db: DbSession, share: SurveyShare) -> PublicSurvey:
    survey = await db.get(Survey, share.survey_id)
    if survey is None:
        raise NotFoundError()
    project = await db.get(Project, survey.project_id)
    rows = list(
        await db.execute(
            select(Photo, func.ST_X(Photo.location), func.ST_Y(Photo.location))
            .where(Photo.survey_id == survey.id)
            .order_by(Photo.captured_at.nulls_last(), Photo.created_at, Photo.id)
        )
    )
    photos = [r[0] for r in rows]
    confirmed, proposed = await tally_taxa(db, photos)
    ids = set(confirmed) | set(proposed)
    taxa = {t.id: t for t in await db.scalars(select(Taxon).where(Taxon.id.in_(ids)))}
    generalized = await sensitive.protection_required(
        db, select(Photo.id).where(Photo.survey_id == survey.id)
    )
    grid = (await instance_settings(db)).sensitive_grid_degrees
    area = None
    if not generalized and survey.area is not None:
        raw = await db.scalar(func.ST_AsGeoJSON(survey.area, 6))
        area = json.loads(raw) if raw else None
    items: list[PublicPhoto] = []
    for number, (photo, lon, lat) in enumerate(rows, start=1):
        place = None
        if lon is not None and lat is not None:
            found = Place(float(lon), float(lat), photo.location_accuracy_m)
            found = found.generalize(grid) if generalized else found
            place = PublicPlace(
                lon=round(found.lon, 6),
                lat=round(found.lat, 6),
                uncertainty_m=found.uncertainty_m,
                generalized=found.generalized,
            )
        items.append(
            PublicPhoto(
                id=str(photo.id),
                number=number,
                captured_on=to_local(photo.captured_at).date().isoformat()
                if photo.captured_at
                else None,
                license=photo.license,
                creator=photo.creator,
                place=place,
                image="intern"
                if photo.license == INTERNAL
                else (await privacy.state(db, photo.id)).status,
            )
        )
    listed = [
        PublicTaxon(
            canonical_name=taxa[key].canonical_name,
            name_de=taxa[key].name_de,
            name_en=taxa[key].name_en,
            family=taxa[key].family,
            photos=len(tally.photos),
            confirmed=key in confirmed,
            sensitive=taxa[key].sensitive,
        )
        for group in (confirmed, proposed)
        for key, tally in sorted(group.items(), key=lambda kv: taxa[kv[0]].canonical_name)
        if key in taxa
    ]
    return PublicSurvey(
        name=survey.name,
        description=survey.description,
        method=str(survey.method),
        start_date=survey.start_date.isoformat() if survey.start_date else None,
        end_date=survey.end_date.isoformat() if survey.end_date else None,
        license=project.default_license if project else "",
        photos=items,
        taxa=listed,
        generalized=generalized,
        grid_degrees=grid if generalized else None,
        area=area,
    )


@router.get(
    "/public/{token}/photos/{photo_id}/image",
    dependencies=[access(Access.PUBLIC)],
    response_class=FileResponse,
)
async def public_image(
    token: str, photo_id: uuid.UUID, db: DbSession, settings: AppSettings
) -> FileResponse:
    """Foto der Leseansicht ohne Metadaten, Personen und Kennzeichen unkenntlich.

    Solange die Erkennung fehlt oder läuft, antwortet die Route mit 404."""
    share = await _active(db, token)
    photo = await db.get(Photo, photo_id)
    if photo is None or photo.survey_id != share.survey_id or photo.license == INTERNAL:
        raise NotFoundError()
    current = await privacy.state(db, photo.id)
    if current.status != "bereit" or current.job_id is None:
        raise NotFoundError()
    storage = storage_for(settings)
    source = storage.derived_path(photo.storage_key, "mittel.webp")
    if not source.exists():
        raise NotFoundError()
    target = storage.derived_path(photo.storage_key, f"oeffentlich-{current.job_id.hex}.webp")
    frames = await privacy.boxes(db, photo.id, current.job_id)
    path = privacy.public_file(target, source, photo, frames)
    return FileResponse(path, media_type="image/webp")
