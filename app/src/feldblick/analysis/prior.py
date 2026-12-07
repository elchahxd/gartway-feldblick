"""Standort und Jahreszeit als Vorwissen für die Artbestimmung.

Das Vorwissen ist die Häufigkeit der Kandidaten in GBIF-Beobachtungen um den Fundort.
Abgefragt wird nur über die Mitte einer Rasterzelle. Die Zählungen werden stufenweise
geglättet: Deutschland aus der Kandidatenliste mit Laplace-Glättung, darauf das
Bundesland und darauf der Umkreis, jeweils mit `PSEUDO_COUNT` Beobachtungen der
gröberen Stufe als Vorgabe. Umkreis und Bundesland zählen die Wurzeltaxa der Liste,
etwa die Familien der Bestäuber. Fehlt eine Stufe, weil der Dienst abgeschaltet oder nicht
erreichbar ist, gilt die nächstgröbere.

Die Verknüpfung mit dem Bild ist log p = log p_Bild + w · log p_Vorwissen. Das Gewicht
w und die Konformitätswerte mit Vorwissen stammen aus dem Kalibrierteil. Fehlen sie,
gilt `DEFAULT_WEIGHT`, und die Menge mit Vorwissen ist als nicht kalibriert
gekennzeichnet.

Hinweise entstehen für den besten Vorschlag und die Mitglieder der Vorhersagemenge,
wenn im Umkreis von 50 km kein Nachweis vorliegt oder der Aufnahmemonat außerhalb der
üblichen Beobachtungsmonate in Deutschland liegt. Ein eigener Hinweis entsteht, wenn das
Vorwissen den besten Vorschlag des Bildes verdrängt. Alle erhöhen die Prüfpriorität, damit
Fachleute einen Widerspruch zwischen Bild und Fundmeldungen ansehen.
"""

from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import numpy as np
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import external
from feldblick.analysis import species
from feldblick.config import Settings
from feldblick.db.models import (
    CandidateList,
    CandidateListTaxon,
    Evidence,
    EvidenceKind,
    Job,
    Photo,
    Project,
    SpeciesPrediction,
    Taxon,
)
from feldblick.errors import ExternalServiceError
from feldblick.external.cache import CachedResponse
from feldblick.external.gbif import (
    LICENSE,
    POINT_LICENSE,
    TRACHEOPHYTA,
    Cell,
    Gbif,
    citation,
    facet_counts,
    occurrence_points,
    state_gid,
)
from feldblick.instance import InstanceSettings
from feldblick.jobs import queue
from feldblick.logs import get_logger
from feldblick.taxa.candidates import root_keys
from feldblick.worker import app_task

log = get_logger("feldblick.vorwissen")

PSEUDO_COUNT = 50.0
FAR_RADIUS_KM = 50.0
# Für so viele Kandidaten zeigt die Minikarte einzelne Fundmeldungen.
POINT_SPECIES = 3
MONTH_MIN_SHARE = 0.02
MONTH_MIN_OBSERVATIONS = 50
MONTH_CANDIDATES = 5
DEFAULT_WEIGHT = 0.5
BERLIN = ZoneInfo("Europe/Berlin")
# Stufe, die ein Auftrag für den Ausschnitt eines Clusters meldet.
CLUSTER_CROP = "clusterausschnitt"
PRIOR_HINTS = frozenset(
    {
        "kein_nachweis_50km",
        "ausserhalb_beobachtungsmonate",
        "vorwissen_verdraengt_bild",
        "vorwissen_eingeschraenkt",
        "vorwissen_nicht_kalibriert",
    }
)


@dataclass(frozen=True)
class Counts:
    counts: dict[int, int]
    total: int

    @classmethod
    def from_facet(cls, content: Any) -> Counts:
        counts = facet_counts(content)
        return cls(counts, sum(counts.values()))


def consistent_far(near: Counts | None, far: Counts) -> Counts | None:
    """Die Zählung im weiten Umkreis, wenn sie zur Zählung im engen passt. Der weite Umkreis
    enthält den engen und kann nicht weniger Meldungen haben. Sonst stammen die Antworten aus
    verschiedenen Ständen oder eine ist unvollständig, und ein Hinweis darauf wäre falsch."""
    if near is not None and far.total < near.total:
        return None
    return far


