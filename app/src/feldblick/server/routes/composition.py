"""Benennung der Cluster und Vegetationszusammensetzung je Probefläche und Erhebung."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

import numpy as np
from fastapi import APIRouter
from fastapi import Path as PathParam
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.analysis import composition
from feldblick.db.models import (
    CaptureKind,
    Photo,
    Plot,
    ReviewTarget,
    StructureCluster,
    StructureProjection,
    StructureResult,
    Survey,
    Taxon,
)
from feldblick.errors import NotFoundError, ValidationFailedError
from feldblick.review import service as review_service
from feldblick.server.deps import (
    Access,
    ApiScope,
    CurrentPrincipal,
    DbSession,
    access,
    require_project,
)
from feldblick.server.inputs import MAX_ID, MAX_INT
from feldblick.server.routes.structure import load_result

router = APIRouter(prefix="/api/v1", tags=["Zusammensetzung"])

INDEX_NOTE = {
    "de": "Vielfalt über die benannten Klassen. Sammelklassen wie Gräser oder Kräuter "
    "umfassen viele Arten, die Werte sind deshalb keine Artenvielfalt.",
    "en": "Diversity across the named classes. Classes such as grasses or herbs contain "
    "many species, so the values are not species diversity.",
}
INDEX_NOTE_TAXA = {
    "de": "Vielfalt über die benannten Taxa auf Grundlage der Deckung im Bild.",
    "en": "Diversity across the named taxa based on cover in the image.",
}
SHARE_NOTE = {
    "de": "Anteile sind Flächenanteile im Bild, gemittelt über die Draufsichten einer "
    "Probefläche. Nicht benannte Cluster, Schatten und Sonstiges zählen nicht zur Matrix.",
    "en": "Shares are fractions of the image area, averaged over the top-down photos of a "
    "plot. Unnamed clusters, shadow and other do not enter the matrix.",
}


class CoverClassInfo(BaseModel):
    key: str
    label: dict[str, str]
    vegetation: bool


@router.get("/cover-classes", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def cover_classes() -> list[CoverClassInfo]:
    """Deckungsklassen, mit denen Fachleute Cluster benennen können."""
    return [
        CoverClassInfo(key=c.key, label={"de": c.de, "en": c.en}, vegetation=c.vegetation)
        for c in composition.COVER_CLASSES.values()
    ]


async def shared_group(db: AsyncSession, result: StructureResult) -> list[uuid.UUID]:
    """Ergebnisse, deren Cluster dieselbe Bedeutung haben wie die dieses Ergebnisses.

    Das sind die aktuellen Ergebnisse, die den Zentren einer geteilten Projektion
    zugeordnet wurden, und das Ergebnis, aus dem diese Projektion stammt."""
    projections: set[uuid.UUID] = set()
    if result.params.get("shared_clusters") and result.projection_id is not None:
        projections.add(result.projection_id)
    sources = await db.scalars(
        select(StructureProjection.id).where(
            StructureProjection.params["quelle_ergebnis"].astext == str(result.id),
            StructureProjection.params["cluster_geteilt"].astext == "true",
        )
    )
    projections.update(sources)
    if not projections:
        return [result.id]
    members = set(
        await db.scalars(
            select(StructureResult.id).where(
                StructureResult.projection_id.in_(projections),
                StructureResult.current,
                StructureResult.params["shared_clusters"].astext == "true",
            )
        )
    )
    origin = await db.scalars(
        select(StructureProjection.params["quelle_ergebnis"].astext).where(
            StructureProjection.id.in_(projections)
        )
    )
    for value in origin:
        if value:
            source = await db.get(StructureResult, uuid.UUID(value))
            if source is not None and source.current:
                members.add(source.id)
    members.add(result.id)
    return sorted(members)


class ClusterName(BaseModel):
    """Genau eine Angabe benennt den Cluster, keine Angabe entfernt die Benennung."""

    cover_class: str | None = Field(default=None, max_length=40)
    taxon_id: int | None = Field(default=None, ge=1, le=MAX_ID)
    comment: str = Field(default="", max_length=2000)


class ClusterNamed(BaseModel):
    result_id: str
    index: int
    label: str | None
    label_taxon_id: int | None
    named_at: datetime | None
    applied_to: int


@router.put(
    "/structure/{result_id}/clusters/{index}",
    dependencies=[access(Access.REVIEWER, ApiScope.JOBS)],
)
async def name_cluster(
    result_id: uuid.UUID,
    index: Annotated[int, PathParam(ge=0, le=MAX_INT)],
    payload: ClusterName,
    principal: CurrentPrincipal,
    db: DbSession,
) -> ClusterNamed:
    """Benennt einen Cluster mit einer Deckungsklasse oder einem Taxon.

    Teilen sich Ergebnisse einer Erhebung Projektion und Cluster, gilt die Benennung
    für denselben Cluster in allen aktuellen Ergebnissen dieser Projektion."""
    result, _photo = await load_result(db, principal, result_id)
    if payload.cover_class is not None and payload.taxon_id is not None:
        raise ValidationFailedError(fields=["cover_class", "taxon_id"])
    if payload.cover_class is not None and payload.cover_class not in composition.COVER_CLASSES:
        raise ValidationFailedError(fields=["cover_class"])
    taxon = await db.get(Taxon, payload.taxon_id) if payload.taxon_id is not None else None
    if payload.taxon_id is not None and taxon is None:
        raise ValidationFailedError(fields=["taxon_id"])
    targets = await shared_group(db, result)
    clusters = list(
        await db.scalars(
            select(StructureCluster).where(
                StructureCluster.result_id.in_(targets), StructureCluster.index == index
            )
        )
    )
    own = next((c for c in clusters if c.result_id == result.id), None)
    if own is None:
        raise NotFoundError()
    before = {"label": own.label, "label_taxon_id": own.label_taxon_id}
    named = payload.cover_class is not None or taxon is not None
    now = datetime.now(UTC) if named else None
    for cluster in clusters:
        cluster.label = payload.cover_class or (taxon.scientific_name if taxon else None)
        cluster.label_taxon_id = taxon.id if taxon else None
        cluster.named_by = principal.account_id if named else None
        cluster.named_at = now
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action="cluster.benennen",
        object_type="structure_result",
        object_id=result.id,
        before=before | {"index": index},
        after={
            "index": index,
            "label": own.label,
            "label_taxon_id": own.label_taxon_id,
            "ergebnisse": len(clusters),
        },
    )
    await review_service.record(
        db,
        actor=principal.account_id,
        photo=_photo,
        target=ReviewTarget.CLUSTER,
        target_id=own.id,
        action="benennen" if named else "benennung_entfernen",
        before=before | {"index": index},
        after={"label": own.label, "label_taxon_id": own.label_taxon_id, "index": index},
        comment=payload.comment,
        model_snapshot={"ergebnis": str(result.id), "encoder": result.encoder},
    )
    return ClusterNamed(
        result_id=str(result.id),
        index=index,
        label=own.label,
        label_taxon_id=own.label_taxon_id,
        named_at=own.named_at,
        applied_to=len(clusters),
    )


# --- Zusammensetzung ----------------------------------------------------------------


async def load_survey(db: AsyncSession, principal: Any, survey_id: uuid.UUID) -> Survey:
    survey = await db.get(Survey, survey_id)
    if survey is None:
        raise NotFoundError()
    await require_project(db, principal, survey.project_id)
    return survey


async def _plot_shares(db: AsyncSession, plot: Plot) -> dict[str, Any]:
    """Flächenanteile je Klasse, gemittelt über die analysierten Draufsichten der Probefläche."""
    photos = list(
        await db.scalars(
            select(Photo)
            .where(Photo.plot_id == plot.id, Photo.capture_kind == CaptureKind.TOPDOWN)
            .order_by(Photo.created_at)
        )
    )
    per_photo: list[dict[str, float]] = []
    results: list[str] = []
    for photo in photos:
        result = await composition.current_structure(db, photo.id)
        if result is None:
            continue
        shares: dict[str, float] = {}
        rows = await db.scalars(
            select(StructureCluster).where(StructureCluster.result_id == result.id)
        )
        for cluster in rows:
            key = composition.class_key(cluster)
            shares[key] = shares.get(key, 0.0) + float(cluster.area_fraction)
        per_photo.append(shares)
        results.append(str(result.id))
    keys = sorted({k for shares in per_photo for k in shares})
    mean = (
        {k: sum(s.get(k, 0.0) for s in per_photo) / len(per_photo) for k in keys}
        if per_photo
        else {}
    )
    return {
        "plot_id": str(plot.id),
        "code": plot.code,
        "photos": len(photos),
        "analysed_photos": len(per_photo),
        "structure_results": results,
        "all": mean,
    }


async def _class_info(db: AsyncSession, keys: list[str]) -> list[dict[str, Any]]:
    """Beschriftungen der Klassen. Für Taxa mit wissenschaftlichem Namen."""
    taxon_ids = [
        int(k.removeprefix(composition.TAXON_PREFIX))
        for k in keys
        if k.startswith(composition.TAXON_PREFIX)
    ]
    taxa = (
        {t.id: t for t in await db.scalars(select(Taxon).where(Taxon.id.in_(taxon_ids)))}
        if taxon_ids
        else {}
    )
    info: list[dict[str, Any]] = []
    for key in keys:
        if key.startswith(composition.TAXON_PREFIX):
            taxon = taxa.get(int(key.removeprefix(composition.TAXON_PREFIX)))
            name = taxon.scientific_name if taxon else key
            info.append(
                {
                    "key": key,
                    "kind": "taxon",
                    "label": {
                        "de": (taxon.name_de if taxon and taxon.name_de else name),
                        "en": (taxon.name_en if taxon and taxon.name_en else name),
                    },
                    "scientific_name": name,
                }
            )
        else:
            known = composition.COVER_CLASSES.get(key)
            info.append(
                {
                    "key": key,
                    "kind": "deckungsklasse",
                    "label": {"de": known.de, "en": known.en} if known else {"de": key, "en": key},
                    "scientific_name": None,
                }
            )
    return info


def _order(keys: set[str]) -> list[str]:
    cover = [k for k in composition.COVER_CLASSES if k in keys]
    taxa = sorted(k for k in keys if k.startswith(composition.TAXON_PREFIX))
    other = sorted(k for k in keys if k not in cover and k not in taxa)
    return taxa + cover + other


def _split(row: dict[str, Any]) -> tuple[dict[str, float], dict[str, float]]:
    vegetation = {k: v for k, v in row["all"].items() if composition.counts_as_vegetation(k)}
    excluded = {k: v for k, v in row["all"].items() if not composition.counts_as_vegetation(k)}
    return vegetation, excluded


def _rounded(values: dict[str, float]) -> dict[str, float]:
    return {k: round(v, 6) for k, v in values.items()}


class PlotComposition(BaseModel):
    plot_id: str
    code: str
    photos: int
    analysed_photos: int
    structure_results: list[str]
    shares: dict[str, float]
    excluded: dict[str, float]
    classes: list[dict[str, Any]]
    indices: dict[str, Any]
    index_note: dict[str, str]
    share_note: dict[str, str]


@router.get(
    "/plots/{plot_id}/composition", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def plot_composition(
    plot_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> PlotComposition:
    """Deckungsanteile je benannter Klasse einer Probefläche mit Vielfaltsindizes."""
    plot = await db.get(Plot, plot_id)
    if plot is None:
        raise NotFoundError()
    await load_survey(db, principal, plot.survey_id)
    row = await _plot_shares(db, plot)
    vegetation, excluded = _split(row)
    keys = _order(set(vegetation))
    all_taxa = bool(keys) and all(k.startswith(composition.TAXON_PREFIX) for k in keys)
    return PlotComposition(
        plot_id=row["plot_id"],
        code=row["code"],
        photos=row["photos"],
        analysed_photos=row["analysed_photos"],
        structure_results=row["structure_results"],
        shares=_rounded(vegetation),
        excluded=_rounded(excluded),
        classes=await _class_info(db, keys),
        indices=composition.indices([vegetation[k] for k in keys]),
        index_note=INDEX_NOTE_TAXA if all_taxa else INDEX_NOTE,
        share_note=SHARE_NOTE,
    )


class SurveyComposition(BaseModel):
    survey_id: str
    classes: list[dict[str, Any]]
    plots: list[dict[str, Any]]
    matrix: list[list[float]]
    bray_curtis: dict[str, Any] | None
    ordination: dict[str, Any] | None
    gamma: dict[str, Any]
    index_note: dict[str, str]
    share_note: dict[str, str]


@router.get(
    "/surveys/{survey_id}/composition", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def survey_composition(
    survey_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> SurveyComposition:
    """Matrix aus Probeflächen und Klassen mit Bray-Curtis, PCA und Vielfaltsindizes."""
    survey = await load_survey(db, principal, survey_id)
    plots = list(
        await db.scalars(select(Plot).where(Plot.survey_id == survey.id).order_by(Plot.code))
    )
    rows = [await _plot_shares(db, plot) for plot in plots]
    split = [_split(row) for row in rows]
    keys = _order({k for vegetation, _ in split for k in vegetation})
    matrix = np.asarray([[veg.get(k, 0.0) for k in keys] for veg, _ in split], dtype=float)
    if matrix.size == 0:
        matrix = np.zeros((len(rows), len(keys)))
    plot_rows = []
    for row, (vegetation, excluded), values in zip(rows, split, matrix, strict=True):
        plot_rows.append(
            {
                "plot_id": row["plot_id"],
                "code": row["code"],
                "photos": row["photos"],
                "analysed_photos": row["analysed_photos"],
                "shares": _rounded(vegetation),
                "excluded": _rounded(excluded),
                "indices": composition.indices(values),
            }
        )
    filled = [i for i in range(len(rows)) if keys and matrix[i].sum() > 0]
    bray = None
    if len(filled) >= 2:
        dissimilarity = composition.bray_curtis(matrix[filled])
        bray = {
            "plots": [rows[i]["code"] for i in filled],
            "dissimilarity": np.round(dissimilarity, 6).tolist(),
            "similarity": np.round(1 - dissimilarity, 6).tolist(),
        }
    ordination: dict[str, Any] | None = None
    if len(filled) >= 3 and len(keys) >= 2:
        result = composition.pca(composition.hellinger(matrix[filled]))
        ordination = {
            "method": "PCA auf Hellinger-transformierten Anteilen",
            "explained": np.round(result.explained, 6).tolist(),
            "plots": [
                {
                    "plot_id": rows[i]["plot_id"],
                    "code": rows[i]["code"],
                    "axes": np.round(result.scores[n], 6).tolist(),
                }
                for n, i in enumerate(filled)
            ],
            "loadings": [
                {"key": key, "axes": np.round(result.loadings[:, j], 6).tolist()}
                for j, key in enumerate(keys)
            ],
        }
    mean = matrix[filled].mean(axis=0) if filled else np.zeros(len(keys))
    all_taxa = bool(keys) and all(k.startswith(composition.TAXON_PREFIX) for k in keys)
    return SurveyComposition(
        survey_id=str(survey.id),
        classes=await _class_info(db, keys),
        plots=plot_rows,
        matrix=np.round(matrix, 6).tolist(),
        bray_curtis=bray,
        ordination=ordination,
        gamma=composition.indices(mean),
        index_note=INDEX_NOTE_TAXA if all_taxa else INDEX_NOTE,
        share_note=SHARE_NOTE,
    )
