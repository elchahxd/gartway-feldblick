"""Begutachtung durch Fachleute: Prüfliste, Aktionen, Vier-Augen-Regel und Kennzahl.

Jede Begutachtung steht als Eintrag in `review` mit Vorher, Nachher, Kommentar und dem
Stand des Modells zum Zeitpunkt der Begutachtung. Abgeschlossene Begutachtungen wachsen
in den Begutachtungs-Prüfsatz des Projekts. Mit Vier-Augen-Prüfung wirkt eine
Artbestimmung erst, wenn eine zweite Person zustimmt.
"""

from __future__ import annotations

import math
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.dialects.postgresql import array
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.db.models import (
    Dataset,
    DatasetItem,
    DatasetKind,
    Job,
    JobStatus,
    Photo,
    Queue,
    ResultStatus,
    Review,
    ReviewStatus,
    ReviewTarget,
    SpeciesPrediction,
    Split,
    Taxon,
    TaxonSource,
)
from feldblick.errors import (
    ReviewPendingError,
    SameReviewerError,
    ValidationFailedError,
)
from feldblick.jobs import queue

SPECIES_ACTIONS = ("bestaetigen", "waehlen", "anderes", "rang", "verwerfen")
RANKS = ("GENUS", "FAMILY")
DATASET_VERSION = "laufend"
Z_95 = 1.959963984540054
SAMPLE_PRIORITY = 0.2


@dataclass(frozen=True)
class Choice:
    """Ergebnis einer Artbegutachtung vor dem Anwenden."""

    status: ResultStatus
    taxon_id: int | None
    rank: str | None
    name: str | None

    def as_json(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "final_taxon_id": self.taxon_id,
            "final_rank": self.rank,
            "name": self.name,
        }


def snapshot(row: SpeciesPrediction) -> dict[str, Any]:
    """Stand des Modells zum Zeitpunkt der Begutachtung."""
    return {
        "modell": row.model,
        "revision": row.model_revision,
        "code_version": row.code_version,
        "auftrag": str(row.job_id) if row.job_id else None,
        "vorschlag_taxon_id": row.top_taxon_id,
        "wahrscheinlichkeit": row.top_probability,
        "menge": list(row.prediction_set),
        "niveau": row.set_level,
        "kandidaten": [
            {
                "taxon_key": c.get("taxon_key"),
                "taxon_id": c.get("taxon_id"),
                "name": c.get("canonical_name"),
                "wahrscheinlichkeit": c.get("probability"),
            }
            for c in list(row.candidates)[:5]
        ],
        "vorwissen": row.prior_used,
        "gruende": list(row.review_reasons),
    }


def state(row: SpeciesPrediction) -> dict[str, Any]:
    return {
        "status": row.status.value,
        "final_taxon_id": row.final_taxon_id,
        "final_rank": row.final_rank,
    }


async def taxon_by_name(db: AsyncSession, name: str, rank: str) -> Taxon:
    """Taxon einer höheren Rangstufe aus dem Namen, ohne externen Abgleich."""
    found = await db.scalar(
        select(Taxon).where(Taxon.canonical_name == name, Taxon.rank == rank).limit(1)
    )
    if found is not None:
        return found
    taxon = Taxon(
        scientific_name=name,
        canonical_name=name,
        rank=rank,
        genus=name if rank == "GENUS" else None,
        family=name if rank == "FAMILY" else None,
    )
    db.add(taxon)
    await db.flush()
    return taxon