def smooth(
    keys: list[int], national: Counts, n_taxa: int, finer: list[Counts], pseudo: float
) -> list[float]:
    """Geglättetes Vorwissen über die Kandidaten, normiert auf Summe 1.

    `finer` geht von grob nach fein (Bundesland, dann Umkreis)."""
    size = max(n_taxa, len(keys), 1)
    p = {k: (national.counts.get(k, 0) + 1.0) / (national.total + size) for k in keys}
    for level in finer:
        p = {k: (level.counts.get(k, 0) + pseudo * p[k]) / (level.total + pseudo) for k in keys}
    total = sum(p.values())
    return [p[k] / total for k in keys]


def month_hint(taxon_key: int, month: int, distribution: dict[int, int]) -> dict[str, Any] | None:
    total = sum(distribution.values())
    if total < MONTH_MIN_OBSERVATIONS:
        return None
    share = distribution.get(month, 0) / total
    if share >= MONTH_MIN_SHARE:
        return None
    return {
        "code": "ausserhalb_beobachtungsmonate",
        "taxon_key": taxon_key,
        "monat": month,
        "anteil": round(share, 4),
        "beobachtungen": total,
    }


@dataclass
class Gathered:
    """Zählungen und Belege, die für eine Bestimmung abgerufen wurden."""

    level: str = "deutschland"
    local: Counts | None = None
    state: Counts | None = None
    state_name: str | None = None
    far: Counts | None = None
    evidence: list[uuid.UUID] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)


class PriorService:
    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        http: httpx.AsyncClient,
        instance: InstanceSettings,
        photo: Photo,
        roots: list[int] | None = None,
    ) -> None:
        self.db = db
        self.instance = instance
        self.photo = photo
        self.gbif = Gbif(db, settings, http, instance.retention.external_cache_days)
        # Wurzeltaxa der Kandidatenliste, damit Umkreis und Bundesland dieselbe Gruppe zählen.
        self.roots: int | list[int] = TRACHEOPHYTA
        if roots:
            self.roots = roots[0] if len(roots) == 1 else roots

    async def evidence(
        self,
        response: CachedResponse,
        title: str,
        keys: list[int],
        counts: Counts | None,
        radius_km: float | None = None,
        license: str = LICENSE,
        extra: dict[str, Any] | None = None,
    ) -> uuid.UUID:
        existing = await self.db.scalar(
            select(Evidence.id).where(
                Evidence.sha256 == response.sha256,
                Evidence.photo_id == self.photo.id,
                Evidence.url == response.url[:1000],
            )
        )
        if existing is not None:
            return existing
        content: dict[str, Any] = {"abfrage": response.url, "zwischenspeicher": response.from_cache}
        if counts is not None:
            content["gesamt"] = counts.total
            content["zaehlungen"] = {str(k): counts.counts.get(k, 0) for k in keys}
        if radius_km is not None:
            content["umkreis_km"] = radius_km
        content.update(extra or {})
        row = Evidence(
            kind=EvidenceKind.GBIF_OCCURRENCES,
            source="GBIF",
            title=title,
            citation=citation(response),
            license=license,
            url=response.url[:1000],
            retrieved_at=response.retrieved_at,
            content=content,
            sha256=response.sha256,
            project_id=self.photo.project_id,
            photo_id=self.photo.id,
        )
        self.db.add(row)
        await self.db.flush()
        return row.id

    async def gather(self, cell: Cell, years: tuple[int, int], keys: list[int]) -> Gathered:
        found = Gathered()
        radius = self.instance.prior_radius_km
        try:
            response = await self.gbif.region_of(cell)
            gid, found.state_name = state_gid(response.content)
            if gid:
                state = await self.gbif.species_in_region(gid, years, self.roots)
                found.state = Counts.from_facet(state.content)
                found.level = "bundesland"
                found.evidence.append(
                    await self.evidence(
                        state, f"GBIF-Nachweise in {found.state_name}", keys, found.state
                    )
                )
        except ExternalServiceError:
            found.limitations.append("bundesland")
        try:
            local = await self.gbif.species_near(cell, radius, years, self.roots)
            found.local = Counts.from_facet(local.content)
            found.level = "umkreis"
            found.evidence.append(
                await self.evidence(
                    local,
                    f"GBIF-Nachweise im Umkreis von {radius:g} km",
                    keys,
                    found.local,
                    radius,
                )
            )
        except ExternalServiceError:
            found.limitations.append("umkreis")
        try:
            far = await self.gbif.species_near(cell, FAR_RADIUS_KM, years, self.roots)
            found.far = consistent_far(found.local, Counts.from_facet(far.content))
            if found.far is None:
                found.limitations.append("umkreis_50km_widerspruch")
            else:
                found.evidence.append(
                    await self.evidence(
                        far,
                        f"GBIF-Nachweise im Umkreis von {FAR_RADIUS_KM:g} km",
                        keys,
                        found.far,
                        FAR_RADIUS_KM,
                    )
                )
        except ExternalServiceError:
            found.limitations.append("umkreis_50km")
        return found

    async def points(
        self, cell: Cell, radius_km: float, years: tuple[int, int], keys: list[int]
    ) -> dict[str, Any] | None:
        """Fundmeldungen der wahrscheinlichsten Kandidaten als Punkte für die Minikarte."""
        taxa: list[dict[str, Any]] = []
        points: list[list[float]] = []
        complete = True
        for key in keys[:POINT_SPECIES]:
            try:
                response = await self.gbif.occurrences_near(cell, radius_km, years, key)
            except ExternalServiceError:
                complete = False
                continue
            total, found, datasets = occurrence_points(response.content, key)
            await self.evidence(
                response,
                f"Fundmeldungen von Art {key} im Umkreis von {radius_km:g} km",
                [],
                None,
                radius_km,
                license=POINT_LICENSE,
                extra={"art": key, "treffer": total, "datensaetze": datasets},
            )
            taxa.append({"taxon_key": key, "gesamt": total, "gezeigt": len(found)})
            points += [[*point, key] for point in found]
        if not taxa:
            return None
        return {"arten": taxa, "punkte": points, "vollstaendig": complete}

    async def month_hints(self, keys: list[int], month: int) -> tuple[list[dict[str, Any]], bool]:
        hints: list[dict[str, Any]] = []
        complete = True
        for key in keys[:MONTH_CANDIDATES]:
            try:
                response = await self.gbif.months(key)
            except ExternalServiceError:
                complete = False
                continue
            distribution = facet_counts(response.content)
            await self.evidence(response, f"Beobachtungsmonate in Deutschland, Art {key}", [], None)
            hint = month_hint(key, month, distribution)
            if hint:
                hints.append(hint)
        return hints, complete


