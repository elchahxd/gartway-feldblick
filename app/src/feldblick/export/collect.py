"""Sammelt die Daten einer Erhebung oder eines Projekts für den Export.

Alle Listen sind fest sortiert, damit gleiche Daten und gleiche Optionen dieselben Dateien
ergeben. Koordinaten werden hier verallgemeinert, wenn die Option gesetzt ist oder ein
sensibles Taxon im Export vorkommt. Dann entfallen auch Umrisse von Gebiet, Probeflächen
und Erkennungen.
"""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis import density
from feldblick.analysis.detections import in_current_analysis
from feldblick.config import to_local
from feldblick.db.models import (
    CountResult,
    Detection,
    Photo,
    Plot,
    Project,
    ResultStatus,
    Review,
    ReviewStatus,
    ReviewTarget,
    SpeciesPrediction,
    Survey,
    Taxon,
)
from feldblick.external.gbif import Cell
from feldblick.taxa import sensitive as sensitive_taxa

Format = Literal["csv", "geojson", "dwca"]
FORMATS: tuple[Format, ...] = ("csv", "geojson", "dwca")
CONFIRMED = (ResultStatus.CONFIRMED, ResultStatus.CORRECTED)
EARTH_RADIUS_M = 6_371_008.8


@dataclass(frozen=True)
class Options:
    format: Format
    confirmed_only: bool = False
    generalize: bool = False
    include_photos: bool = True
    language: Literal["de", "en"] = "de"

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Options:
        kind = params.get("format")
        if kind not in FORMATS:
            raise ValueError("Unbekanntes Format.")
        language: Literal["de", "en"] = "en" if params.get("language") == "en" else "de"
        return cls(
            format=kind,
            confirmed_only=bool(params.get("confirmed_only")),
            generalize=bool(params.get("generalize")),
            include_photos=bool(params.get("include_photos", True)),
            language=language,
        )

    def as_json(self) -> dict[str, Any]:
        return {
            "format": self.format,
            "confirmed_only": self.confirmed_only,
            "generalize": self.generalize,
            "include_photos": self.include_photos,
            "language": self.language,
        }


def distance_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Großkreisabstand in Metern."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


@dataclass
class Place:
    lon: float
    lat: float
    uncertainty_m: float | None = None
    generalized: bool = False

    def generalize(self, size: float) -> Place:
        """Mitte der Rasterzelle. Die Unsicherheit wächst um die halbe Zellendiagonale."""
        cell = Cell.around(self.lat, self.lon, size)
        corner = distance_m(cell.lon, cell.lat, cell.lon + size / 2, cell.lat + size / 2)
        own = self.uncertainty_m or 0.0
        return Place(cell.lon, cell.lat, round(corner + own), generalized=True)


@dataclass
class SurveyItem:
    survey: Survey
    place: Place | None
    bbox: tuple[float, float, float, float] | None
    wkt: str | None


@dataclass
class PlotItem:
    plot: Plot
    place: Place
    geojson: dict[str, Any] | None
    wkt: str | None


@dataclass
class PhotoItem:
    photo: Photo
    place: Place | None


@dataclass
class Identification:
    row: SpeciesPrediction
    taxon: Taxon | None
    confirmed: bool
    review: Review | None


@dataclass
class Shape:
    detection: Detection
    geojson: dict[str, Any] | None