async def choose(
    db: AsyncSession,
    row: SpeciesPrediction,
    action: str,
    *,
    taxon_id: int | None = None,
    taxon_key: int | None = None,
    rank: str | None = None,
    name: str | None = None,
) -> Choice:
    """Übersetzt eine Aktion in den neuen Zustand der Bestimmung."""
    if action == "bestaetigen":
        if row.top_taxon_id is None:
            raise ValidationFailedError(fields=["action"])
        top = row.candidates[0] if row.candidates else {}
        return Choice(
            ResultStatus.CONFIRMED, row.top_taxon_id, "SPECIES", top.get("canonical_name")
        )
    if action == "waehlen":
        candidate = next((c for c in row.candidates if c.get("taxon_key") == taxon_key), None)
        if (
            candidate is None
            or taxon_key not in row.prediction_set
            or not candidate.get("taxon_id")
        ):
            raise ValidationFailedError(fields=["taxon_key"])
        chosen = int(candidate["taxon_id"])
        status = ResultStatus.CONFIRMED if chosen == row.top_taxon_id else ResultStatus.CORRECTED
        return Choice(status, chosen, "SPECIES", candidate.get("canonical_name"))
    if action == "anderes":
        taxon = await db.get(Taxon, taxon_id) if taxon_id is not None else None
        if taxon is None:
            raise ValidationFailedError(fields=["taxon_id"])
        status = ResultStatus.CONFIRMED if taxon.id == row.top_taxon_id else ResultStatus.CORRECTED
        return Choice(status, taxon.id, taxon.rank, taxon.canonical_name)
    if action == "rang":
        suggested = row.higher_rank or {}
        rank = rank or suggested.get("rank")
        name = (name or suggested.get("name") or "").strip()
        if rank not in RANKS or not name:
            raise ValidationFailedError(fields=["rank", "name"])
        taxon = await taxon_by_name(db, name, rank)
        return Choice(ResultStatus.CORRECTED, taxon.id, rank, name)
    if action == "verwerfen":
        return Choice(ResultStatus.REJECTED, None, None, None)
    raise ValidationFailedError(fields=["action"])


def apply(row: SpeciesPrediction, after: dict[str, Any]) -> None:
    row.status = ResultStatus(after["status"])
    row.final_taxon_id = after.get("final_taxon_id")
    row.final_rank = after.get("final_rank")
    row.needs_review = False


async def _dataset(db: AsyncSession, project_id: uuid.UUID) -> Dataset:
    slug = f"begutachtung-{project_id}"
    found = await db.scalar(
        select(Dataset).where(Dataset.slug == slug, Dataset.version == DATASET_VERSION)
    )
    if found is not None:
        return found
    dataset = Dataset(
        slug=slug,
        name="Begutachtung",
        kind=DatasetKind.REVIEW,
        version=DATASET_VERSION,
        project_id=project_id,
    )
    db.add(dataset)
    await db.flush()
    return dataset


async def add_to_dataset(db: AsyncSession, review: Review, photo: Photo) -> DatasetItem:
    """Eintrag im Begutachtungs-Prüfsatz des Projekts.

    Einträge der Zufallsstichprobe bilden den Prüfteil, weil sie nicht nach Unsicherheit
    ausgewählt sind. Alle anderen stehen im Kalibrierteil."""
    dataset = await _dataset(db, review.project_id)
    labels: dict[str, Any] = {}
    final = (review.after or {}).get("final_taxon_id")
    if review.target is ReviewTarget.SPECIES and final is not None:
        # Mit dem Schlüssel aus GBIF taugt der Eintrag für einen Lauf der Artbestimmung.
        taxon = await db.get(Taxon, int(final))
        if taxon is not None and taxon.gbif_key is not None:
            labels = {
                "taxon_key": taxon.gbif_key,
                "name": taxon.canonical_name,
                "gattung": taxon.genus,
                "familie": taxon.family,
            }
    item = DatasetItem(
        dataset_id=dataset.id,
        external_id=str(review.id),
        source="Begutachtung",
        media_url=f"/api/v1/photos/{photo.id}/image/gross",
        sha256=photo.sha256,
        license=photo.license,
        creator=photo.creator,
        source_dataset=f"Projekt {review.project_id}",
        labels={
            "ziel": review.target.value,
            "ziel_id": str(review.target_id),
            "aktion": review.action,
            "vorher": review.before,
            "nachher": review.after,
            "modell": review.model_snapshot,
            "stichprobe": review.random_sample,
            "zweitpruefung": review.second_reviewer_id is not None,
        }
        | labels,
        split=Split.TEST if review.random_sample else Split.CALIBRATION,
        photo_id=photo.id,
    )
    db.add(item)
    dataset.item_count += 1
    licenses = Counter(dataset.licenses or {})
    licenses[photo.license] += 1
    dataset.licenses = dict(licenses)
    await db.flush()
    return item


async def request_taxon_info(db: AsyncSession, taxon_id: int | None, actor: Any) -> None:
    """Stößt die Biodiversitätsinformationen an, wenn es noch keine gibt."""
    if taxon_id is None:
        return
    known = await db.scalar(select(func.count()).where(TaxonSource.taxon_id == taxon_id))
    open_job = await db.scalar(
        select(func.count()).where(
            Job.kind == "taxon_info",
            Job.params["taxon_id"].astext == str(taxon_id),
            Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)),
        )
    )
    if known or open_job:
        return
    await queue.enqueue(
        db,
        queue=Queue.APP,
        kind="taxon_info",
        params={"taxon_id": taxon_id, "anlass": "begutachtung"},
        priority=50,
        created_by=actor,
    )


