"""Projekte anlegen, Mitglieder, Erhebungen, Probeflächen und Zuordnung von Fotos.

Abgeschlossene Erhebungen sind schreibgeschützt. Nur die Begutachtung ändert dann noch
Ergebnisse, Erhebung, Probeflächen und Zuordnungen bleiben, wie sie sind.
"""

from __future__ import annotations

import json
import math
import uuid
from collections import Counter
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path
from geoalchemy2 import WKTElement
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.db.models import (
    Account,
    AccountRole,
    Photo,
    Plot,
    PlotOrigin,
    Project,
    ProjectMember,
    Provenance,
    SamplingDesign,
    Survey,
    SurveyMethod,
    SurveyStatus,
)
from feldblick.errors import (
    NotFoundError,
    PlotHasPhotosError,
    StatusTransitionError,
    ValidationFailedError,
)
from feldblick.instance import PhotoLicense
from feldblick.server.deps import (
    Access,
    ApiScope,
    CurrentPrincipal,
    DbSession,
    access,
    require_project,
)
from feldblick.server.routes.composition import load_survey
from feldblick.server.routes.photos import load_photo
from feldblick.server.routes.projects import ProjectInfo, project_info
from feldblick.surveys import assign, sampling
from feldblick.surveys.geometry import Area, polygon_wkt
from feldblick.surveys.rules import ensure_open

router = APIRouter(prefix="/api/v1", tags=["Erhebungen"])

MAX_PLOTS_IMPORT = 2000
NEXT_STATUS = {
    SurveyStatus.PLANNED: {SurveyStatus.RUNNING, SurveyStatus.CLOSED},
    SurveyStatus.RUNNING: {SurveyStatus.CLOSED},
    SurveyStatus.CLOSED: set(),
}


# --- Hilfen -------------------------------------------------------------------------------


def _from_geojson(geojson: dict[str, Any]) -> Any:
    return func.ST_SetSRID(func.ST_GeomFromGeoJSON(json.dumps(geojson)), 4326)


async def checked_geometry(
    db: AsyncSession, value: Any, field: str, kinds: tuple[str, ...]
) -> dict[str, Any]:
    """Prüft Aufbau in Python und Gültigkeit in PostGIS.

    Gibt das GeoJSON mit Länge und Breite je Position zurück. Eine Höhe oder weitere Werte
    fallen weg, damit Prüfung, Fläche und Speicherung dieselbe Fläche sehen.
    """
    if not isinstance(value, dict) or value.get("type") not in kinds:
        raise ValidationFailedError(fields=[field])
    try:
        Area.from_geojson(value)
        flat: dict[str, Any] = {"type": value["type"], "coordinates": _flat(value["coordinates"])}
    except (ValueError, TypeError, IndexError, KeyError):
        raise ValidationFailedError(fields=[field]) from None
    lons = [p[0] for p in _positions(flat["coordinates"])]
    lats = [p[1] for p in _positions(flat["coordinates"])]
    if min(lons) < -180 or max(lons) > 180 or min(lats) < -90 or max(lats) > 90:
        raise ValidationFailedError(fields=[field])
    if not await db.scalar(select(func.ST_IsValid(_from_geojson(flat)))):
        raise ValidationFailedError(fields=[field])
    return flat


def _flat(coordinates: Any) -> Any:
    """Koordinaten mit zwei Werten je Position, Länge und Breite als endliche Zahlen."""
    if not isinstance(coordinates, list) or not coordinates:
        raise ValueError("Koordinaten fehlen.")
    if isinstance(coordinates[0], int | float):
        x, y = coordinates[0], coordinates[1]
        for number in (x, y):
            if isinstance(number, bool) or not isinstance(number, int | float):
                raise TypeError("Eine Koordinate ist keine Zahl.")
            if not math.isfinite(number):
                raise ValueError("Eine Koordinate ist nicht endlich.")
        return [float(x), float(y)]
    return [_flat(part) for part in coordinates]


def _positions(coordinates: Any) -> list[list[float]]:
    if coordinates and isinstance(coordinates[0], int | float):
        return [coordinates]
    return [p for part in coordinates for p in _positions(part)]


async def _area_m2(db: AsyncSession, geojson: dict[str, Any]) -> float:
    """Fläche auf dem Ellipsoid in Quadratmetern, von PostGIS gerechnet."""
    value = await db.scalar(select(func.ST_Area(func.geography(_from_geojson(geojson)))))
    return float(value or 0.0)