@dataclass
class Data:
    project: Project
    scope: Literal["survey", "project"]
    scope_id: uuid.UUID
    options: Options
    cell_degrees: float
    surveys: list[SurveyItem] = field(default_factory=list)
    plots: list[PlotItem] = field(default_factory=list)
    photos: list[PhotoItem] = field(default_factory=list)
    identifications: list[Identification] = field(default_factory=list)
    counts: list[CountResult] = field(default_factory=list)
    shapes: list[Shape] = field(default_factory=list)
    densities: list[dict[str, Any]] = field(default_factory=list)
    cover: list[dict[str, Any]] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)
    generalized: bool = False
    # Schutzbedarf wegen sensibler Taxa, bestimmt vor jedem Filter der Optionen.
    protected: bool = False

    def photo(self, photo_id: uuid.UUID) -> PhotoItem | None:
        return next((p for p in self.photos if p.photo.id == photo_id), None)

    def period(self) -> tuple[date | None, date | None]:
        """Zeitraum aus den Erhebungen, ergänzt um die Aufnahmezeiten der Fotos."""
        days = [local_day(p.photo.captured_at) for p in self.photos if p.photo.captured_at]
        days += [s.survey.start_date for s in self.surveys if s.survey.start_date]
        days += [s.survey.end_date for s in self.surveys if s.survey.end_date]
        return (min(days), max(days)) if days else (None, None)

    def bounds(self) -> tuple[float, float, float, float] | None:
        """West, Süd, Ost, Nord über Gebiete, Probeflächen und Fotos."""
        xs: list[float] = []
        ys: list[float] = []
        for s in self.surveys:
            if s.bbox:
                xs += [s.bbox[0], s.bbox[2]]
                ys += [s.bbox[1], s.bbox[3]]
            elif s.place:
                xs.append(s.place.lon)
                ys.append(s.place.lat)
        places = [p.place for p in self.plots] + [p.place for p in self.photos]
        for place in places:
            if place is not None:
                xs.append(place.lon)
                ys.append(place.lat)
        if not xs:
            return None
        return min(xs), min(ys), max(xs), max(ys)


def _place(lon: float | None, lat: float | None, accuracy: float | None = None) -> Place | None:
    if lon is None or lat is None:
        return None
    return Place(float(lon), float(lat), accuracy)


def _radius(geojson: dict[str, Any], center: Place) -> float:
    """Abstand vom Mittelpunkt zur entferntesten Ecke, als Unsicherheit der Probefläche."""
    ring = geojson["coordinates"][0]
    return max(distance_m(center.lon, center.lat, x, y) for x, y in ring)


async def _surveys(db: AsyncSession, project: Project, scope: str, scope_id: Any) -> list[Any]:
    statement = select(
        Survey,
        func.ST_AsText(Survey.area),
        func.ST_XMin(Survey.area),
        func.ST_YMin(Survey.area),
        func.ST_XMax(Survey.area),
        func.ST_YMax(Survey.area),
        func.ST_X(func.ST_Centroid(Survey.area)),
        func.ST_Y(func.ST_Centroid(Survey.area)),
    )
    if scope == "survey":
        statement = statement.where(Survey.id == scope_id)
    else:
        statement = statement.where(Survey.project_id == project.id)
    return list((await db.execute(statement.order_by(Survey.created_at, Survey.id))).all())