async def _coordinates(db: AsyncSession, photo_id: uuid.UUID) -> tuple[float, float] | None:
    row = (
        await db.execute(
            select(func.ST_Y(Photo.location), func.ST_X(Photo.location)).where(
                Photo.id == photo_id, Photo.location.is_not(None)
            )
        )
    ).first()
    return (float(row[0]), float(row[1])) if row else None


async def _national(db: AsyncSession, list_id: uuid.UUID | None) -> tuple[Counts, int]:
    if list_id is None:
        return Counts({}, 0), 0
    rows = (
        await db.execute(
            select(CandidateListTaxon.taxon_id, CandidateListTaxon.occurrence_count).where(
                CandidateListTaxon.list_id == list_id
            )
        )
    ).all()
    gbif_keys = {
        taxon_id: key
        for taxon_id, key in (
            await db.execute(
                select(Taxon.id, Taxon.gbif_key).where(Taxon.id.in_([r[0] for r in rows]))
            )
        ).all()
        if key is not None
    }
    counts = {int(gbif_keys[r[0]]): int(r[1]) for r in rows if r[0] in gbif_keys}
    return Counts(counts, sum(counts.values())), len(rows)


def _evaluation_json(
    evaluation: species.Evaluation, candidates: list[species.Candidate]
) -> dict[str, Any]:
    return {
        "prediction_set": [candidates[i].taxon_key for i in evaluation.prediction_set],
        "top_probability": evaluation.top_probability,
        "higher_rank": evaluation.higher_rank,
        "review_reasons": evaluation.reasons,
        "kalibriert": evaluation.calibrated,
    }