async def _geojson(db: AsyncSession, column: Any) -> dict[str, Any] | None:
    if column is None:
        return None
    text = await db.scalar(select(func.ST_AsGeoJSON(column)))
    return json.loads(text) if text else None


# --- Projekte und Mitglieder ---------------------------------------------------------------


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    default_license: PhotoLicense = "CC-BY-4.0"
    default_creator: str | None = Field(default=None, max_length=200)


@router.post("/projects", status_code=201, dependencies=[access(Access.ADMIN, ApiScope.JOBS)])
async def create_project(
    payload: ProjectCreate, principal: CurrentPrincipal, db: DbSession
) -> ProjectInfo:
    """Legt ein Projekt an. Die anlegende Person wird Mitglied."""
    project = Project(
        name=payload.name,
        description=payload.description,
        default_license=payload.default_license,
        default_creator=payload.default_creator,
        created_by=principal.account_id,
    )
    db.add(project)
    await db.flush()
    if principal.account_id is not None:
        db.add(ProjectMember(project_id=project.id, account_id=principal.account_id))
    await audit.record(
        db,
        actor=principal.account_id,
        action="projekt.anlegen",
        object_type="project",
        object_id=project.id,
        after={"name": project.name},
    )
    await db.refresh(project)
    return project_info(project)


class Member(BaseModel):
    account_id: str
    email: str
    display_name: str | None
    roles: list[str]
    added_at: datetime


class MemberAdd(BaseModel):
    email: str = Field(default="", max_length=320)


async def _members(db: AsyncSession, project_id: uuid.UUID) -> list[Member]:
    rows = await db.execute(
        select(Account, ProjectMember.added_at)
        .join(ProjectMember, ProjectMember.account_id == Account.id)
        .where(ProjectMember.project_id == project_id)
        .order_by(Account.email)
    )
    result = []
    for account, added_at in rows:
        roles = sorted(
            r.value
            for r in await db.scalars(
                select(AccountRole.role).where(AccountRole.account_id == account.id)
            )
        )
        result.append(
            Member(
                account_id=str(account.id),
                email=account.email,
                display_name=account.display_name,
                roles=roles,
                added_at=added_at,
            )
        )
    return result


