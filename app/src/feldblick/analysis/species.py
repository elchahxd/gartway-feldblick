"""Übernahme der Artbestimmung: Kalibrierung, Vorhersagemenge, Rangstufen und Prüfliste.

Der Worker liefert die Rohwerte der besten Kandidaten. Die Anwendung teilt sie durch
die Temperatur aus dem Modellregister, bildet Wahrscheinlichkeiten, die konforme
Vorhersagemenge und gegebenenfalls einen gesicherten Vorschlag auf Ebene der
Gattung oder Familie. Ohne Kalibrierung gilt die Temperatur 1, die Menge wird dann
ohne Zusicherung gebildet und so gekennzeichnet.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import numpy as np
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import instance_store
from feldblick.analysis import uncertainty
from feldblick.db.models import (
    CandidateList,
    Job,
    ModelRegistry,
    Photo,
    Project,
    Queue,
    SpeciesPrediction,
    Taxon,
)
from feldblick.instance import InstanceSettings, ReviewThresholds
from feldblick.jobs import queue
from feldblick.jobs.results import StoredFile, handles
from feldblick.taxa.candidates import DEFAULT_GROUP
from feldblick_protokoll import ResultEnvelope, SpeciesPayload

TASK = "species"
# Mitgelieferte Kalibrierung je Modell aus den Validierungsläufen (E-290).
SHIPPED_CALIBRATION = Path("config/kalibrierung/artbestimmung.json")
SHOWN_LEVELS = (0.8, 0.9, 0.95)
PRIOR_TASK = "species_prior"
# Zustand des Vorwissens für Ausschnitte eines Clusters. Ihre Bestimmungen dienen nur den
# Vorschlägen für die Benennung und bleiben ohne Vorwissen.
CLUSTER_CROP_PRIOR: dict[str, str] = {"status": "aus", "grund": "clusterausschnitt"}
PROTECTED_IUCN = frozenset({"CR", "EN", "VU"})
PRIOR_HINT_PRIORITY = 0.25


@dataclass(frozen=True)
class Calibration:
    """Aktive Kalibrierung eines Modells aus dem Modellregister."""

    temperature: float = 1.0
    scores: tuple[float, ...] = ()
    version: int | None = None
    dataset: dict[str, Any] = field(default_factory=dict)
    prior_weight: float | None = None
    prior_scores: tuple[float, ...] = ()
    # Verfahren der Konformitätswerte. Fassungen ohne Angabe rechneten mit APS (E-291).
    method: str = uncertainty.STANDARD_METHOD

    @property
    def calibrated(self) -> bool:
        return self.version is not None and bool(self.scores)

    def threshold(self, level: float) -> float:
        if not self.calibrated:
            return level
        return uncertainty.conformal_threshold(self.scores, level)


@dataclass(frozen=True)
class PriorInput:
    """Vorwissen je Kandidat als Logarithmus, mit Gewicht und eigener Kalibrierung.

    `scores` sind die Konformitätswerte des Kalibrierteils, berechnet mit Vorwissen.
    Fehlen sie, gilt die Menge mit Vorwissen als nicht kalibriert."""

    log_prior: tuple[float, ...]
    weight: float
    scores: tuple[float, ...] = ()

    @property
    def calibrated(self) -> bool:
        return bool(self.scores)


@dataclass(frozen=True)
class Candidate:
    taxon_id: int | None
    taxon_key: int
    scientific_name: str
    canonical_name: str
    name_de: str | None
    name_en: str | None
    genus: str | None
    family: str | None
    protected: bool


@dataclass(frozen=True)
class Evaluation:
    probabilities: list[float]
    order: list[int]
    prediction_set: list[int]
    top: int
    top_probability: float
    higher_rank: dict[str, Any] | None
    reasons: list[str]
    review_priority: float
    random_sample: bool
    calibrated: bool


def stored_calibrated(params: dict[str, Any], prior_used: bool) -> bool:
    """Ob ein gespeichertes Ergebnis mit übernommener Kalibrierung entstand."""
    if prior_used:
        return bool(params.get("vorwissen", {}).get("kalibriert"))
    return bool(params.get("kalibrierung", {}).get("kalibriert"))


def set_sentence(level: float, calibrated: bool) -> dict[str, str]:
    """Satz zur Vorhersagemenge in Deutsch und Englisch."""
    percent = round(level * 100)
    if calibrated:
        # Der erste Satz ist vorgegeben. Der zweite sagt, dass die Abdeckung ein Anteil über viele
        # Fotos ist und für das einzelne Foto keine Gewissheit bedeutet.
        return {
            "de": f"Mit {percent} Prozent Abdeckung liegt die Art in dieser Menge. Gemeint ist ein "
            f"Anteil über viele Fotos. Solche Mengen enthalten die richtige Art in etwa {percent} "
            "von 100 Fällen, für ein einzelnes Foto ist das keine Gewissheit.",
            "en": f"With {percent} percent coverage the species is in this set. This is a share "
            f"over many photos. Such sets contain the correct species in about {percent} of 100 "
            "cases, which is no guarantee for a single photo.",
        }
    return {
        "de": "Diese Menge ist noch nicht kalibriert. Sie enthält die wahrscheinlichsten "
        f"Kandidaten, bis ihre Modellwerte zusammen mindestens {percent} Prozent erreichen. "
        "Eine Abdeckung ist nicht zugesichert.",
        "en": "This set is not calibrated yet. It holds the most likely candidates until their "
        f"model scores add up to at least {percent} percent. Coverage is not guaranteed.",
    }


def in_sample(job_id: Any, rate: float) -> bool:
    """Feste Stichprobe aus der Kennung des Auftrags, damit sie wiederholbar ist."""
    if rate <= 0:
        return False
    digest = hashlib.sha256(f"stichprobe:{job_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64 < rate


def _higher_rank(
    probabilities: np.ndarray, candidates: list[Candidate], thresholds: ReviewThresholds
) -> dict[str, Any] | None:
    if float(probabilities.max()) >= thresholds.min_probability:
        return None
    for rank, attribute in (("GENUS", "genus"), ("FAMILY", "family")):
        sums = uncertainty.group_probabilities(
            probabilities, [getattr(c, attribute) for c in candidates]
        )
        if not sums:
            continue
        name, probability = max(sums.items(), key=lambda item: item[1])
        if probability >= thresholds.rank_probability:
            return {"rank": rank, "name": name, "probability": round(probability, 4)}
    return None


def evaluate(
    scores: list[float],
    candidates: list[Candidate],
    calibration: Calibration,
    thresholds: ReviewThresholds,
    *,
    job_id: Any,
    prior_hints: list[dict[str, Any]] | None = None,
    prior: PriorInput | None = None,
) -> Evaluation:
    """Wahrscheinlichkeiten, Menge, Rangstufe und Gründe für die Prüfliste.

    Mit Vorwissen ist die Wahrscheinlichkeit proportional zu Bildwahrscheinlichkeit mal
    Vorwissen hoch Gewicht, also eine gewichtete Summe der Logarithmen."""
    probabilities = uncertainty.softmax(np.asarray(scores), calibration.temperature)
    calibrated = calibration.calibrated
    threshold = calibration.threshold(thresholds.conformal_level)
    if prior is not None:
        logits = np.log(np.clip(probabilities, 1e-12, None)) + prior.weight * np.asarray(
            prior.log_prior
        )
        probabilities = uncertainty.softmax(logits, 1.0)
        calibrated = calibration.calibrated and prior.calibrated
        threshold = (
            uncertainty.conformal_threshold(prior.scores, thresholds.conformal_level)
            if calibrated
            else thresholds.conformal_level
        )
    order = [int(i) for i in np.argsort(-probabilities, kind="stable")]
    members = (
        uncertainty.method_set(
            probabilities,
            threshold,
            calibration.method,
            uncertainty.uniform_for(f"menge:{job_id}"),
        )
        if calibrated
        else uncertainty.mass_set(probabilities, thresholds.conformal_level)
    )
    top = order[0]
    top_probability = float(probabilities[top])
    reasons: list[str] = []
    if len(members) > thresholds.max_set_size:
        reasons.append("menge_gross")
    if top_probability < thresholds.min_probability:
        reasons.append("wahrscheinlichkeit_gering")
    if prior_hints:
        reasons.append("hinweis_vorwissen")
    if any(candidates[i].protected for i in members):
        reasons.append("schutzhinweis")
    sample = in_sample(job_id, thresholds.random_sample_rate)
    if sample:
        reasons.append("stichprobe")
    priority = (1.0 - top_probability) + 0.05 * max(0, len(members) - 1)
    if "schutzhinweis" in reasons:
        priority += 0.5
    top_key = candidates[top].taxon_key
    top_codes = {h.get("code") for h in prior_hints or [] if h.get("taxon_key") in (None, top_key)}
    priority += PRIOR_HINT_PRIORITY * len(top_codes)
    return Evaluation(
        probabilities=[round(float(p), 6) for p in probabilities],
        order=order,
        prediction_set=members,
        top=top,
        top_probability=round(top_probability, 6),
        higher_rank=_higher_rank(probabilities, candidates, thresholds),
        reasons=reasons,
        review_priority=round(min(priority, 2.0), 4),
        random_sample=sample,
        calibrated=calibrated,
    )


def calibration_group(dataset: dict[str, Any]) -> str:
    """Artengruppe, an deren Prüfsatz eine Kalibrierung bestimmt wurde. Ältere Fassungen
    nennen keine und stammen aus dem Prüfsatz der Gefäßpflanzen."""
    return str(dataset.get("artengruppe") or DEFAULT_GROUP)


async def calibration_for(db: AsyncSession, model: str, group: str | None = None) -> Calibration:
    """Aktive Kalibrierung eines Modells. Mit `group` nur, wenn sie für diese Artengruppe
    bestimmt wurde, sonst gilt die Bestimmung als nicht kalibriert (E-251)."""
    entry = await db.scalar(
        select(ModelRegistry).where(
            ModelRegistry.task == TASK, ModelRegistry.name == model, ModelRegistry.active
        )
    )
    if entry is None:
        return Calibration()
    config = dict(entry.config)
    if group is not None and calibration_group(dict(config.get("dataset", {}))) != group:
        return Calibration()
    prior = dict(config.get("prior") or {})
    return Calibration(
        temperature=float(config.get("temperature", 1.0)),
        scores=tuple(float(s) for s in config.get("conformal_scores", [])),
        version=entry.config_version,
        dataset=dict(config.get("dataset", {})),
        prior_weight=float(prior["weight"]) if "weight" in prior else None,
        prior_scores=tuple(float(s) for s in prior.get("conformal_scores", [])),
        method=str(config.get("verfahren", uncertainty.LEGACY_METHOD)),
    )


async def instance_settings(db: AsyncSession) -> InstanceSettings:
    return await instance_store.current(db)


async def load_candidates(db: AsyncSession, keys: list[int]) -> list[Candidate]:
    rows = {t.gbif_key: t for t in await db.scalars(select(Taxon).where(Taxon.gbif_key.in_(keys)))}
    found: list[Candidate] = []
    for key in keys:
        taxon = rows.get(key)
        if taxon is None:
            found.append(Candidate(None, key, str(key), str(key), None, None, None, None, False))
            continue
        found.append(
            Candidate(
                taxon_id=taxon.id,
                taxon_key=key,
                scientific_name=taxon.scientific_name,
                canonical_name=taxon.canonical_name,
                name_de=taxon.name_de,
                name_en=taxon.name_en,
                genus=taxon.genus,
                family=taxon.family,
                protected=taxon.sensitive or (taxon.iucn_category or "") in PROTECTED_IUCN,
            )
        )
    return found


def candidate_json(candidate: Candidate, score: float, probability: float) -> dict[str, Any]:
    return {
        "taxon_id": candidate.taxon_id,
        "taxon_key": candidate.taxon_key,
        "scientific_name": candidate.scientific_name,
        "canonical_name": candidate.canonical_name,
        "name_de": candidate.name_de,
        "name_en": candidate.name_en,
        "genus": candidate.genus,
        "family": candidate.family,
        "score": score,
        "probability": probability,
        "protected": candidate.protected,
    }


@handles("species")
async def take_species(
    db: AsyncSession, job: Job, envelope: ResultEnvelope, _files: dict[str, StoredFile]
) -> None:
    payload = cast(SpeciesPayload, envelope.payload)
    if job.photo_id is None:
        return
    keys = [s.taxon_key for s in payload.scores]
    raw = [s.score for s in payload.scores]
    found = await load_candidates(db, keys)
    candidate_list = await db.scalar(
        select(CandidateList).where(CandidateList.slug == payload.candidate_list)
    )
    group = candidate_list.group if candidate_list else None
    calibration = await calibration_for(db, envelope.model.name, group)
    settings = await instance_settings(db)
    thresholds = settings.review
    hints = list(job.params.get("prior_hints", []))
    result = evaluate(raw, found, calibration, thresholds, job_id=job.id, prior_hints=hints)
    ranked = [candidate_json(found[i], raw[i], result.probabilities[i]) for i in result.order]
    choice = dict(job.params.get("kandidatenliste") or {})
    list_params = {
        "slug": payload.candidate_list,
        "name": candidate_list.name if candidate_list else None,
        "artengruppe": group,
        **choice,
    }
    detection = job.params.get("markierung")
    region = payload.region.model_dump() if payload.region else None
    cluster = job.params.get("cluster")
    # Eine Bestimmung löst nur die frühere Bestimmung desselben Ausschnitts ab. Ausschnitte
    # verschiedener Cluster bleiben nebeneinander bestehen, auch wenn ihr Quadrat gleich ist.
    same_crop = (
        SpeciesPrediction.params.contains(
            {"cluster": {"result_id": str(cluster["result_id"]), "index": int(cluster["index"])}}
        )
        if cluster
        else ~SpeciesPrediction.params.has_key("cluster")
    )
    await db.execute(
        update(SpeciesPrediction)
        .where(
            SpeciesPrediction.photo_id == job.photo_id,
            SpeciesPrediction.current,
            SpeciesPrediction.region.is_(None)
            if region is None
            else SpeciesPrediction.region == region,
            same_crop,
        )
        .values(current=False)
    )
    top = found[result.top]
    photo = await db.get(Photo, job.photo_id)
    project = await db.get(Project, photo.project_id) if photo else None
    prior_state = dict(CLUSTER_CROP_PRIOR) if cluster else prior_status(photo, project)
    prediction = SpeciesPrediction(
        photo_id=job.photo_id,
        job_id=job.id,
        region=region,
        candidate_list_id=candidate_list.id if candidate_list else None,
        model=envelope.model.name,
        model_revision=envelope.model.revision,
        params=dict(envelope.params)
        | {
            "kalibrierung": {
                "version": calibration.version,
                "datensatz": calibration.dataset,
                "kalibriert": calibration.calibrated,
                "verfahren": calibration.method if calibration.calibrated else None,
            },
            "vorwissen": prior_state,
            "kandidatenliste": list_params,
        }
        | ({"cluster": dict(cluster)} if cluster else {})
        | ({"markierung": dict(detection)} if isinstance(detection, dict) else {}),
        seed=envelope.seed,
        code_version=envelope.code_version,
        candidates=ranked,
        candidates_without_prior=ranked,
        prediction_set=[found[i].taxon_key for i in result.prediction_set],
        set_level=thresholds.conformal_level,
        temperature=calibration.temperature,
        prior_used=False,
        prior_weight=0.0,
        top_taxon_id=top.taxon_id,
        top_probability=result.top_probability,
        higher_rank=result.higher_rank,
        hints=hints if calibration.calibrated else [*hints, {"code": "nicht_kalibriert"}],
        needs_review=bool(result.reasons),
        review_reasons=result.reasons,
        review_priority=result.review_priority,
        random_sample=result.random_sample,
    )
    if cluster:
        # Ausschnitte eines Clusters sind Vorschläge für die Benennung durch Fachleute
        # und gehen nicht in die Prüfliste der Artbestimmung.
        prediction.needs_review = False
        prediction.review_reasons = []
        prediction.random_sample = False
    db.add(prediction)
    await db.flush()
    if cluster:
        from feldblick.analysis.composition import update_suggestions

        await update_suggestions(db, str(cluster["result_id"]), int(cluster["index"]))
    if prior_state["status"] == "ausstehend":
        await queue.enqueue(
            db,
            queue=Queue.APP,
            kind=PRIOR_TASK,
            params={"prediction_id": str(prediction.id)},
            priority=job.priority,
            photo_id=job.photo_id,
            project_id=job.project_id,
            parent_id=job.id,
            created_by=job.created_by,
            idempotency_key=f"{PRIOR_TASK}:{prediction.id}",
        )


def prior_status(photo: Photo | None, project: Project | None) -> dict[str, Any]:
    """Ob das Vorwissen für eine neue Bestimmung angewandt wird, und wenn nicht, warum."""
    if project is None or not project.prior_enabled:
        return {"status": "aus", "grund": "projekt"}
    if photo is None or photo.location is None:
        return {"status": "aus", "grund": "kein_fundort"}
    return {"status": "ausstehend"}


async def activate_calibration(
    db: AsyncSession,
    *,
    model: str,
    revision: str,
    source: str,
    license: str,
    temperature: float,
    conformal_scores: list[float],
    dataset: dict[str, Any],
    reason: str,
    prior_weight: float | None = None,
    prior_scores: list[float] | None = None,
) -> ModelRegistry:
    """Legt eine neue Fassung der Kalibrierung an und schaltet sie aktiv.

    Die Konformitätswerte des Kalibrierteils werden gespeichert, damit sich die Schwelle
    für jedes eingestellte Niveau berechnen lässt. Gewicht und Konformitätswerte mit
    Vorwissen stammen ebenfalls aus dem Kalibrierteil."""
    previous = await db.scalar(
        select(ModelRegistry)
        .where(ModelRegistry.task == TASK, ModelRegistry.name == model)
        .order_by(ModelRegistry.config_version.desc())
        .limit(1)
    )
    # Jedes Modell hat seine eigene aktive Kalibrierung (E-290).
    await db.execute(
        update(ModelRegistry)
        .where(ModelRegistry.task == TASK, ModelRegistry.name == model)
        .values(active=False)
    )
    await db.flush()
    entry = ModelRegistry(
        task=TASK,
        name=model,
        source=source,
        revision=revision,
        license=license,
        config={
            "temperature": round(temperature, 6),
            "verfahren": uncertainty.STANDARD_METHOD,
            "conformal_scores": sorted(round(float(s), 6) for s in conformal_scores),
            # Zum Nachlesen. Die Anwendung berechnet die Schwelle für das eingestellte Niveau
            # aus den Konformitätswerten.
            "schwellen": {
                f"{level:.2f}": round(
                    min(uncertainty.conformal_threshold(conformal_scores, level), 2.0), 6
                )
                for level in SHOWN_LEVELS
            },
            "dataset": dataset,
        }
        | (
            {
                "prior": {
                    "weight": round(prior_weight, 6),
                    "conformal_scores": sorted(round(float(s), 6) for s in prior_scores or []),
                }
            }
            if prior_weight is not None
            else {}
        ),
        config_version=(previous.config_version + 1) if previous else 1,
        reason=reason,
        active=True,
    )
    db.add(entry)
    await db.flush()
    return entry


def shipped_calibrations(path: Path = SHIPPED_CALIBRATION) -> list[dict[str, Any]]:
    """Einträge der mitgelieferten Kalibrierung, leer ohne Datei."""
    if not path.exists():
        return []
    return list(json.loads(path.read_text(encoding="utf-8")).get("modelle", []))


async def seed_calibrations(db: AsyncSession, path: Path = SHIPPED_CALIBRATION) -> list[str]:
    """Spielt die mitgelieferte Kalibrierung für jedes Modell ein, das noch keinen Eintrag im
    Register hat. Vorhandene Fassungen bleiben unberührt, auch inaktive, damit eine bewusste
    Abschaltung nicht beim nächsten Start zurückkehrt. Gibt die eingespielten Modelle zurück."""
    seeded: list[str] = []
    for item in shipped_calibrations(path):
        known = await db.scalar(
            select(ModelRegistry.id)
            .where(ModelRegistry.task == TASK, ModelRegistry.name == item["name"])
            .limit(1)
        )
        if known is not None:
            continue
        db.add(
            ModelRegistry(
                task=TASK,
                name=item["name"],
                source=item["source"],
                revision=item["revision"],
                license=item["license"],
                config=item["config"],
                config_version=1,
                reason=item["reason"],
                active=True,
            )
        )
        seeded.append(item["name"])
    await db.flush()
    return seeded


def coverage(prediction_sets: list[list[int]], labels: list[int]) -> float:
    """Anteil der Beispiele, deren richtige Art in der Menge liegt."""
    if not labels:
        return math.nan
    hits = sum(
        1 for members, label in zip(prediction_sets, labels, strict=True) if label in members
    )
    return hits / len(labels)
