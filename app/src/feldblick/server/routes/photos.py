"""Fotos hochladen, lesen und ergänzen."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, JSONResponse
from geoalchemy2 import WKTElement
from pydantic import BaseModel, Field
from sqlalchemy import func, literal, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.analysis import chain, pathways
from feldblick.config import Settings
from feldblick.db.models import (
    CaptureKind,
    Photo,
    PhotoStatus,
    Plot,
    Provenance,
    ReviewTarget,
    Survey,
)
from feldblick.errors import FileTooLargeError, NotFoundError, ValidationFailedError
from feldblick.photos import privacy
from feldblick.photos.derivatives import SIZES
from feldblick.photos.ingest import FileResult, UploadOptions, ingest_upload
from feldblick.photos.storage import Storage
from feldblick.review import service as review_service
from feldblick.server.deps import (
    Access,
    ApiScope,
    AppSettings,
    CurrentPrincipal,
    DbSession,
    access,
    require_project,
)
from feldblick.server.paging import MAX_OFFSET, IsoDatetime, page_headers, total
from feldblick.surveys.rules import ensure_open

router = APIRouter(prefix="/api/v1", tags=["Fotos"])

LICENSES = {"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "intern"}
_TILE = re.compile(r"^(\d{1,2})_(\d{1,2})$")


def storage_for(settings: Settings) -> Storage:
    return Storage(settings.data_dir)


class PhotoInfo(BaseModel):
    id: str
    project_id: str
    survey_id: str | None
    plot_id: str | None
    file_name: str
    media_type: str
    width: int
    height: int
    size_bytes: int
    captured_at: datetime | None
    location: dict[str, float] | None
    location_source: str | None
    location_accuracy_m: float | None
    capture_kind: str | None
    capture_kind_confidence: float | None
    capture_kind_source: str | None
    capture_kind_scores: dict[str, Any]
    quality_findings: list[Any]
    metadata: dict[str, Any]
    geo: dict[str, Any]
    license: str
    creator: str | None
    source_url: str | None
    status: str
    has_tiles: bool
    created_at: datetime


async def photo_info(db: AsyncSession, photo: Photo) -> PhotoInfo:
    location = None
    if photo.location is not None:
        row = (
            await db.execute(
                select(func.ST_X(Photo.location), func.ST_Y(Photo.location)).where(
                    Photo.id == photo.id
                )
            )
        ).one()
        location = {"lon": float(row[0]), "lat": float(row[1])}
    return PhotoInfo(
        id=str(photo.id),
        project_id=str(photo.project_id),
        survey_id=str(photo.survey_id) if photo.survey_id else None,
        plot_id=str(photo.plot_id) if photo.plot_id else None,
        file_name=photo.file_name,
        media_type=photo.media_type,
        width=photo.width,
        height=photo.height,
        size_bytes=photo.size_bytes,
        captured_at=photo.captured_at,
        location=location,
        location_source=photo.location_source.value if photo.location_source else None,
        location_accuracy_m=photo.location_accuracy_m,
        capture_kind=photo.capture_kind.value if photo.capture_kind else None,
        capture_kind_confidence=photo.capture_kind_confidence,
        capture_kind_source=photo.capture_kind_source.value if photo.capture_kind_source else None,
        capture_kind_scores=dict(photo.capture_kind_scores),
        quality_findings=list(photo.quality_findings),
        metadata=dict(photo.exif),
        geo=dict(photo.geo),
        license=photo.license,
        creator=photo.creator,
        source_url=photo.source_url,
        status=photo.status.value,
        has_tiles=photo.has_tiles,
        created_at=photo.created_at,
    )


async def load_photo(db: AsyncSession, principal: Any, photo_id: uuid.UUID) -> Photo:
    """Foto mit Prüfung des Projektzugangs. Unbekannte Fotos ergeben 404."""
    photo = await db.get(Photo, photo_id)
    if photo is None:
        raise NotFoundError()
    await require_project(db, principal, photo.project_id)
    return photo


async def _save_upload(upload: UploadFile, storage: Storage, limit: int) -> Path:
    target = storage.new_temp()
    written = 0
    with target.open("wb") as sink:
        while chunk := await upload.read(1024 * 1024):
            written += len(chunk)
            if written > limit:
                sink.close()
                target.unlink(missing_ok=True)
                raise FileTooLargeError()
            sink.write(chunk)
    return target


class UploadResponse(BaseModel):
    results: list[dict[str, Any]]
    accepted: int
    duplicates: int
    rejected: int


@router.post(
    "/projects/{project_id}/photos",
    status_code=201,
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)],
)
async def upload_photos(
    project_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    files: Annotated[list[UploadFile] | None, File(description="Fotos, GeoTIFF oder ZIP")] = None,
    survey_id: Annotated[uuid.UUID | None, Form()] = None,
    plot_id: Annotated[uuid.UUID | None, Form()] = None,
    license: Annotated[str | None, Form()] = None,
    creator: Annotated[str | None, Form(max_length=200)] = None,
    lat: Annotated[
        float | None,
        Form(ge=-90, le=90, allow_inf_nan=False, description="Breite aus der Ortung des Geräts"),
    ] = None,
    lon: Annotated[
        float | None,
        Form(ge=-180, le=180, allow_inf_nan=False, description="Länge aus der Ortung des Geräts"),
    ] = None,
    location_accuracy_m: Annotated[
        float | None,
        Form(ge=0, le=100_000, allow_inf_nan=False, description="Genauigkeit der Ortung in m"),
    ] = None,
) -> UploadResponse:
    """Nimmt mehrere Dateien und ZIP-Archive auf. Jede Datei erhält ein eigenes Ergebnis.

    Ein Ort aus der Ortung des Geräts (lat, lon, Genauigkeit) gilt für jede Datei der Anfrage,
    die keinen eigenen Ort aus EXIF oder GeoTIFF mitbringt, und trägt die Herkunft DEVICE."""
    await require_project(db, principal, project_id)
    if not files:
        raise ValidationFailedError(fields=["files"])
    if (lat is None) != (lon is None) or (location_accuracy_m is not None and lat is None):
        raise ValidationFailedError(fields=["lat", "lon"])
    if license is not None and license not in LICENSES:
        raise ValidationFailedError(fields=["license"])
    if survey_id is not None:
        survey = await db.get(Survey, survey_id)
        if survey is None or survey.project_id != project_id:
            raise ValidationFailedError(fields=["survey_id"])
        ensure_open(survey)
    if plot_id is not None:
        plot = await db.get(Plot, plot_id)
        if plot is None or survey_id is None or plot.survey_id != survey_id:
            raise ValidationFailedError(fields=["plot_id"])
    storage = storage_for(settings)
    options = UploadOptions(
        project_id=project_id,
        uploaded_by=principal.account_id,
        survey_id=survey_id,
        plot_id=plot_id,
        license=license,
        creator=creator,
        device_location=(lat, lon, location_accuracy_m)
        if lat is not None and lon is not None
        else None,
        quality=pathways.active().quality,
    )
    results: list[FileResult] = []
    for upload in files:
        name = upload.filename or "foto"
        try:
            path = await _save_upload(upload, storage, settings.upload_max_bytes)
        except FileTooLargeError as exc:
            results.append(
                FileResult(
                    name,
                    "abgelehnt",
                    code=exc.code,
                    message={"de": exc.message_de, "en": exc.message_en},
                )
            )
            continue
        results.extend(
            await ingest_upload(
                db,
                storage,
                path,
                name,
                options,
                settings.upload_max_bytes,
                settings.upload_max_pixels,
            )
        )
    accepted = [r for r in results if r.status == "angenommen"]
    await db.flush()
    from feldblick.photos.hooks import after_upload

    await after_upload(
        db, [uuid.UUID(r.photo_id) for r in accepted if r.photo_id], principal.account_id
    )
    return UploadResponse(
        results=[r.__dict__ for r in results],
        accepted=len(accepted),
        duplicates=sum(1 for r in results if r.status == "dublette"),
        rejected=sum(1 for r in results if r.status == "abgelehnt"),
    )


@router.get(
    "/projects/{project_id}/photos", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def list_photos(
    project_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    request: Request,
    response: Response,
    survey_id: uuid.UUID | None = None,
    status: PhotoStatus | None = None,
    capture_kind: CaptureKind | None = None,
    since: Annotated[
        IsoDatetime | None,
        Query(description="Nur Fotos, die ab diesem Zeitpunkt hochgeladen wurden, ISO 8601"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> list[PhotoInfo]:
    """Fotos des Projekts in der Reihenfolge des Hochladens, seitenweise mit Gesamtzahl."""
    await require_project(db, principal, project_id)
    query = select(Photo).where(Photo.project_id == project_id)
    if survey_id is not None:
        query = query.where(Photo.survey_id == survey_id)
    if status is not None:
        query = query.where(Photo.status == status)
    if capture_kind is not None:
        query = query.where(Photo.capture_kind == capture_kind)
    if since is not None:
        query = query.where(Photo.created_at >= since)
    page_headers(request, response, await total(db, query), limit, offset)
    query = query.order_by(Photo.created_at, Photo.id).limit(limit).offset(offset)
    return [await photo_info(db, p) for p in await db.scalars(query)]


@router.get("/photos/{photo_id}", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def get_photo(photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> PhotoInfo:
    """Ein Foto mit Angaben, Ort, Aufnahmeart, Qualitätsbefunden und Status."""
    return await photo_info(db, await load_photo(db, principal, photo_id))


class Neighbor(BaseModel):
    id: str
    file_name: str


class Neighbors(BaseModel):
    position: int = Field(description="Stelle des Fotos in der Erhebung, ab 1")
    total: int = Field(description="Zahl der Fotos der Erhebung")
    previous: Neighbor | None
    next: Neighbor | None


@router.get(
    "/photos/{photo_id}/neighbors", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def photo_neighbors(
    photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> Neighbors:
    """Stelle des Fotos und die Fotos davor und danach in seiner Erhebung.

    Die Reihenfolge ist die der Fotoliste, also die des Hochladens. Ein Foto ohne Erhebung
    steht allein.
    """
    photo = await load_photo(db, principal, photo_id)
    if photo.survey_id is None:
        return Neighbors(position=1, total=1, previous=None, next=None)
    order = tuple_(Photo.created_at, Photo.id)
    here = tuple_(literal(photo.created_at), literal(photo.id))
    same = Photo.survey_id == photo.survey_id
    before, count = (
        await db.execute(select(func.count().filter(order < here), func.count()).where(same))
    ).one()
    previous = (
        await db.execute(
            select(Photo.id, Photo.file_name)
            .where(same, order < here)
            .order_by(Photo.created_at.desc(), Photo.id.desc())
            .limit(1)
        )
    ).first()
    following = (
        await db.execute(
            select(Photo.id, Photo.file_name)
            .where(same, order > here)
            .order_by(Photo.created_at, Photo.id)
            .limit(1)
        )
    ).first()
    return Neighbors(
        position=int(before) + 1,
        total=int(count),
        previous=Neighbor(id=str(previous[0]), file_name=previous[1]) if previous else None,
        next=Neighbor(id=str(following[0]), file_name=following[1]) if following else None,
    )


class PhotoUpdate(BaseModel):
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    location_source: Literal["MAP", "DEVICE"] | None = None
    location_accuracy_m: float | None = Field(default=None, ge=0, le=100_000)
    license: str | None = None
    creator: str | None = Field(default=None, max_length=200)


@router.patch("/photos/{photo_id}", dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)])
async def update_photo(
    photo_id: uuid.UUID, payload: PhotoUpdate, principal: CurrentPrincipal, db: DbSession
) -> PhotoInfo:
    """Setzt Ort (Karte oder Gerät, mit Genauigkeit), Lizenz oder Urheber."""
    photo = await load_photo(db, principal, photo_id)
    if photo.survey_id is not None:
        survey = await db.get(Survey, photo.survey_id)
        if survey is not None:
            ensure_open(survey)
    before: dict[str, Any] = {"license": photo.license, "creator": photo.creator}
    if (payload.lat is None) != (payload.lon is None):
        raise ValidationFailedError(fields=["lat", "lon"])
    if payload.lat is not None and payload.lon is not None:
        photo.location = WKTElement(f"POINT({payload.lon} {payload.lat})", srid=4326)
        photo.location_source = Provenance(payload.location_source or "MAP")
        photo.location_accuracy_m = payload.location_accuracy_m
        photo.quality_findings = [f for f in photo.quality_findings if f.get("code") != "ort_fehlt"]
    if payload.license is not None:
        if payload.license not in LICENSES:
            raise ValidationFailedError(fields=["license"])
        photo.license = payload.license
    if payload.creator is not None:
        photo.creator = payload.creator
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="foto.aendern",
        object_type="photo",
        object_id=photo.id,
        before=before,
        after={
            "license": photo.license,
            "creator": photo.creator,
            "ort_gesetzt": payload.lat is not None,
        },
    )
    if payload.lat is not None:
        from feldblick.photos.hooks import after_location

        await after_location(db, photo)
    if payload.license is not None:
        await privacy.ensure_for_shared(db, [photo], principal.account_id)
    return await photo_info(db, photo)


class CaptureKindUpdate(BaseModel):
    # Optional, damit die Projektprüfung vor der Eingabeprüfung greift.
    capture_kind: Literal["CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL"] | None = None
    comment: str = Field(default="", max_length=2000)


class CaptureKindChange(BaseModel):
    photo: PhotoInfo
    changed: bool
    generation: int | None
    cancelled_jobs: list[str]
    new_jobs: list[str]


@router.put(
    "/photos/{photo_id}/capture-kind", dependencies=[access(Access.REVIEWER, ApiScope.JOBS)]
)
async def correct_capture_kind(
    photo_id: uuid.UUID, payload: CaptureKindUpdate, principal: CurrentPrincipal, db: DbSession
) -> CaptureKindChange:
    """Fachleute legen die Aufnahmeart fest. Offene Analysen der alten Kette werden
    abgebrochen und die Analysen des neuen Analysewegs angelegt."""
    photo = await load_photo(db, principal, photo_id)
    if payload.capture_kind is None:
        raise ValidationFailedError(fields=["capture_kind"])
    new_kind = CaptureKind(payload.capture_kind)
    if photo.capture_kind is new_kind and photo.capture_kind_source is Provenance.REVIEW:
        return CaptureKindChange(
            photo=await photo_info(db, photo),
            changed=False,
            generation=None,
            cancelled_jobs=[],
            new_jobs=[],
        )
    before = {
        "capture_kind": photo.capture_kind.value if photo.capture_kind else None,
        "source": photo.capture_kind_source.value if photo.capture_kind_source else None,
    }
    photo.capture_kind = new_kind
    photo.capture_kind_source = Provenance.REVIEW
    photo.capture_kind_confidence = None
    photo.quality_findings = [
        f for f in photo.quality_findings if f.get("code") != "zuordnung_unsicher"
    ]
    cancelled = await chain.cancel_open(db, photo.id)
    generation = await chain.next_generation(db, photo.id)
    jobs = await chain.start(
        db, photo, payload.capture_kind, generation=generation, created_by=principal.account_id
    )
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="foto.bildzuordnung_korrigieren",
        object_type="photo",
        object_id=photo.id,
        before=before,
        after={"capture_kind": new_kind.value, "generation": generation},
    )
    await review_service.record(
        db,
        actor=principal.account_id,
        photo=photo,
        target=ReviewTarget.CAPTURE_KIND,
        target_id=photo.id,
        action="korrigieren",
        before=before,
        after={"capture_kind": new_kind.value},
        comment=payload.comment,
        model_snapshot={"werte": dict(photo.capture_kind_scores or {})},
    )
    return CaptureKindChange(
        photo=await photo_info(db, photo),
        changed=True,
        generation=generation,
        cancelled_jobs=[str(j) for j in cancelled],
        new_jobs=[str(j.id) for j in jobs],
    )


@router.get(
    "/photos/{photo_id}/image/{variant}",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
    response_class=FileResponse,
)
async def photo_image(
    photo_id: uuid.UUID,
    variant: Literal["klein", "mittel", "gross", "original"],
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
) -> FileResponse:
    """Vorschaubild in drei Größen oder die bereinigte Originaldatei."""
    photo = await load_photo(db, principal, photo_id)
    storage = storage_for(settings)
    if variant == "original":
        path = storage.original_path(photo.storage_key)
        media_type = photo.media_type
    else:
        assert variant in SIZES
        path = storage.derived_path(photo.storage_key, f"{variant}.webp")
        media_type = "image/webp"
    if not path.exists():
        raise NotFoundError()
    return FileResponse(
        path, media_type=media_type, headers={"cache-control": "private, max-age=86400"}
    )


@router.get("/photos/{photo_id}/pyramid", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def photo_pyramid(
    photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> JSONResponse:
    """Beschreibung der Kachelpyramide für den Bildbetrachter."""
    photo = await load_photo(db, principal, photo_id)
    path = storage_for(settings).derived_path(photo.storage_key, "kacheln/pyramide.json")
    if not photo.has_tiles or not path.exists():
        raise NotFoundError()
    return JSONResponse(content=json.loads(path.read_text(encoding="utf-8")))


@router.get(
    "/photos/{photo_id}/tiles/{level}/{tile}.webp",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
    response_class=FileResponse,
)
async def photo_tile(
    photo_id: uuid.UUID,
    level: Annotated[int, PathParam(ge=0, le=30)],
    tile: str,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
) -> FileResponse:
    """Kachel der Bildpyramide im Format WebP."""
    match = _TILE.match(tile)
    if match is None:
        raise NotFoundError()
    photo = await load_photo(db, principal, photo_id)
    path = storage_for(settings).derived_path(photo.storage_key, f"kacheln/{level}/{tile}.webp")
    if not path.exists():
        raise NotFoundError()
    return FileResponse(
        path, media_type="image/webp", headers={"cache-control": "private, max-age=86400"}
    )
