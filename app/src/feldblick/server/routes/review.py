"""Begutachtung: Prüfliste, Artbegutachtung, Zweitprüfung, Taxonsuche und Kennzahl."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import external
from feldblick.analysis import species
from feldblick.db.models import Photo, Review, ReviewStatus, SpeciesPrediction, Taxon
from feldblick.errors import NotFoundError, PermissionDeniedError, ValidationFailedError
from feldblick.external import gbif as gbif_api
from feldblick.review import service
from feldblick.server.deps import (
    Access,
    ApiScope,
    AppSettings,
    CurrentPrincipal,
    DbSession,
    access,
    require_project,
)
from feldblick.server.inputs import MAX_ID
from feldblick.server.paging import MAX_OFFSET
from feldblick.server.routes.photos import load_photo
from feldblick.server.routes.species import species_info

router = APIRouter(prefix="/api/v1", tags=["Begutachtung"])

MIN_MATCH_CONFIDENCE = 90


class ReviewView(BaseModel):
    id: str
    photo_id: str
    target: str
    target_id: str
    action: str
    before: dict[str, Any]
    after: dict[str, Any]
    comment: str
    random_sample: bool
    status: str
    reviewer_id: str | None
    second_reviewer_id: str | None
    created_at: datetime


def review_view(row: Review) -> ReviewView:
    return ReviewView(
        id=str(row.id),
        photo_id=str(row.photo_id),
        target=row.target.value,
        target_id=str(row.target_id),
        action=row.action,
        before=row.before,
        after=row.after,
        comment=row.comment,
        random_sample=row.random_sample,
        status=row.status.value,
        reviewer_id=str(row.reviewer_id) if row.reviewer_id else None,
        second_reviewer_id=str(row.second_reviewer_id) if row.second_reviewer_id else None,
        created_at=row.created_at,
    )


class QueueItem(BaseModel):
    prediction: dict[str, Any]
    photo_id: str
    file_name: str
    capture_kind: str | None
    survey_id: str | None
    plot_id: str | None
    priority: float
    random_sample: bool
    reasons: list[str]


class ReviewQueue(BaseModel):
    items: list[QueueItem]
    total: int
    pending_second: list[ReviewView]
    four_eyes: bool
    # Aktuelle Grenzen der Prüfliste, damit die Oberfläche Gründe wie „Menge über der Grenze“
    # mit Zahl zeigen kann. Ältere Bestimmungen können mit anderen Grenzen entstanden sein.
    max_set_size: int
    min_probability: float


@router.get(
    "/projects/{project_id}/review/species",
    dependencies=[access(Access.REVIEWER, ApiScope.READ)],
)
async def species_queue(
    project_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    reason: Annotated[
        Literal["unsicher", "hinweis", "schutzhinweis", "stichprobe"] | None, Query()
    ] = None,
    taxon: Annotated[str | None, Query(min_length=2, max_length=200)] = None,
) -> ReviewQueue:
    """Prüfliste der Artbestimmungen, wichtigste zuerst, mit offenen Zweitprüfungen.

    `reason` filtert nach Grund (unsicher, Hinweis aus dem Vorwissen, Schutzhinweis,
    Stichprobe), `taxon` nach dem Namen des Vorschlags."""
    await require_project(db, principal, project_id)
    rows, total = await service.species_queue(
        db, project_id, limit, offset, reason=reason, taxon=taxon
    )
    pending = await db.scalars(
        select(Review)
        .where(Review.project_id == project_id, Review.status == ReviewStatus.PENDING_SECOND)
        .order_by(Review.created_at)
    )
    instance = await species.instance_settings(db)
    return ReviewQueue(
        items=[
            QueueItem(
                prediction=species_info(row).model_dump(mode="json"),
                photo_id=str(photo.id),
                file_name=photo.file_name,
                capture_kind=photo.capture_kind.value if photo.capture_kind else None,
                survey_id=str(photo.survey_id) if photo.survey_id else None,
                plot_id=str(photo.plot_id) if photo.plot_id else None,
                priority=round(service.priority(row), 4),
                random_sample=row.random_sample,
                reasons=list(row.review_reasons),
            )
            for row, photo in rows
        ],
        total=total,
        pending_second=[review_view(r) for r in pending],
        four_eyes=instance.review.four_eyes,
        max_set_size=instance.review.max_set_size,
        min_probability=instance.review.min_probability,
    )


class SpeciesReview(BaseModel):
    # Optional, damit der Projektzugang vor der Eingabe geprüft wird.
    action: Literal["bestaetigen", "waehlen", "anderes", "rang", "verwerfen"] | None = None
    taxon_id: int | None = Field(default=None, ge=1, le=MAX_ID)
    taxon_key: int | None = Field(default=None, ge=1, le=MAX_ID)
    name: str | None = Field(default=None, max_length=300)
    rank: Literal["GENUS", "FAMILY"] | None = None
    comment: str = Field(default="", max_length=2000)


class SpeciesReviewed(BaseModel):
    review: ReviewView
    prediction: dict[str, Any]


async def _prediction(
    db: AsyncSession, principal: Any, prediction_id: uuid.UUID
) -> tuple[SpeciesPrediction, Photo]:
    row = await db.get(SpeciesPrediction, prediction_id)
    if row is None:
        raise NotFoundError()
    photo = await load_photo(db, principal, row.photo_id)
    return row, photo


@router.post(
    "/species/{prediction_id}/review", dependencies=[access(Access.REVIEWER, ApiScope.JOBS)]
)
async def review_species(
    prediction_id: uuid.UUID,
    payload: SpeciesReview,
    principal: CurrentPrincipal,
    db: DbSession,
) -> SpeciesReviewed:
    """Bestätigen, aus der Menge wählen, anderes Taxon, Rangstufe oder verwerfen.

    Mit Vier-Augen-Prüfung wirkt die Begutachtung erst nach Zustimmung einer zweiten Person."""
    row, photo = await _prediction(db, principal, prediction_id)
    if payload.action is None:
        raise ValidationFailedError(fields=["action"])
    choice = await service.choose(
        db,
        row,
        payload.action,
        taxon_id=payload.taxon_id,
        taxon_key=payload.taxon_key,
        rank=payload.rank,
        name=payload.name,
    )
    instance = await species.instance_settings(db)
    review = await service.review_species(
        db,
        actor=principal.account_id,
        row=row,
        photo=photo,
        choice=choice,
        action=payload.action,
        comment=payload.comment,
        four_eyes=instance.review.four_eyes,
    )
    await db.refresh(row)
    return SpeciesReviewed(
        review=review_view(review), prediction=species_info(row).model_dump(mode="json")
    )


class SecondOpinion(BaseModel):
    agree: bool = False
    comment: str = Field(default="", max_length=2000)


@router.post("/reviews/{review_id}/second", dependencies=[access(Access.REVIEWER, ApiScope.JOBS)])
async def second_opinion(
    review_id: uuid.UUID, payload: SecondOpinion, principal: CurrentPrincipal, db: DbSession
) -> SpeciesReviewed:
    """Zweitprüfung durch eine andere Person. Zustimmung wendet die Begutachtung an."""
    review = await db.get(Review, review_id)
    if review is None:
        raise NotFoundError()
    await require_project(db, principal, review.project_id)
    row, photo = await _prediction(db, principal, review.target_id)
    review = await service.second_review(
        db,
        actor=principal.account_id,
        review=review,
        row=row,
        photo=photo,
        agree=payload.agree,
        comment=payload.comment,
    )
    await db.refresh(row)
    return SpeciesReviewed(
        review=review_view(review), prediction=species_info(row).model_dump(mode="json")
    )


@router.get("/photos/{photo_id}/reviews", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def photo_reviews(
    photo_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> list[ReviewView]:
    """Alle Begutachtungen eines Fotos, älteste zuerst."""
    photo = await load_photo(db, principal, photo_id)
    rows = await db.scalars(
        select(Review).where(Review.photo_id == photo.id).order_by(Review.created_at)
    )
    return [review_view(r) for r in rows]


@router.get(
    "/projects/{project_id}/review/metrics",
    dependencies=[access(Access.REVIEWER, ApiScope.READ)],
)
async def review_metrics(
    project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> dict[str, Any]:
    """Anteil bestätigter Vorschläge in der Zufallsstichprobe mit Wilson-Intervall."""
    await require_project(db, principal, project_id)
    _, open_items = await service.species_queue(db, project_id, 1, 0)
    instance = await species.instance_settings(db)
    return {
        "stichprobe": await service.sample_metric(db, project_id),
        "pruefliste_offen": open_items,
        "stichprobenanteil": instance.review.random_sample_rate,
    }


class TaxonHit(BaseModel):
    id: int | None
    gbif_key: int | None
    canonical_name: str
    rank: str
    name_de: str | None
    name_en: str | None
    source: str


def _hit(taxon: Taxon, source: str) -> TaxonHit:
    return TaxonHit(
        id=taxon.id,
        gbif_key=taxon.gbif_key,
        canonical_name=taxon.canonical_name,
        rank=taxon.rank,
        name_de=taxon.name_de,
        name_en=taxon.name_en,
        source=source,
    )


@router.get("/taxa", dependencies=[access(Access.REVIEWER, ApiScope.READ)])
async def search_taxa(
    db: DbSession,
    settings: AppSettings,
    principal: CurrentPrincipal,
    q: Annotated[str, Query(min_length=2, max_length=200)],
    gbif: bool = False,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[TaxonHit]:
    """Sucht lokale Taxa nach Namen. Mit `gbif` zusätzlich der GBIF-Namensabgleich.

    Ein Treffer aus GBIF wird als Taxon angelegt, damit er sich auswählen lässt. Das ist eine
    Änderung, deshalb gilt `gbif` nur in einer Sitzung zum Begutachten, nicht mit einem
    Schlüssel, der nur lesen darf."""
    if gbif and principal.via == "api_key":
        raise PermissionDeniedError("schluessel_recht")
    pattern = f"%{q.strip()}%"
    rows = await db.scalars(
        select(Taxon)
        .where(
            or_(
                Taxon.canonical_name.ilike(pattern),
                Taxon.name_de.ilike(pattern),
                Taxon.name_en.ilike(pattern),
            )
        )
        .order_by(Taxon.canonical_name)
        .limit(limit)
    )
    hits = [_hit(t, "lokal") for t in rows]
    if gbif and not any(h.canonical_name.casefold() == q.strip().casefold() for h in hits):
        matched = await _gbif_match(db, settings, q.strip())
        if matched is not None:
            hits.insert(0, _hit(matched, "gbif"))
    return hits


async def _gbif_match(db: AsyncSession, settings: Any, name: str) -> Taxon | None:
    instance = await species.instance_settings(db)
    async with external.client() as http:
        client = gbif_api.Gbif(db, settings, http, instance.retention.external_cache_days)
        response = await client.match(name)
    content = response.content or {}
    if content.get("matchType") not in ("EXACT", "FUZZY") or not content.get("usageKey"):
        return None
    if int(content.get("confidence") or 0) < MIN_MATCH_CONFIDENCE:
        return None
    key = int(content["usageKey"])
    found = await db.scalar(select(Taxon).where(Taxon.gbif_key == key))
    if found is not None:
        return found
    taxon = Taxon(
        gbif_key=key,
        scientific_name=str(content.get("scientificName") or name)[:300],
        canonical_name=str(content.get("canonicalName") or name)[:300],
        rank=str(content.get("rank") or "SPECIES")[:20],
        kingdom=content.get("kingdom"),
        phylum=content.get("phylum"),
        class_name=content.get("class"),
        order_name=content.get("order"),
        family=content.get("family"),
        genus=content.get("genus"),
    )
    db.add(taxon)
    await db.flush()
    return taxon