async def collect(
    db: AsyncSession,
    *,
    scope: Literal["survey", "project"],
    scope_id: uuid.UUID,
    options: Options,
    cell_degrees: float,
) -> Data:
    if scope == "survey":
        found_survey = await db.get(Survey, scope_id)
        if found_survey is None:
            raise LookupError("Erhebung nicht gefunden.")
        project = await db.get(Project, found_survey.project_id)
    else:
        project = await db.get(Project, scope_id)
    if project is None:
        raise LookupError("Projekt nicht gefunden.")
    data = Data(project, scope, scope_id, options, cell_degrees)

    for survey, wkt, xmin, ymin, xmax, ymax, cx, cy in await _surveys(db, project, scope, scope_id):
        bbox = (xmin, ymin, xmax, ymax) if xmin is not None else None
        data.surveys.append(SurveyItem(survey, _place(cx, cy), bbox, wkt))
    survey_ids = [s.survey.id for s in data.surveys]

    if survey_ids:
        rows = await db.execute(
            select(
                Plot,
                func.ST_AsGeoJSON(Plot.geom),
                func.ST_AsText(Plot.geom),
                func.ST_X(func.ST_Centroid(Plot.geom)),
                func.ST_Y(func.ST_Centroid(Plot.geom)),
            )
            .where(Plot.survey_id.in_(survey_ids))
            .order_by(Plot.survey_id, Plot.code)
        )
        for plot, geojson_text, wkt, cx, cy in rows.all():
            geojson = json.loads(geojson_text)
            center = Place(float(cx), float(cy))
            center.uncertainty_m = round(_radius(geojson, center), 1)
            data.plots.append(PlotItem(plot, center, geojson, wkt))

    photos = select(Photo, func.ST_X(Photo.location), func.ST_Y(Photo.location))
    if scope == "survey":
        photos = photos.where(Photo.survey_id == scope_id)
    else:
        photos = photos.where(Photo.project_id == project.id)
    for photo, x, y in (await db.execute(photos.order_by(Photo.created_at, Photo.id))).all():
        data.photos.append(PhotoItem(photo, _place(x, y, photo.location_accuracy_m)))
    photo_ids = [p.photo.id for p in data.photos]
    in_scope = select(Photo.id).where(
        Photo.survey_id == scope_id if scope == "survey" else Photo.project_id == project.id
    )
    data.protected = await sensitive_taxa.protection_required(db, in_scope)

    if photo_ids:
        await _identifications(db, data, photo_ids)
        data.counts = list(
            await db.scalars(
                select(CountResult)
                .where(CountResult.photo_id.in_(photo_ids), CountResult.current)
                .order_by(CountResult.photo_id, CountResult.object_set, CountResult.group_name)
            )
        )
        shapes = await db.execute(
            select(Detection, func.ST_AsGeoJSON(Detection.geom))
            .where(
                Detection.photo_id.in_(photo_ids),
                Detection.status != ResultStatus.REJECTED,
                in_current_analysis(),
            )
            .order_by(Detection.photo_id, Detection.created_at, Detection.id)
        )
        data.shapes = [Shape(d, json.loads(text) if text else None) for d, text in shapes.all()]

    await _densities(db, data)
    await _cover(db, data)
    _generalize(data)
    return data


async def _identifications(db: AsyncSession, data: Data, photo_ids: list[uuid.UUID]) -> None:
    rows = list(
        await db.scalars(
            select(SpeciesPrediction)
            .where(
                SpeciesPrediction.photo_id.in_(photo_ids),
                SpeciesPrediction.current,
                SpeciesPrediction.status != ResultStatus.REJECTED,
            )
            .order_by(SpeciesPrediction.photo_id, SpeciesPrediction.created_at)
        )
    )
    if data.options.confirmed_only:
        rows = [r for r in rows if r.status in CONFIRMED]
    taxon_ids = {r.final_taxon_id or r.top_taxon_id for r in rows} - {None}
    taxa = (
        {t.id: t for t in await db.scalars(select(Taxon).where(Taxon.id.in_(taxon_ids)))}
        if taxon_ids
        else {}
    )
    reviews: dict[uuid.UUID, Review] = {}
    if rows:
        found = await db.scalars(
            select(Review)
            .where(
                Review.target == ReviewTarget.SPECIES,
                Review.target_id.in_([r.id for r in rows]),
                Review.status == ReviewStatus.FINAL,
            )
            .order_by(Review.created_at)
        )
        for review in found:
            reviews[review.target_id] = review
    for row in rows:
        confirmed = row.status in CONFIRMED
        taxon_id = row.final_taxon_id if confirmed else row.top_taxon_id
        data.identifications.append(
            Identification(
                row,
                taxa.get(taxon_id) if taxon_id is not None else None,
                confirmed,
                reviews.get(row.id) if confirmed else None,
            )
        )