async def record(
    db: AsyncSession,
    *,
    actor: uuid.UUID | None,
    photo: Photo,
    target: ReviewTarget,
    target_id: uuid.UUID,
    action: str,
    before: dict[str, Any],
    after: dict[str, Any],
    comment: str = "",
    model_snapshot: dict[str, Any] | None = None,
    random_sample: bool = False,
    pending: bool = False,
) -> Review:
    """Legt eine Begutachtung an. Abgeschlossene wachsen in den Prüfsatz."""
    review = Review(
        project_id=photo.project_id,
        photo_id=photo.id,
        target=target,
        target_id=target_id,
        action=action,
        before=before,
        after=after,
        comment=comment.strip()[:2000],
        model_snapshot=model_snapshot or {},
        random_sample=random_sample,
        reviewer_id=actor,
        status=ReviewStatus.PENDING_SECOND if pending else ReviewStatus.FINAL,
    )
    db.add(review)
    await db.flush()
    if not pending:
        await add_to_dataset(db, review, photo)
    await audit.record(
        db,
        actor=actor,
        action=f"begutachtung.{target.value.lower()}",
        object_type="review",
        object_id=review.id,
        before=before,
        after=after | {"aktion": action, "zweitpruefung_offen": pending},
    )
    return review


async def open_second(db: AsyncSession, target_id: uuid.UUID) -> Review | None:
    return await db.scalar(
        select(Review).where(
            Review.target_id == target_id, Review.status == ReviewStatus.PENDING_SECOND
        )
    )


async def review_species(
    db: AsyncSession,
    *,
    actor: uuid.UUID | None,
    row: SpeciesPrediction,
    photo: Photo,
    choice: Choice,
    action: str,
    comment: str,
    four_eyes: bool,
) -> Review:
    if await open_second(db, row.id) is not None:
        raise ReviewPendingError()
    before = state(row)
    after = choice.as_json()
    review = await record(
        db,
        actor=actor,
        photo=photo,
        target=ReviewTarget.SPECIES,
        target_id=row.id,
        action=action,
        before=before,
        after=after,
        comment=comment,
        model_snapshot=snapshot(row),
        random_sample=row.random_sample,
        pending=four_eyes,
    )
    if not four_eyes:
        apply(row, after)
        await request_taxon_info(db, choice.taxon_id, actor)
    await db.flush()
    return review


async def second_review(
    db: AsyncSession,
    *,
    actor: uuid.UUID | None,
    review: Review,
    row: SpeciesPrediction,
    photo: Photo,
    agree: bool,
    comment: str,
) -> Review:
    if review.status is not ReviewStatus.PENDING_SECOND:
        raise ReviewPendingError()
    if actor is None or actor == review.reviewer_id:
        raise SameReviewerError()
    review.second_reviewer_id = actor
    review.second_at = datetime.now(UTC)
    review.status = ReviewStatus.FINAL
    second = {"zustimmung": agree, "kommentar": comment.strip()[:2000]}
    review.after = dict(review.after) | {"zweitpruefung": second}
    await db.flush()
    if agree:
        apply(row, review.after)
        await request_taxon_info(db, review.after.get("final_taxon_id"), actor)
        # Nur bestätigte Entscheidungen gelten als Wahrheit. Eine abgelehnte bleibt offen und
        # kommt erst mit der nächsten Begutachtung in den Prüfsatz.
        await add_to_dataset(db, review, photo)
    await audit.record(
        db,
        actor=actor,
        action="begutachtung.zweitpruefung",
        object_type="review",
        object_id=review.id,
        after=second,
    )
    return review


# --- Prüfliste und Kennzahl -----------------------------------------------------------------


def priority(row: SpeciesPrediction) -> float:
    """Priorität in der Prüfliste. Die Stichprobe erhält eine Mindestpriorität."""
    value = float(row.review_priority)
    return max(value, SAMPLE_PRIORITY) if row.random_sample else value


