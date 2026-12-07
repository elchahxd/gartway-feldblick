"""Vorwissen für die Einträge eines Validierungslaufs.

Es gilt dieselbe Glättung wie im Betrieb (`feldblick.analysis.prior.smooth`) über Deutschland,
Bundesland und Umkreis der Rasterzelle. Abgefragt wird nur die Zellmitte. Belegzeilen entstehen
dabei nicht, weil die Einträge keine Fotos eines Projekts sind. Die Antworten von GBIF liegen im
gemeinsamen Zwischenspeicher. Ist eine Stufe nicht erreichbar, gilt die nächstgröbere.

Die Einträge der Prüfsätze sind selbst Beobachtungen aus GBIF. Zählte das Vorwissen das Jahr der
Beobachtung mit, ginge jeder Eintrag in sein eigenes Vorwissen ein. Gezählt werden deshalb nur
die Jahre vor dem Beobachtungsjahr, im Betrieb gilt dagegen der Zeitraum bis heute.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import external
from feldblick.analysis import species
from feldblick.analysis.prior import PSEUDO_COUNT, Counts, _national, smooth
from feldblick.config import Settings
from feldblick.db.models import CandidateList
from feldblick.errors import ExternalServiceError
from feldblick.external.gbif import Cell, Gbif, state_gid
from feldblick.validation.evaluate import Row


def prior_years(observed: str, span: int, default_year: int = 2026) -> tuple[int, int]:
    """Zeitraum des Vorwissens für einen Eintrag, `span` Jahre bis vor das Beobachtungsjahr."""
    year = int(observed[:4]) if observed[:4].isdigit() else default_year
    return (year - span, year - 1)


async def priors_for(
    db: AsyncSession, settings: Settings, rows: Sequence[Row], candidate_list: str
) -> dict[str, list[float]]:
    """Vorwissen je Eintrag über die gelieferten Kandidaten, nur für Einträge mit Fundort."""
    instance = await species.instance_settings(db)
    list_id = await db.scalar(select(CandidateList.id).where(CandidateList.slug == candidate_list))
    national, n_taxa = await _national(db, list_id)
    states: dict[tuple[str, tuple[int, int]], Counts] = {}
    local: dict[tuple[str, tuple[int, int]], Counts | None] = {}
    result: dict[str, list[float]] = {}
    # Derselbe Client wie im Betrieb, damit Schalter, Offline-Betrieb und Attrappen gelten.
    async with external.client() as http:
        gbif = Gbif(db, settings, http, instance.retention.external_cache_days)
        for row in rows:
            place = row.expected.get("zelle")
            if not place:
                continue
            years = prior_years(str(row.expected.get("beobachtet") or ""), instance.prior_years)
            cell = Cell.around(
                float(place["lat"]), float(place["lon"]), instance.query_grid_degrees
            )
            finer: list[Counts] = []
            try:
                region = await gbif.region_of(cell)
                gid, _ = state_gid(region.content)
                if gid:
                    # Wie bei den Zellen gilt eine Antwort nur für ihren Zeitraum.
                    state_key = (gid, years)
                    if state_key not in states:
                        answer = await gbif.species_in_region(gid, years)
                        states[state_key] = Counts.from_facet(answer.content)
                    finer.append(states[state_key])
            except ExternalServiceError:
                pass
            key = (cell.label(), years)
            if key not in local:
                try:
                    answer = await gbif.species_near(cell, instance.prior_radius_km, years)
                    local[key] = Counts.from_facet(answer.content)
                except ExternalServiceError:
                    local[key] = None
            if local[key] is not None:
                finer.append(local[key])  # type: ignore[arg-type]
            keys = [int(k) for k in row.predicted["keys"]]
            values = smooth(keys, national, n_taxa, finer, PSEUDO_COUNT)
            if all(math.isfinite(v) and v > 0 for v in values):
                result[row.external_id] = values
    return result
