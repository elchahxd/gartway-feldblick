"""Biodiversitätsinformationen zu einem Taxon aus GBIF, GloBI und EoL mit Belegen."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Path
from pydantic import BaseModel
from sqlalchemy import select

from feldblick import audit, evidence
from feldblick.db.models import Job, JobStatus, Queue, Taxon, TaxonSource
from feldblick.errors import NotFoundError
from feldblick.jobs import queue
from feldblick.server.deps import Access, ApiScope, CurrentPrincipal, DbSession, access
from feldblick.server.inputs import MAX_ID
from feldblick.taxa import info

router = APIRouter(prefix="/api/v1", tags=["Taxa"])

TaxonId = Annotated[int, Path(ge=1, le=MAX_ID)]


class TaxonInfo(BaseModel):
    taxon: dict[str, Any]
    sources: dict[str, dict[str, Any]]
    open_job: dict[str, Any] | None


class InfoRequested(BaseModel):
    job_id: str


def _taxon(row: Taxon) -> dict[str, Any]:
    return {
        "id": row.id,
        "gbif_key": row.gbif_key,
        "scientific_name": row.scientific_name,
        "canonical_name": row.canonical_name,
        "rank": row.rank,
        "family": row.family,
        "name_de": row.name_de,
        "name_en": row.name_en,
        "iucn_category": row.iucn_category,
    }


@router.get("/taxa/{taxon_id}/info", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def taxon_info(taxon_id: TaxonId, db: DbSession) -> TaxonInfo:
    """Zusammenfassung je Dienst mit Status, Abrufzeit und Belegen."""
    taxon = await db.get(Taxon, taxon_id)
    if taxon is None:
        raise NotFoundError()
    rows = {
        r.service: r
        for r in await db.scalars(select(TaxonSource).where(TaxonSource.taxon_id == taxon.id))
    }
    sources: dict[str, dict[str, Any]] = {}
    for service in info.SERVICES:
        row = rows.get(service)
        sources[service] = (
            {
                "status": row.status,
                "summary": row.summary,
                "retrieved_at": row.retrieved_at.isoformat() if row.retrieved_at else None,
                "updated_at": row.updated_at.isoformat(),
                "evidence": await evidence.load(db, row.evidence_ids),
            }
            if row
            else {"status": "nicht_abgefragt", "summary": {}, "evidence": []}
        )
    job = await db.scalar(
        select(Job)
        .where(
            Job.kind == info.TASK,
            Job.params["taxon_id"].astext == str(taxon.id),
            Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)),
        )
        .limit(1)
    )
    return TaxonInfo(
        taxon=_taxon(taxon),
        sources=sources,
        open_job={"id": str(job.id), "status": job.status.value} if job else None,
    )


@router.post(
    "/taxa/{taxon_id}/info",
    status_code=202,
    dependencies=[access(Access.REVIEWER, ApiScope.JOBS)],
)
async def request_taxon_info(
    taxon_id: TaxonId, principal: CurrentPrincipal, db: DbSession
) -> InfoRequested:
    """Fragt GBIF, GloBI und EoL zu dem Taxon ab, Antworten im Zwischenspeicher gelten."""
    taxon = await db.get(Taxon, taxon_id)
    if taxon is None:
        raise NotFoundError()
    job = await queue.enqueue(
        db,
        queue=Queue.APP,
        kind=info.TASK,
        params={"taxon_id": taxon.id, "manuell": True},
        priority=200,
        created_by=principal.account_id,
    )
    await audit.record(
        db,
        actor=principal.account_id,
        action="taxon.informationen_anfordern",
        object_type="taxon",
        object_id=str(taxon.id),
        after={"job_id": str(job.id)},
    )
    return InfoRequested(job_id=str(job.id))