# Gründe der Prüfliste, wie die Oberfläche sie filtert.
REASON_GROUPS: dict[str, tuple[str, ...]] = {
    "unsicher": ("menge_gross", "wahrscheinlichkeit_gering"),
    "hinweis": ("hinweis_vorwissen",),
    "schutzhinweis": ("schutzhinweis",),
}


async def species_queue(
    db: AsyncSession,
    project_id: uuid.UUID,
    limit: int,
    offset: int,
    *,
    reason: str | None = None,
    taxon: str | None = None,
) -> tuple[list[tuple[SpeciesPrediction, Photo]], int]:
    """Offene Fälle, wichtigste zuerst. Filter nach Grund und nach Namen des Vorschlags."""
    pending = select(Review.target_id).where(Review.status == ReviewStatus.PENDING_SECOND)
    query = (
        select(SpeciesPrediction, Photo)
        .join(Photo, Photo.id == SpeciesPrediction.photo_id)
        .where(
            Photo.project_id == project_id,
            SpeciesPrediction.current,
            SpeciesPrediction.status == ResultStatus.PROPOSED,
            SpeciesPrediction.needs_review | SpeciesPrediction.random_sample,
            ~SpeciesPrediction.params.has_key("cluster"),
            SpeciesPrediction.id.not_in(pending),
        )
    )
    if reason == "stichprobe":
        query = query.where(SpeciesPrediction.random_sample)
    elif reason in REASON_GROUPS:
        query = query.where(SpeciesPrediction.review_reasons.has_any(array(REASON_GROUPS[reason])))
    if taxon:
        pattern = f"%{taxon.strip()}%"
        query = query.join(Taxon, Taxon.id == SpeciesPrediction.top_taxon_id).where(
            or_(
                Taxon.canonical_name.ilike(pattern),
                Taxon.name_de.ilike(pattern),
                Taxon.name_en.ilike(pattern),
            )
        )
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    effective = case(
        (
            SpeciesPrediction.random_sample & (SpeciesPrediction.review_priority < SAMPLE_PRIORITY),
            SAMPLE_PRIORITY,
        ),
        else_=SpeciesPrediction.review_priority,
    )
    ordered = query.order_by(
        effective.desc(),
        SpeciesPrediction.created_at,
        SpeciesPrediction.id,
    )
    rows = (await db.execute(ordered.limit(limit).offset(offset))).all()
    return [(r[0], r[1]) for r in rows], int(total or 0)


def wilson(successes: int, total: int, z: float = Z_95) -> tuple[float, float] | None:
    """Wilson-Intervall für einen Anteil."""
    if total == 0:
        return None
    share = successes / total
    denominator = 1 + z * z / total
    center = (share + z * z / (2 * total)) / denominator
    half = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, center - half), min(1.0, center + half)


def confirmed(review: Review) -> bool:
    """Der Vorschlag des Modells wurde unverändert bestätigt."""
    after = review.after or {}
    second = after.get("zweitpruefung")
    if second is not None and not second.get("zustimmung"):
        return False
    return after.get("status") == ResultStatus.CONFIRMED.value and after.get("final_taxon_id") == (
        review.model_snapshot or {}
    ).get("vorschlag_taxon_id")


async def sample_metric(db: AsyncSession, project_id: uuid.UUID) -> dict[str, Any]:
    """Anteil bestätigter Vorschläge in der Zufallsstichprobe mit 95-Prozent-Intervall.

    Gezählt wird je Bestimmung die erste abgeschlossene Begutachtung. Eine abgelehnte
    Zweitprüfung zählt nicht."""
    rows = list(
        await db.scalars(
            select(Review)
            .where(
                Review.project_id == project_id,
                Review.target == ReviewTarget.SPECIES,
                Review.random_sample,
                Review.status == ReviewStatus.FINAL,
            )
            .order_by(Review.created_at)
        )
    )
    first: dict[uuid.UUID, Review] = {}
    for review in rows:
        second = (review.after or {}).get("zweitpruefung")
        if second is not None and not second.get("zustimmung"):
            continue
        first.setdefault(review.target_id, review)
    total = len(first)
    hits = sum(1 for r in first.values() if confirmed(r))
    interval = wilson(hits, total)
    return {
        "stichprobe": total,
        "bestaetigt": hits,
        "anteil": round(hits / total, 4) if total else None,
        "intervall_95": [round(v, 4) for v in interval] if interval else None,
        "methode": "Wilson",
    }
