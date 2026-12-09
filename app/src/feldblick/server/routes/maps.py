"""Kartenansicht einer Erhebung in einer Antwort.

Die Karte zeigt Fotos mit Ort, Probeflächen, georeferenzierte Kronen, die Umrisse
georeferenzierter Luftbilder und als Kontext die Landbedeckung aus dem Lebensraumkontext.
Schutzgebiete kommen über `/protected-areas` mit dem Ausschnitt der Karte. Dieselben Angaben
speisen die Listenansicht der Oberfläche.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import exists, func, or_, select

from feldblick.analysis.detections import in_current_analysis
from feldblick.db.models import (
    Detection,
    DetectionKind,
    HabitatContext,
    Photo,
    Plot,
    ResultStatus,
    SpeciesPrediction,
    Survey,
)
from feldblick.geo.worldcover import CLASSES
from feldblick.review.service import REASON_GROUPS
from feldblick.server.deps import Access, ApiScope, CurrentPrincipal, DbSession, access
from feldblick.server.routes.composition import load_survey

router = APIRouter(prefix="/api/v1", tags=["Erhebungen"])

LANDCOVER_SOURCE = "ESA WorldCover 10 m 2021 v200, CC BY 4.0"


def _collection(features: list[dict[str, Any]]) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": features}


def _landcover(context: HabitatContext | None) -> int | None:
    if context is None or not context.landcover_class:
        return None
    try:
        return int(context.landcover_class)
    except ValueError:
        return None


@router.get("/surveys/{survey_id}/map", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def survey_map(
    survey_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> dict[str, Any]:
    """Fotos, Probeflächen, Kronen, Luftbildumrisse und Landbedeckung einer Erhebung als GeoJSON.

    Der Umriss eines Luftbilds nennt seine Ecken in der Reihenfolge des Bildes: oben links, oben
    rechts, unten rechts, unten links. So lässt sich die Vorschau lagerichtig auf die Karte legen.
    Jedes Foto nennt mit `location_accuracy_m` den Halbmesser seiner Ortsunsicherheit in Metern
    und mit `location_source` die Herkunft des Orts.
    """
    survey = await load_survey(db, principal, survey_id)
    area = await db.scalar(select(func.ST_AsGeoJSON(Survey.area)).where(Survey.id == survey.id))
    extent = await db.scalar(
        select(func.ST_AsGeoJSON(func.ST_Envelope(func.ST_Collect(Plot.geom)))).where(
            Plot.survey_id == survey.id
        )
    )

    uncertain = exists().where(
        SpeciesPrediction.photo_id == Photo.id,
        SpeciesPrediction.current.is_(True),
        SpeciesPrediction.needs_review.is_(True),
        SpeciesPrediction.status == ResultStatus.PROPOSED,
        # Unsicher wie im Filter der Prüfliste. Hinweise allein machen nichts unsicher, und
        # Ausschnitte eines Clusters gehören wie dort nicht dazu.
        ~SpeciesPrediction.params.has_key("cluster"),
        or_(*(SpeciesPrediction.review_reasons.contains([r]) for r in REASON_GROUPS["unsicher"])),
    )
    photo_rows = (
        await db.execute(
            select(
                Photo,
                func.ST_X(Photo.location),
                func.ST_Y(Photo.location),
                uncertain.label("uncertain"),
                func.ST_AsGeoJSON(Photo.footprint),
            )
            .where(Photo.survey_id == survey.id)
            .order_by(Photo.created_at)
        )
    ).all()
    photo_ids = [row[0].id for row in photo_rows]
    plot_rows = (
        await db.execute(
            select(Plot, func.ST_AsGeoJSON(Plot.geom))
            .where(Plot.survey_id == survey.id)
            .order_by(Plot.code)
        )
    ).all()
    plot_ids = [row[0].id for row in plot_rows]
    contexts = (
        (
            await db.execute(
                select(HabitatContext).where(
                    HabitatContext.current.is_(True),
                    (HabitatContext.photo_id.in_(photo_ids))
                    | (HabitatContext.plot_id.in_(plot_ids)),
                )
            )
        )
        .scalars()
        .all()
        if photo_ids or plot_ids
        else []
    )
    by_photo = {c.photo_id: c for c in contexts if c.photo_id}
    by_plot = {c.plot_id: c for c in contexts if c.plot_id}
    codes = {plot.id: plot.code for plot, _ in plot_rows}

    photos: list[dict[str, Any]] = []
    without_location: list[dict[str, Any]] = []
    aerials: list[dict[str, Any]] = []
    for photo, lon, lat, is_uncertain, footprint in photo_rows:
        properties = {
            "id": str(photo.id),
            "file_name": photo.file_name,
            "status": photo.status.value,
            "capture_kind": photo.capture_kind.value if photo.capture_kind else None,
            "uncertain": bool(is_uncertain),
            "plot": codes.get(photo.plot_id) if photo.plot_id else None,
            "landcover": _landcover(by_photo.get(photo.id)),
            "captured_at": photo.captured_at.isoformat() if photo.captured_at else None,
            # Halbmesser der Ortsunsicherheit und Herkunft des Orts. Die Karte zeigt damit, ob
            # ein Punkt für einen Ort im Gelände steht oder für ein Gebiet.
            "location_accuracy_m": photo.location_accuracy_m,
            "location_source": photo.location_source.value if photo.location_source else None,
        }
        if footprint:
            aerials.append(
                {
                    "type": "Feature",
                    "id": str(photo.id),
                    "geometry": json.loads(footprint),
                    "properties": {"id": str(photo.id), "file_name": photo.file_name},
                }
            )
        if lon is None or lat is None:
            without_location.append(properties)
            continue
        photos.append(
            {
                "type": "Feature",
                "id": str(photo.id),
                "geometry": {"type": "Point", "coordinates": [float(lon), float(lat)]},
                "properties": properties,
            }
        )

    plots = [
        {
            "type": "Feature",
            "id": str(plot.id),
            "geometry": json.loads(geometry),
            "properties": {
                "id": str(plot.id),
                "code": plot.code,
                "area_m2": round(plot.area_m2, 1),
                "origin": plot.origin.value,
                "landcover": _landcover(by_plot.get(plot.id)),
            },
        }
        for plot, geometry in plot_rows
    ]

    crown_rows = (
        (
            await db.execute(
                select(Detection, func.ST_AsGeoJSON(Detection.geom)).where(
                    Detection.photo_id.in_(photo_ids),
                    Detection.kind == DetectionKind.CROWN,
                    Detection.geom.is_not(None),
                    Detection.status != ResultStatus.REJECTED,
                    in_current_analysis(),
                )
            )
        ).all()
        if photo_ids
        else []
    )
    crowns = [
        {
            "type": "Feature",
            "id": str(detection.id),
            "geometry": json.loads(geometry),
            "properties": {
                "id": str(detection.id),
                "photo_id": str(detection.photo_id),
                "probability": detection.probability,
                "area_m2": detection.area_m2,
                "status": detection.status.value,
            },
        }
        for detection, geometry in crown_rows
    ]

    used = {
        code
        for code in [p["properties"]["landcover"] for p in photos + plots]
        + [p["landcover"] for p in without_location]
        if code is not None
    }
    return {
        "survey_id": str(survey.id),
        "area": json.loads(area) if area else None,
        "plot_extent": json.loads(extent) if extent else None,
        "photos": _collection(photos),
        "photos_without_location": without_location,
        "plots": _collection(plots),
        "crowns": _collection(crowns),
        "aerials": _collection(aerials),
        "landcover": {
            "source": LANDCOVER_SOURCE,
            "classes": {
                str(code): {"de": CLASSES[code][0], "en": CLASSES[code][1]}
                for code in sorted(used)
                if code in CLASSES
            },
        },
    }