async def apply(
    db: AsyncSession, settings: Settings, http: httpx.AsyncClient, prediction_id: uuid.UUID
) -> str:
    """Wendet das Vorwissen auf eine Bestimmung an oder nimmt es zurück. Liefert die Stufe."""
    prediction = await db.get(SpeciesPrediction, prediction_id, with_for_update=True)
    if prediction is None:
        return "fehlt"
    cluster = prediction.params.get("cluster")
    if cluster and _untouched_crop(prediction):
        return CLUSTER_CROP
    photo = await db.get(Photo, prediction.photo_id)
    project = await db.get(Project, photo.project_id) if photo else None
    if photo is None or project is None:
        return "fehlt"
    image_only = list(prediction.candidates_without_prior)
    keys = [int(c["taxon_key"]) for c in image_only]
    raw = [float(c["score"]) for c in image_only]
    candidates = await species.load_candidates(db, keys)
    candidate_list = (
        await db.get(CandidateList, prediction.candidate_list_id)
        if prediction.candidate_list_id
        else None
    )
    calibration = await species.calibration_for(
        db, prediction.model, candidate_list.group if candidate_list else None
    )
    instance = await species.instance_settings(db)
    thresholds = instance.review
    base_hints = [h for h in prediction.hints if h.get("code") not in PRIOR_HINTS]
    base = species.evaluate(raw, candidates, calibration, thresholds, job_id=prediction.job_id)
    params = dict(prediction.params)
    if cluster:
        # Frühere Versionen wandten das Vorwissen des Projekts auch auf Ausschnitte eines
        # Clusters an. Es gilt wieder die Bestimmung aus dem Bild allein, und die Vorschläge
        # des Clusters werden neu berechnet.
        from feldblick.analysis.composition import update_suggestions

        _store(prediction, candidates, raw, base, base_hints, None, [])
        params["vorwissen"] = dict(species.CLUSTER_CROP_PRIOR)
        prediction.params = params
        prediction.prior_used = False
        prediction.prior_weight = 0.0
        prediction.needs_review = False
        prediction.review_reasons = []
        prediction.random_sample = False
        await db.flush()
        await update_suggestions(db, str(cluster["result_id"]), int(cluster["index"]))
        return CLUSTER_CROP
    state = species.prior_status(photo, project)
    coordinates = await _coordinates(db, photo.id) if state["status"] != "aus" else None
    if coordinates is None:
        _store(prediction, candidates, raw, base, base_hints, None, [])
        params["vorwissen"] = state if state["status"] == "aus" else {"status": "aus"}
        prediction.params = params
        prediction.prior_used = False
        prediction.prior_weight = 0.0
        await db.flush()
        return "aus"

    roots = root_keys(candidate_list.query) if candidate_list else None
    service = PriorService(db, settings, http, instance, photo, roots)
    cell = Cell.around(coordinates[0], coordinates[1], instance.query_grid_degrees)
    now = await queue.db_now(db)
    years = (now.year - instance.prior_years + 1, now.year)
    gathered = await service.gather(cell, years, keys)
    national, n_taxa = await _national(db, prediction.candidate_list_id)
    finer = [c for c in (gathered.state, gathered.local) if c is not None]
    prior_values = smooth(keys, national, n_taxa, finer, PSEUDO_COUNT)
    weight = calibration.prior_weight
    weight_source = "kalibrierteil"
    if weight is None:
        weight, weight_source = DEFAULT_WEIGHT, "voreinstellung"
    prior = species.PriorInput(
        log_prior=tuple(float(np.log(v)) for v in prior_values),
        weight=weight,
        scores=calibration.prior_scores if weight_source == "kalibrierteil" else (),
    )
    first = species.evaluate(
        raw, candidates, calibration, thresholds, job_id=prediction.job_id, prior=prior
    )
    concerned = [first.top, *[i for i in first.prediction_set if i != first.top]]
    concerned_keys = [candidates[i].taxon_key for i in concerned]
    hints: list[dict[str, Any]] = []
    if gathered.far is not None:
        # Der weite Umkreis enthält den engen. Eine Meldung dort zählt also auch hier, selbst wenn
        # die beiden Antworten zu verschiedenen Zeiten abgerufen wurden.
        near = gathered.local.counts if gathered.local is not None else {}
        hints += [
            {"code": "kein_nachweis_50km", "taxon_key": k, "radius_km": FAR_RADIUS_KM}
            for k in concerned_keys
            if gathered.far.counts.get(k, 0) == 0 and near.get(k, 0) == 0
        ]
    if first.top != base.top:
        hints.append(
            {
                "code": "vorwissen_verdraengt_bild",
                "taxon_key": candidates[first.top].taxon_key,
                "bild_taxon_key": candidates[base.top].taxon_key,
            }
        )
    month = photo.captured_at.astimezone(BERLIN).month if photo.captured_at else None
    if month is not None:
        found, complete = await service.month_hints(concerned_keys, month)
        hints += found
        if not complete:
            gathered.limitations.append("monate")
    else:
        gathered.limitations.append("aufnahmedatum")
    final = species.evaluate(
        raw,
        candidates,
        calibration,
        thresholds,
        job_id=prediction.job_id,
        prior_hints=hints,
        prior=prior,
    )
    # Die Punkte veranschaulichen nur. Fehlen sie, bleibt das Vorwissen unverändert.
    shown = [candidates[i].taxon_key for i in final.order]
    occurrences = await service.points(cell, instance.prior_radius_km, years, shown)
    extra: list[dict[str, Any]] = []
    if gathered.limitations:
        extra.append(
            {
                "code": "vorwissen_eingeschraenkt",
                "stufe": gathered.level,
                "fehlt": sorted(set(gathered.limitations)),
            }
        )
    if not prior.calibrated:
        extra.append({"code": "vorwissen_nicht_kalibriert"})
    _store(prediction, candidates, raw, final, base_hints + hints + extra, prior_values, hints)
    params["vorwissen"] = {
        "status": "angewandt",
        "stufe": gathered.level,
        "gewicht": weight,
        "gewicht_quelle": weight_source,
        "kalibriert": final.calibrated,
        "glaettung": PSEUDO_COUNT,
        "zelle": {"lat": cell.lat, "lon": cell.lon, "groesse_grad": cell.size},
        "radius_km": instance.prior_radius_km,
        "jahre": list(years),
        "monat": month,
        "bundesland": gathered.state_name,
        "einschraenkungen": sorted(set(gathered.limitations)),
        "belege": [str(e) for e in gathered.evidence],
        "fundpunkte": occurrences,
        "ohne_vorwissen": _evaluation_json(base, candidates),
    }
    prediction.params = params
    prediction.prior_used = True
    prediction.prior_weight = weight
    await db.flush()
    return gathered.level