@router.get("/projects/{project_id}/members", dependencies=[access(Access.MANAGER, ApiScope.READ)])
async def list_members(
    project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> list[Member]:
    """Mitglieder eines Projekts."""
    await require_project(db, principal, project_id)
    return await _members(db, project_id)


@router.post("/projects/{project_id}/members", dependencies=[access(Access.MANAGER, ApiScope.JOBS)])
async def add_member(
    project_id: uuid.UUID, payload: MemberAdd, principal: CurrentPrincipal, db: DbSession
) -> list[Member]:
    """Nimmt ein vorhandenes Konto über seine E-Mail-Adresse auf."""
    await require_project(db, principal, project_id)
    account = await db.scalar(
        select(Account).where(func.lower(Account.email) == payload.email.strip().lower())
    )
    if account is None or not payload.email.strip():
        raise ValidationFailedError(fields=["email"])
    exists = await db.get(ProjectMember, (project_id, account.id))
    if exists is None:
        db.add(ProjectMember(project_id=project_id, account_id=account.id))
        await db.flush()
        await audit.record(
            db,
            actor=principal.account_id,
            action="projekt.mitglied_aufnehmen",
            object_type="project",
            object_id=project_id,
            after={"account_id": str(account.id)},
        )
    return await _members(db, project_id)


@router.delete(
    "/projects/{project_id}/members/{account_id}",
    status_code=204,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def remove_member(
    project_id: uuid.UUID, account_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> None:
    """Entfernt ein Mitglied aus dem Projekt."""
    await require_project(db, principal, project_id)
    result = await db.execute(
        delete(ProjectMember).where(
            ProjectMember.project_id == project_id, ProjectMember.account_id == account_id
        )
    )
    if not getattr(result, "rowcount", 0):
        raise NotFoundError()
    await audit.record(
        db,
        actor=principal.account_id,
        action="projekt.mitglied_entfernen",
        object_type="project",
        object_id=project_id,
        before={"account_id": str(account_id)},
    )


# --- Erhebungen -------------------------------------------------------------------------


Protocol = dict[str, str | int | float | bool | None]


class SurveyFields(BaseModel):
    description: str | None = Field(default=None, max_length=10_000)
    start_date: date | None = None
    end_date: date | None = None
    area: dict[str, Any] | None = None
    plot_size_m2: float | None = Field(default=None, gt=0, le=1_000_000)
    total_area_m2: float | None = Field(default=None, gt=0, le=1e12)
    observers: list[Annotated[str, Field(max_length=200)]] | None = Field(
        default=None, max_length=50
    )
    protocol: Protocol | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def _period(self) -> SurveyFields:
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("Das Ende liegt vor dem Beginn.")
        return self


class SurveyCreate(SurveyFields):
    name: str = Field(default="", max_length=200)
    method: SurveyMethod = SurveyMethod.QUADRAT
    sampling_design: SamplingDesign = SamplingDesign.SYSTEMATIC


class SurveyUpdate(SurveyFields):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    method: SurveyMethod | None = None
    sampling_design: SamplingDesign | None = None
    status: SurveyStatus | None = None


class SurveyView(BaseModel):
    id: str
    project_id: str
    name: str
    description: str
    start_date: date | None
    end_date: date | None
    area: dict[str, Any] | None
    method: str
    sampling_design: str
    plot_size_m2: float | None
    total_area_m2: float | None
    observers: list[str]
    protocol: dict[str, Any]
    sampling_plan: dict[str, Any]
    status: str
    plots: int
    photos: int
    captured_from: datetime | None = Field(
        description="Frühester Aufnahmezeitpunkt aller Fotos der Erhebung"
    )
    captured_to: datetime | None = Field(
        description="Spätester Aufnahmezeitpunkt aller Fotos der Erhebung"
    )
    cameras: list[str] = Field(description="Kameramodelle aller Fotos der Erhebung, sortiert")
    created_at: datetime


async def survey_view(db: AsyncSession, survey: Survey) -> SurveyView:
    plots = await db.scalar(select(func.count()).where(Plot.survey_id == survey.id))
    photos, captured_from, captured_to = (
        await db.execute(
            select(func.count(), func.min(Photo.captured_at), func.max(Photo.captured_at)).where(
                Photo.survey_id == survey.id
            )
        )
    ).one()
    camera = Photo.exif["kameramodell"].astext
    cameras = await db.scalars(
        select(camera)
        .where(Photo.survey_id == survey.id, camera.is_not(None), camera != "")
        .distinct()
        .order_by(camera)
    )
    return SurveyView(
        id=str(survey.id),
        project_id=str(survey.project_id),
        name=survey.name,
        description=survey.description,
        start_date=survey.start_date,
        end_date=survey.end_date,
        area=await _geojson(db, survey.area),
        method=survey.method.value,
        sampling_design=survey.sampling_design.value,
        plot_size_m2=survey.plot_size_m2,
        total_area_m2=survey.total_area_m2,
        observers=list(survey.observers),
        protocol=dict(survey.protocol),
        sampling_plan=dict(survey.sampling_plan),
        status=survey.status.value,
        plots=int(plots or 0),
        photos=int(photos or 0),
        captured_from=captured_from,
        captured_to=captured_to,
        cameras=list(cameras),
        created_at=survey.created_at,
    )


async def _apply(db: AsyncSession, survey: Survey, payload: SurveyFields) -> list[str]:
    changed: list[str] = []
    for name in ("description", "start_date", "end_date", "plot_size_m2", "observers"):
        value = getattr(payload, name)
        if value is not None:
            setattr(survey, name, value)
            changed.append(name)
    if payload.protocol is not None:
        survey.protocol = dict(payload.protocol)
        changed.append("protocol")
    if payload.area is not None:
        area = await checked_geometry(db, payload.area, "area", ("Polygon", "MultiPolygon"))
        survey.area = func.ST_Multi(_from_geojson(area))
        changed.append("area")
        if payload.total_area_m2 is None:
            survey.total_area_m2 = round(await _area_m2(db, area), 1)
    if payload.total_area_m2 is not None:
        survey.total_area_m2 = payload.total_area_m2
        changed.append("total_area_m2")
    if (
        survey.start_date is not None
        and survey.end_date is not None
        and survey.end_date < survey.start_date
    ):
        raise ValidationFailedError(fields=["end_date"])
    return changed


@router.get(
    "/projects/{project_id}/surveys", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def list_surveys(
    project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> list[SurveyView]:
    """Erhebungen eines Projekts."""
    await require_project(db, principal, project_id)
    rows = await db.scalars(
        select(Survey).where(Survey.project_id == project_id).order_by(Survey.created_at)
    )
    return [await survey_view(db, s) for s in rows]


@router.post(
    "/projects/{project_id}/surveys",
    status_code=201,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def create_survey(
    project_id: uuid.UUID, payload: SurveyCreate, principal: CurrentPrincipal, db: DbSession
) -> SurveyView:
    """Legt eine Erhebung mit Gebiet, Methode und Design an."""
    await require_project(db, principal, project_id)
    if not payload.name.strip():
        raise ValidationFailedError(fields=["name"])
    survey = Survey(
        project_id=project_id,
        name=payload.name.strip(),
        method=payload.method,
        sampling_design=payload.sampling_design,
    )
    await _apply(db, survey, payload)
    db.add(survey)
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="erhebung.anlegen",
        object_type="survey",
        object_id=survey.id,
        after={"name": survey.name},
    )
    await db.refresh(survey)
    return await survey_view(db, survey)


@router.get("/surveys/{survey_id}", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def get_survey(
    survey_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> SurveyView:
    """Eine Erhebung mit Gebiet, Methode, Protokoll und Zahl der Probeflächen und Fotos."""
    return await survey_view(db, await load_survey(db, principal, survey_id))


@router.patch("/surveys/{survey_id}", dependencies=[access(Access.MANAGER, ApiScope.JOBS)])
async def update_survey(
    survey_id: uuid.UUID, payload: SurveyUpdate, principal: CurrentPrincipal, db: DbSession
) -> SurveyView:
    """Ändert Angaben und Status. Der Status geht nur vorwärts, abgeschlossen ist endgültig."""
    survey = await load_survey(db, principal, survey_id)
    ensure_open(survey)
    before = {"status": survey.status.value}
    changed = await _apply(db, survey, payload)
    for name in ("name", "method", "sampling_design"):
        value = getattr(payload, name)
        if value is not None:
            setattr(survey, name, value)
            changed.append(name)
    if payload.status is not None and payload.status is not survey.status:
        if payload.status not in NEXT_STATUS[survey.status]:
            raise StatusTransitionError()
        survey.status = payload.status
        changed.append("status")
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="erhebung.aendern",
        object_type="survey",
        object_id=survey.id,
        before=before,
        after={"status": survey.status.value, "felder": changed},
    )
    await db.refresh(survey)
    return await survey_view(db, survey)


# --- Probeflächen -------------------------------------------------------------------------


async def plot_collection(db: AsyncSession, survey_id: uuid.UUID) -> dict[str, Any]:
    photos = func.count(Photo.id)
    rows = await db.execute(
        select(Plot, func.ST_AsGeoJSON(Plot.geom), photos)
        .outerjoin(Photo, Photo.plot_id == Plot.id)
        .where(Plot.survey_id == survey_id)
        .group_by(Plot.id)
        .order_by(Plot.code)
    )
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": str(plot.id),
                "geometry": json.loads(geometry),
                "properties": {
                    "code": plot.code,
                    "area_m2": round(plot.area_m2, 3),
                    "origin": plot.origin.value,
                    "photos": int(count),
                },
            }
            for plot, geometry, count in rows
        ],
    }


@router.get("/surveys/{survey_id}/plots", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def list_plots(
    survey_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> dict[str, Any]:
    """Probeflächen als GeoJSON mit Kennung, Fläche, Herkunft und Zahl der Fotos."""
    survey = await load_survey(db, principal, survey_id)
    return await plot_collection(db, survey.id)


class PlotsUpload(BaseModel):
    type: Literal["Feature", "FeatureCollection"] = "Feature"
    geometry: dict[str, Any] | None = None
    properties: dict[str, Any] | None = None
    features: list[dict[str, Any]] | None = Field(default=None, max_length=MAX_PLOTS_IMPORT)


async def _codes(db: AsyncSession, survey_id: uuid.UUID) -> set[str]:
    return set(await db.scalars(select(Plot.code).where(Plot.survey_id == survey_id)))


@router.post(
    "/surveys/{survey_id}/plots",
    status_code=201,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def add_plots(
    survey_id: uuid.UUID, payload: PlotsUpload, principal: CurrentPrincipal, db: DbSession
) -> dict[str, Any]:
    """Eine Probefläche von Hand (Feature) oder ein Import (FeatureCollection)."""
    survey = await load_survey(db, principal, survey_id)
    ensure_open(survey)
    if payload.type == "FeatureCollection":
        features, origin = payload.features or [], PlotOrigin.IMPORT
    else:
        features = [{"geometry": payload.geometry, "properties": payload.properties or {}}]
        origin = PlotOrigin.MANUAL
    if not features or features[0].get("geometry") is None:
        raise ValidationFailedError(fields=["geometry"])
    taken = await _codes(db, survey.id)
    number = len(taken)
    for index, feature in enumerate(features):
        polygon = await checked_geometry(
            db, feature.get("geometry"), f"features.{index}.geometry", ("Polygon",)
        )
        code = str((feature.get("properties") or {}).get("code") or "").strip()[:40]
        while not code or code in taken:
            number += 1
            code = f"P{number}"
        taken.add(code)
        db.add(
            Plot(
                survey_id=survey.id,
                code=code,
                geom=_from_geojson(polygon),
                area_m2=round(await _area_m2(db, polygon), 3),
                origin=origin,
            )
        )
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="probeflaeche.anlegen",
        object_type="survey",
        object_id=survey.id,
        after={"anzahl": len(features), "herkunft": origin.value},
    )
    return await plot_collection(db, survey.id)


class PlanRequest(BaseModel):
    # Pflichtangaben werden nach dem Projektzugang geprüft.
    design: Literal["systematisch", "zufaellig"] | None = None
    plot_size_m2: float | None = Field(default=None, gt=0, le=10_000)
    seed: int = Field(default=0, ge=0, le=2**31 - 1)
    spacing_m: float | None = Field(default=None, gt=0, le=100_000)
    rotation_deg: float = Field(default=0.0, ge=-90, le=90)
    count: int | None = Field(default=None, ge=1, le=sampling.MAX_PLOTS)
    min_distance_m: float = Field(default=0.0, ge=0, le=100_000)
    replace: bool = False


@router.post(
    "/surveys/{survey_id}/plots/generate",
    status_code=201,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def generate_plots(
    survey_id: uuid.UUID, payload: PlanRequest, principal: CurrentPrincipal, db: DbSession
) -> dict[str, Any]:
    """Erzeugt Probeflächen nach Raster oder Zufall im Gebiet und speichert den Plan."""
    survey = await load_survey(db, principal, survey_id)
    ensure_open(survey)
    if payload.design is None or payload.plot_size_m2 is None:
        raise ValidationFailedError(fields=["design", "plot_size_m2"])
    plot_size = payload.plot_size_m2
    area_json = await _geojson(db, survey.area)
    if area_json is None:
        raise ValidationFailedError(fields=["area"])
    existing = list(await db.scalars(select(Plot).where(Plot.survey_id == survey.id)))
    if existing and not payload.replace:
        raise ValidationFailedError(fields=["replace"])
    used = await db.scalar(select(func.count()).where(Photo.plot_id.in_([p.id for p in existing])))
    if existing and used:
        raise PlotHasPhotosError()
    projected = sampling.area_in_utm(area_json)
    area, epsg = projected.area, projected.epsg
    try:
        if payload.design == "systematisch":
            if payload.spacing_m is None:
                raise ValidationFailedError(fields=["spacing_m"])
            plan = sampling.grid(
                area,
                spacing_m=payload.spacing_m,
                plot_size_m2=plot_size,
                seed=payload.seed,
                epsg=epsg,
                rotation_deg=payload.rotation_deg,
            )
            origin, design = PlotOrigin.GRID, SamplingDesign.SYSTEMATIC
        else:
            if payload.count is None:
                raise ValidationFailedError(fields=["count"])
            plan = sampling.random_points(
                area,
                count=payload.count,
                min_distance_m=payload.min_distance_m,
                plot_size_m2=plot_size,
                seed=payload.seed,
                epsg=epsg,
            )
            origin, design = PlotOrigin.RANDOM, SamplingDesign.RANDOM
    except ValueError:
        raise ValidationFailedError(fields=["plot_size_m2"]) from None
    if existing:
        await db.execute(delete(Plot).where(Plot.id.in_([p.id for p in existing])))
    width = len(str(len(plan.centers)))
    prefix = "R" if origin is PlotOrigin.GRID else "Z"
    for number, square in enumerate(plan.squares(), start=1):
        db.add(
            Plot(
                survey_id=survey.id,
                code=f"{prefix}{number:0{width}d}",
                geom=WKTElement(polygon_wkt(projected.to_wgs84(square)), srid=4326),
                area_m2=round(plan.plot_size_m2, 3),
                origin=origin,
            )
        )
    survey.sampling_design = design
    survey.plot_size_m2 = plot_size
    survey.total_area_m2 = survey.total_area_m2 or round(float(area.area), 1)
    survey.sampling_plan = plan.as_json(float(area.area))
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="probeflaeche.erzeugen",
        object_type="survey",
        object_id=survey.id,
        after=survey.sampling_plan,
    )
    return {"plan": survey.sampling_plan, "plots": await plot_collection(db, survey.id)}


@router.delete(
    # Nur Kennungen, sonst fiele DELETE auf `/plots/generate` hierher.
    "/surveys/{survey_id}/plots/{plot_id:uuid}",
    status_code=204,
    dependencies=[access(Access.MANAGER, ApiScope.JOBS)],
)
async def delete_plot(
    survey_id: uuid.UUID, plot_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> None:
    """Entfernt eine Probefläche ohne Fotos."""
    survey = await load_survey(db, principal, survey_id)
    plot = await db.get(Plot, plot_id)
    if plot is None or plot.survey_id != survey.id:
        raise NotFoundError()
    ensure_open(survey)
    if await db.scalar(select(func.count()).where(Photo.plot_id == plot.id)):
        raise PlotHasPhotosError()
    await db.delete(plot)
    await audit.record(
        db,
        actor=principal.account_id,
        action="probeflaeche.entfernen",
        object_type="survey",
        object_id=survey.id,
        before={"code": plot.code},
    )


# --- Zuordnung von Fotos ------------------------------------------------------------------


class AssignmentReport(BaseModel):
    counts: dict[str, int]
    deviations: list[dict[str, str | None]]


@router.post(
    "/surveys/{survey_id}/photos/assign",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)],
)
async def assign_photos(
    survey_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> AssignmentReport:
    """Ordnet alle Fotos der Erhebung über den Ort neu zu. Zuordnungen von Hand bleiben."""
    survey = await load_survey(db, principal, survey_id)
    ensure_open(survey)
    results = [
        await assign.assign_photo(db, photo)
        for photo in await db.scalars(
            select(Photo).where(Photo.survey_id == survey.id).order_by(Photo.created_at)
        )
    ]
    await db.flush()
    counts = Counter(r.status for r in results)
    return AssignmentReport(
        counts=dict(sorted(counts.items())),
        deviations=[
            r.as_json() for r in results if r.status in ("abweichung", "mehrdeutig", "ausserhalb")
        ],
    )


class PlotChoice(BaseModel):
    plot_id: uuid.UUID | None = None


@router.put("/photos/{photo_id}/plot", dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)])
async def set_photo_plot(
    photo_id: Annotated[uuid.UUID, Path()],
    payload: PlotChoice,
    principal: CurrentPrincipal,
    db: DbSession,
) -> dict[str, str | None]:
    """Ordnet ein Foto von Hand zu oder hebt die Zuordnung auf. Abweichungen werden gemeldet."""
    photo = await load_photo(db, principal, photo_id)
    if photo.survey_id is None:
        raise ValidationFailedError(fields=["survey_id"])
    survey = await db.get(Survey, photo.survey_id)
    assert survey is not None
    ensure_open(survey)
    before = {"plot_id": str(photo.plot_id) if photo.plot_id else None}
    if payload.plot_id is None:
        photo.plot_id = None
        photo.plot_source = None
        photo.plot_note = None
        result = await assign.assign_photo(db, photo)
    else:
        plot = await db.get(Plot, payload.plot_id)
        if plot is None or plot.survey_id != survey.id:
            raise ValidationFailedError(fields=["plot_id"])
        photo.plot_id = plot.id
        photo.plot_source = Provenance.REVIEW
        result = await assign.assign_photo(db, photo)
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="foto.probeflaeche",
        object_type="photo",
        object_id=photo.id,
        before=before,
        after=result.as_json(),
    )
    return result.as_json()
