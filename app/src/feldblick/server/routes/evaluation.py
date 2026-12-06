"""Auswertung je Erhebung: Artenliste mit Kontext und aufgelöste Belege einer Beschreibung."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from feldblick import evidence
from feldblick.db.models import (
    CountResult,
    HabitatContext,
    Photo,
    Plot,
    SpeciesPrediction,
    Taxon,
    TaxonSource,
)
from feldblick.errors import NotFoundError
from feldblick.server.deps import Access, ApiScope, CurrentPrincipal, DbSession, access
from feldblick.server.routes.composition import load_survey
from feldblick.server.routes.summaries import load_summary
from feldblick.summary.package import Package, TaxonTally, occurrence_counts, tally_taxa

router = APIRouter(prefix="/api/v1", tags=["Auswertung"])

# Höchstzahl der Fotos, die je Taxon und je Beleg verlinkt werden
PHOTO_LINKS = 24


class SourceState(BaseModel):
    status: str
    retrieved_at: datetime | None


class SpeciesRow(BaseModel):
    taxon_id: int
    gbif_key: int | None
    canonical_name: str
    scientific_name: str
    name_de: str | None
    name_en: str | None
    family: str | None
    rank: str
    photos: int
    plots: int
    photo_ids: list[str]
    best_probability: float | None
    occurrences: dict[str, Any] | None
    threat: dict[str, Any] | None
    interactions: list[dict[str, Any]]
    sources: dict[str, SourceState]


class SurveySpecies(BaseModel):
    survey_id: str
    photos: int
    plots: int
    identified_photos: int
    confirmed: list[SpeciesRow]
    proposed: list[SpeciesRow]


def _interactions(summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for group in summary.get("interaktionen", []):
        if group.get("status") != "ok" or not group.get("partner_gesamt"):
            continue
        rows.append(
            {
                "kind": group["art"],
                "label": group["bezeichnung"],
                "partners": int(group["partner_gesamt"]),
                "examples": [p.get("taxon") or p.get("name") for p in group.get("partner", [])][:3],
            }
        )
    return rows


@router.get(
    "/surveys/{survey_id}/species", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)]
)
async def survey_species(
    survey_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> SurveySpecies:
    """Artenliste der Erhebung, bestätigte und nur vorgeschlagene Taxa getrennt.

    Je Taxon die Zahl der Fotos und Probeflächen, Fundmeldungen laut GBIF im Umkreis der
    Fotos und die zwischengespeicherten Zusammenfassungen von GBIF und GloBI. Ein Taxon,
    das auf einem Foto bestätigt ist, steht nur bei den bestätigten."""
    survey = await load_survey(db, principal, survey_id)
    photos = list(
        await db.scalars(select(Photo).where(Photo.survey_id == survey.id).order_by(Photo.id))
    )
    plots = int(
        await db.scalar(select(func.count(Plot.id)).where(Plot.survey_id == survey.id)) or 0
    )
    confirmed, proposed = await tally_taxa(db, photos)
    ids = set(confirmed) | set(proposed)
    taxa = {t.id: t for t in await db.scalars(select(Taxon).where(Taxon.id.in_(ids)))}
    sources: dict[int, dict[str, TaxonSource]] = {}
    for source in await db.scalars(select(TaxonSource).where(TaxonSource.taxon_id.in_(ids))):
        sources.setdefault(source.taxon_id, {})[source.service] = source
    occurrences = await occurrence_counts(
        db, photos, {t.gbif_key for t in taxa.values() if t.gbif_key}
    )
    identified = (
        set(
            await db.scalars(
                select(SpeciesPrediction.photo_id).where(
                    SpeciesPrediction.photo_id.in_([p.id for p in photos]),
                    SpeciesPrediction.current,
                )
            )
        )
        if photos
        else set()
    )

    def species_row(taxon_id: int, tally: TaxonTally, *, is_proposed: bool) -> SpeciesRow:
        taxon = taxa[taxon_id]
        own = sources.get(taxon_id, {})
        found = occurrences.get(taxon.gbif_key) if taxon.gbif_key else None
        gbif = own.get("gbif")
        threat = (gbif.summary or {}).get("gefaehrdung") if gbif else None
        globi = own.get("globi")
        return SpeciesRow(
            taxon_id=taxon.id,
            gbif_key=taxon.gbif_key,
            canonical_name=taxon.canonical_name,
            scientific_name=taxon.scientific_name,
            name_de=taxon.name_de,
            name_en=taxon.name_en,
            family=taxon.family,
            rank=taxon.rank,
            photos=len(tally.photos),
            plots=len(tally.plots),
            photo_ids=sorted(tally.photos)[:PHOTO_LINKS],
            best_probability=round(tally.best, 4) if is_proposed else None,
            occurrences=(
                {"radius_km": found[0], "count": found[1], "evidence_id": found[2]}
                if found
                else None
            ),
            threat=(
                {"code": threat["code"], "source": "IUCN Red List über GBIF"}
                if threat and threat.get("code")
                else None
            ),
            interactions=_interactions(globi.summary or {}) if globi else [],
            sources={
                name: SourceState(status=state.status, retrieved_at=state.retrieved_at)
                for name, state in sorted(own.items())
            },
        )

    def ordered(tallies: dict[int, TaxonTally], *, is_proposed: bool) -> list[SpeciesRow]:
        rows = [species_row(k, v, is_proposed=is_proposed) for k, v in tallies.items() if k in taxa]
        return sorted(rows, key=lambda r: (-r.photos, r.canonical_name))

    return SurveySpecies(
        survey_id=str(survey.id),
        photos=len(photos),
        plots=plots,
        identified_photos=len(identified),
        confirmed=ordered(confirmed, is_proposed=False),
        proposed=ordered(proposed, is_proposed=True),
    )


class ResolvedEvidence(BaseModel):
    marker: str
    kind: str
    text: dict[str, str]
    suspicious: bool
    photos: list[dict[str, Any]]
    plots: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    survey_id: str | None


@router.get(
    "/summaries/{summary_id}/evidence/{marker}",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
)
async def summary_evidence(
    summary_id: uuid.UUID, marker: str, principal: CurrentPrincipal, db: DbSession
) -> ResolvedEvidence:
    """Ein Eintrag des Belegpakets mit den Fotos, Probeflächen und Belegen, auf die er zeigt."""
    summary = await load_summary(db, principal, summary_id)
    item = Package.from_json(summary.evidence_package).by_marker(marker)
    if item is None:
        raise NotFoundError()
    refs = item.refs
    photo_ids: list[uuid.UUID] = [uuid.UUID(i) for i in refs.get("foto", [])]
    for model, key in (
        (SpeciesPrediction, "artbestimmung"),
        (CountResult, "zaehlung"),
        (HabitatContext, "lebensraum"),
    ):
        keys = [uuid.UUID(i) for i in refs.get(key, [])]
        if keys:
            photo_ids.extend(
                p
                for p in await db.scalars(select(model.photo_id).where(model.id.in_(keys)))
                if p is not None
            )
    unique = list(dict.fromkeys(photo_ids))[:PHOTO_LINKS]
    photos = (
        {p.id: p for p in await db.scalars(select(Photo).where(Photo.id.in_(unique)))}
        if unique
        else {}
    )
    plot_ids = [uuid.UUID(i) for i in refs.get("probeflaeche", [])]
    plot_ids += [p.plot_id for p in photos.values() if p.plot_id]
    plots = (
        {p.id: p for p in await db.scalars(select(Plot).where(Plot.id.in_(set(plot_ids))))}
        if plot_ids
        else {}
    )
    survey_ids = refs.get("erhebung", [])
    return ResolvedEvidence(
        marker=item.marker,
        kind=item.kind,
        text={"de": item.de, "en": item.en},
        suspicious=item.suspicious,
        photos=[
            {
                "id": str(photo.id),
                "file_name": photo.file_name,
                "plot_code": plots[photo.plot_id].code if photo.plot_id in plots else None,
            }
            for key in unique
            if (photo := photos.get(key)) is not None
        ],
        plots=[
            {"id": str(plot.id), "code": plot.code}
            for plot in sorted(
                (
                    plots[i]
                    for i in dict.fromkeys(uuid.UUID(r) for r in refs.get("probeflaeche", []))
                    if i in plots
                ),
                key=lambda p: p.code,
            )
        ],
        evidence=await evidence.load(db, refs.get("beleg", [])),
        survey_id=survey_ids[0] if survey_ids else None,
    )