def _untouched_crop(prediction: SpeciesPrediction) -> bool:
    """Ob die Bestimmung eines Clusterausschnitts noch ohne Vorwissen und Prüfgründe ist."""
    return (
        prediction.params.get("vorwissen") == species.CLUSTER_CROP_PRIOR
        and not prediction.prior_used
        and not prediction.needs_review
    )


def _store(
    prediction: SpeciesPrediction,
    candidates: list[species.Candidate],
    raw: list[float],
    evaluation: species.Evaluation,
    hints: list[dict[str, Any]],
    prior_values: list[float] | None,
    prior_hints: list[dict[str, Any]],
) -> None:
    by_key: dict[int, list[str]] = {}
    for hint in prior_hints:
        by_key.setdefault(int(hint["taxon_key"]), []).append(str(hint["code"]))
    ranked = []
    for i in evaluation.order:
        entry = species.candidate_json(candidates[i], raw[i], evaluation.probabilities[i])
        if prior_values is not None:
            entry["prior"] = round(prior_values[i], 6)
            entry["hinweise"] = by_key.get(candidates[i].taxon_key, [])
        ranked.append(entry)
    top = candidates[evaluation.top]
    prediction.candidates = ranked
    prediction.prediction_set = [candidates[i].taxon_key for i in evaluation.prediction_set]
    prediction.top_taxon_id = top.taxon_id
    prediction.top_probability = evaluation.top_probability
    prediction.higher_rank = evaluation.higher_rank
    prediction.hints = hints
    prediction.needs_review = bool(evaluation.reasons)
    prediction.review_reasons = evaluation.reasons
    prediction.review_priority = evaluation.review_priority


@app_task(species.PRIOR_TASK)
async def run(db: AsyncSession, settings: Settings, job: Job) -> dict[str, Any]:
    """Vorwissen für eine Bestimmung oder für alle aktuellen Bestimmungen eines Projekts."""
    if "prediction_id" in job.params:
        ids = [uuid.UUID(str(job.params["prediction_id"]))]
    else:
        project_id = uuid.UUID(str(job.params["project_id"]))
        # Ausschnitte eines Clusters bleiben ohne Vorwissen (docs/zusammensetzung.md).
        ids = list(
            await db.scalars(
                select(SpeciesPrediction.id)
                .join(Photo, Photo.id == SpeciesPrediction.photo_id)
                .where(
                    Photo.project_id == project_id,
                    SpeciesPrediction.current,
                    ~SpeciesPrediction.params.has_key("cluster"),
                )
            )
        )
    levels: Counter[str] = Counter()
    async with external.client() as http:
        for prediction_id in ids:
            levels[await apply(db, settings, http, prediction_id)] += 1
    log.info("vorwissen", extra={"anzahl": len(ids)})
    return {"vorhersagen": len(ids), "stufen": dict(levels)}
