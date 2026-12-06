"""Dichte je Probefläche und Schätzung je Erhebung mit Hochrechnung und Annahmen."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis import density
from feldblick.db.models import CaptureKind, CountResult, ModelRegistry, Photo, Plot, Survey
from feldblick.server.deps import Access, ApiScope, CurrentPrincipal, DbSession, access
from feldblick.server.routes.composition import load_survey
from feldblick.server.routes.counts import density_of, group_texts, markings_of

router = APIRouter(prefix="/api/v1", tags=["Dichte"])

DETECTION_TASK = "detection"


class DensityEstimate(BaseModel):
    survey_id: str
    object_set: str
    group: str
    label: dict[str, str]
    sampling_design: str
    total_area_m2: float | None
    plots: list[dict[str, Any]]
    n_plots: int
    density: dict[str, Any] | None
    detection_correction: dict[str, Any] | None
    extrapolation: dict[str, Any] | None
    hints: list[dict[str, Any]]
    assumptions: list[dict[str, str]]
    unit: str


async def plot_density(
    db: AsyncSession, plot: Plot, object_set: str, group: str
) -> tuple[density.PlotDensity | None, list[CountResult]]:
    """Gepoolte Dichte einer Probefläche aus den Zählungen ihrer Draufsichten."""
    photos = list(
        await db.scalars(
            select(Photo)
            .where(Photo.plot_id == plot.id, Photo.capture_kind == CaptureKind.TOPDOWN)
            .order_by(Photo.created_at)
        )
    )
    total_count, total_area, used, corrected_any = 0.0, 0.0, 0, False
    total_lower, total_upper = 0.0, 0.0
    sources: list[str] = []
    rows: list[CountResult] = []
    for photo in photos:
        row = await db.scalar(
            select(CountResult).where(
                CountResult.photo_id == photo.id,
                CountResult.object_set == object_set,
                CountResult.group_name == group,
                CountResult.current,
            )
        )
        if row is None:
            continue
        markings = await markings_of(db, row)
        result = await density_of(db, photo, row, markings)
        if result is None:
            continue
        area = float(result["area_m2"])
        per_area = result.get("corrected") or result["automatic"]
        corrected_any = corrected_any or "corrected" in result
        total_count += float(per_area["expected"]) * area
        total_lower += float(per_area["lower"]) * area
        total_upper += float(per_area["upper"]) * area
        total_area += area
        sources.append(str(result["source"]))
        rows.append(row)
        used += 1
    if used == 0 or total_area <= 0:
        return None, rows
    return (
        density.PlotDensity(
            plot_id=str(plot.id),
            code=plot.code,
            area_m2=round(total_area, 4),
            count=round(total_count, 4),
            density=total_count / total_area,
            photos=used,
            source="rahmen" if "rahmen" in sources else "probeflaeche",
            corrected=corrected_any,
            lower=total_lower / total_area,
            upper=total_upper / total_area,
        ),
        rows,
    )


async def detection_performance(
    db: AsyncSession, model: str, object_set: str, group: str
) -> density.Detection | None:
    """Erkennungsleistung aus dem Modellregister, wie sie der Validierungslauf ablegt."""
    entry = await db.scalar(
        select(ModelRegistry).where(
            ModelRegistry.task == DETECTION_TASK,
            ModelRegistry.name == model,
            ModelRegistry.active,
        )
    )
    if entry is None:
        return None
    performance = (entry.config.get("leistung") or {}).get(f"{object_set}/{group}")
    if not performance:
        return None
    return density.Detection(
        true_positives=int(performance["tp"]),
        false_positives=int(performance["fp"]),
        false_negatives=int(performance["fn"]),
        source={
            "modell": model,
            "datensatz": performance.get("datensatz"),
            "lauf": performance.get("lauf"),
            "konfiguration": entry.config_version,
        },
    )


@router.get(
    "/surveys/{survey_id}/density", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def survey_density(
    survey_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    object_set: str = "blueten",
    group: str = "bluete",
    replicates: Annotated[
        int, Query(ge=density.MIN_REPLICATES, le=density.MAX_REPLICATES)
    ] = density.DEFAULT_REPLICATES,
    seed: Annotated[int, Query(ge=0, le=2**31 - 1)] = density.DEFAULT_SEED,
    correct_detection: bool = False,
) -> DensityEstimate:
    """Mittlere Dichte je Quadratmeter mit 95-Prozent-Intervall, Hochrechnung nur mit Plan."""
    survey: Survey = await load_survey(db, principal, survey_id)
    plots = list(
        await db.scalars(select(Plot).where(Plot.survey_id == survey.id).order_by(Plot.code))
    )
    values: list[density.PlotDensity] = []
    rows: list[CountResult] = []
    for plot in plots:
        value, used = await plot_density(db, plot, object_set, group)
        rows.extend(used)
        if value is not None:
            values.append(value)
    detection = None
    hints: list[dict[str, Any]] = []
    if correct_detection:
        models = sorted({r.model for r in rows})
        if len(models) == 1:
            detection = await detection_performance(db, models[0], object_set, group)
        if detection is None:
            hints.append({"code": "keine_erkennungsleistung"})
    result = density.estimate(
        values,
        survey.sampling_design.value,
        survey.total_area_m2,
        replicates=replicates,
        seed=seed,
        detection=detection,
        calibrated=bool(rows) and all(r.calibrated for r in rows),
    )
    return DensityEstimate(
        survey_id=str(survey.id),
        object_set=object_set,
        group=group,
        label=group_texts(object_set, group),
        sampling_design=survey.sampling_design.value,
        total_area_m2=survey.total_area_m2,
        plots=[
            {
                "plot_id": v.plot_id,
                "code": v.code,
                "area_m2": v.area_m2,
                "count": v.count,
                "density": round(v.density, 6),
                "lower": round(v.lower, 6) if v.lower is not None else None,
                "upper": round(v.upper, 6) if v.upper is not None else None,
                "photos": v.photos,
                "source": v.source,
                "corrected": v.corrected,
            }
            for v in values
        ],
        n_plots=result["n_plots"],
        density=result["density"],
        detection_correction=result["detection_correction"],
        extrapolation=result["extrapolation"],
        hints=hints + result["hints"],
        assumptions=result["assumptions"],
        unit="1/m²",
    )