async def _densities(db: AsyncSession, data: Data) -> None:
    """Dichte je Probefläche und Schätzung je Erhebung für jede gezählte Gruppe."""
    from feldblick.server.routes.counts import group_texts
    from feldblick.server.routes.density import plot_density

    for item in data.surveys:
        survey = item.survey
        survey_photos = {p.photo.id for p in data.photos if p.photo.survey_id == survey.id}
        rows = [c for c in data.counts if c.photo_id in survey_photos]
        groups = sorted({(r.object_set, r.group_name) for r in rows})
        plots = [p.plot for p in data.plots if p.plot.survey_id == survey.id]
        for object_set, group in groups:
            label = group_texts(object_set, group)
            values: list[density.PlotDensity] = []
            used: list[CountResult] = []
            for plot in plots:
                value, counted = await plot_density(db, plot, object_set, group)
                used.extend(counted)
                if value is None:
                    continue
                values.append(value)
                data.densities.append(
                    {
                        "level": "plot",
                        "survey_id": survey.id,
                        "plot_id": plot.id,
                        "object_set": object_set,
                        "group": group,
                        "label": label,
                        "count": round(value.count, 4),
                        "area_m2": value.area_m2,
                        "density": round(value.density, 6),
                        "photos": value.photos,
                        "source": value.source,
                        "corrected": value.corrected,
                        "models": sorted({f"{r.model} {r.model_revision}" for r in counted}),
                    }
                )
            if not values:
                continue
            result = density.estimate(
                values,
                survey.sampling_design.value,
                survey.total_area_m2,
                calibrated=bool(used) and all(r.calibrated for r in used),
            )
            data.densities.append(
                {
                    "level": "survey",
                    "survey_id": survey.id,
                    "plot_id": None,
                    "object_set": object_set,
                    "group": group,
                    "label": label,
                    "n_plots": result["n_plots"],
                    "density": result["density"],
                    "extrapolation": result["extrapolation"],
                    "assumptions": result["assumptions"],
                    "hints": [h["code"] for h in result["hints"]],
                    "models": sorted({f"{r.model} {r.model_revision}" for r in used}),
                }
            )


async def _cover(db: AsyncSession, data: Data) -> None:
    """Flächenanteile je Klasse und Probefläche aus der Strukturanalyse."""
    from feldblick.server.routes.composition import _class_info, _plot_shares

    for item in data.plots:
        shares = await _plot_shares(db, item.plot)
        if not shares["analysed_photos"]:
            continue
        mean: dict[str, float] = shares["all"]
        info = {i["key"]: i for i in await _class_info(db, sorted(mean))}
        for key in sorted(mean):
            entry = info.get(key, {})
            taxon_id = int(key.removeprefix("taxon:")) if key.startswith("taxon:") else None
            data.cover.append(
                {
                    "plot_id": item.plot.id,
                    "key": key,
                    "share": round(mean[key], 6),
                    "label": entry.get("label", {"de": key, "en": key}),
                    "scientific_name": entry.get("scientific_name"),
                    "taxon_id": taxon_id,
                    "photos": shares["analysed_photos"],
                }
            )
    cover_taxa = {c["taxon_id"] for c in data.cover} - {None}
    if cover_taxa:
        found = await db.scalars(select(Taxon).where(Taxon.id.in_(cover_taxa)))
        taxa = {t.id: t for t in found}
        for entry in data.cover:
            entry["taxon"] = taxa.get(entry["taxon_id"]) if entry["taxon_id"] else None


def _generalize(data: Data) -> None:
    """Verallgemeinert alle Orte, auf Wunsch oder zwingend bei Schutzbedarf.

    Keine Option des Exports hebt die zwingende Verallgemeinerung auf."""
    forced = data.protected
    if not (data.options.generalize or forced):
        return
    data.generalized = True
    data.hints.append("verallgemeinert_wegen_sensibler_taxa" if forced else "verallgemeinert")
    size = data.cell_degrees
    for survey in data.surveys:
        survey.place = survey.place.generalize(size) if survey.place else None
        survey.bbox, survey.wkt = None, None
    for plot in data.plots:
        plot.place = plot.place.generalize(size)
        plot.geojson, plot.wkt = None, None
    for photo in data.photos:
        photo.place = photo.place.generalize(size) if photo.place else None
    for shape in data.shapes:
        shape.geojson = None


def iso(value: datetime | date | None) -> str:
    """Datum oder Zeitpunkt nach ISO 8601. Zeitpunkte stehen in Ortszeit mit Versatz."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return to_local(value).isoformat()
    return value.isoformat()


def local_day(value: datetime) -> date:
    """Kalendertag eines Zeitpunkts in der Zeitzone der Instanz."""
    return to_local(value).date()
