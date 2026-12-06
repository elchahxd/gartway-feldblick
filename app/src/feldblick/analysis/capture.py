"""Übernahme der Bildzuordnung mit Hinweisen aus den Metadaten.

Das Modell liefert eine Verteilung über die fünf Aufnahmearten. Hinweise aus den
Metadaten (GeoTIFF, Neigung der Drohnenkamera, Flughöhe, Brennweite) multiplizieren
die Wahrscheinlichkeiten nach den Regeln in `config/analysewege.yaml`. Gespeichert
werden Modellwerte, angewandte Hinweise, die kombinierte Verteilung und, falls
geliefert, die Verteilung über die Motive für die Wahl der Kandidatenliste. Hat eine
Fachperson die Aufnahmeart bereits festgelegt, bleibt ihre Entscheidung bestehen.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

from feldblick.analysis import chain
from feldblick.analysis.pathways import CAPTURE_CLASSES, CaptureClass, CaptureKindRules, active
from feldblick.db.models import CaptureKind, Job, Photo, PhotoStatus, Provenance
from feldblick.jobs.results import StoredFile, handles
from feldblick_protokoll import CaptureKindPayload, ResultEnvelope

UNCERTAIN = "zuordnung_unsicher"


@dataclass(frozen=True)
class Decision:
    kind: CaptureClass
    confidence: float
    scores: dict[str, float]
    hints: list[str]
    decided_by_hints: bool


def _number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def facts(photo_exif: dict[str, Any], photo_geo: dict[str, Any]) -> dict[str, Any]:
    """Für die Hinweise relevante Angaben eines Fotos."""
    return {
        "geotiff": bool(photo_geo.get("epsg")),
        "camera_pitch": _number(photo_exif.get("kameraneigung_grad")),
        "flight_height": _number(photo_exif.get("flughoehe_m")),
        "focal_35mm": _number(photo_exif.get("brennweite_35mm")),
    }


def _matches(condition: Any, known: dict[str, Any]) -> bool:
    checks: list[tuple[Any, str, str]] = [
        (condition.camera_pitch_max, "camera_pitch", "max"),
        (condition.camera_pitch_min, "camera_pitch", "min"),
        (condition.flight_height_min, "flight_height", "min"),
        (condition.flight_height_max, "flight_height", "max_exclusive"),
        (condition.focal_35mm_min, "focal_35mm", "min"),
        (condition.focal_35mm_max, "focal_35mm", "max"),
    ]
    if condition.geotiff is not None and known["geotiff"] != condition.geotiff:
        return False
    for limit, key, mode in checks:
        if limit is None:
            continue
        value = known[key]
        if value is None:
            return False
        if mode == "min" and value < limit:
            return False
        if mode == "max" and value > limit:
            return False
        if mode == "max_exclusive" and value >= limit:
            return False
    return True


def _normalized(values: dict[str, float]) -> dict[str, float]:
    total = sum(values.values())
    return {k: values[k] / total for k in CAPTURE_CLASSES}


def decide(
    model_scores: dict[str, float], known: dict[str, Any], rules: CaptureKindRules
) -> Decision:
    base = _normalized({k: max(float(model_scores.get(k, 0.0)), 1e-6) for k in CAPTURE_CLASSES})
    combined = dict(base)
    applied: list[str] = []
    for hint in rules.hints:
        if _matches(hint.when, known):
            applied.append(hint.id)
            for klass, factor in hint.factors.items():
                combined[klass] *= factor
    combined = _normalized(combined)
    kind = max(CAPTURE_CLASSES, key=lambda k: combined[k])
    model_kind = max(CAPTURE_CLASSES, key=lambda k: base[k])
    return Decision(
        kind=kind,
        confidence=round(combined[kind], 4),
        scores={k: round(v, 4) for k, v in combined.items()},
        hints=applied,
        decided_by_hints=kind != model_kind,
    )


@handles("capture_kind")
async def take_capture_kind(
    db: Any, job: Job, envelope: ResultEnvelope, _files: dict[str, StoredFile]
) -> None:
    payload = cast(CaptureKindPayload, envelope.payload)
    if job.photo_id is None:
        return
    photo = await db.get(Photo, job.photo_id, with_for_update=True)
    if photo is None:
        return
    rules = active().capture_kind
    model_scores = {str(k): float(v) for k, v in payload.scores.items()}
    decision = decide(model_scores, facts(dict(photo.exif), dict(photo.geo)), rules)
    photo.capture_kind_scores = {
        "modell": model_scores,
        "kombiniert": decision.scores,
        "hinweise": decision.hints,
        "prompt_set": payload.prompt_set,
    } | ({"motiv": dict(payload.subjects)} if payload.subjects else {})
    if photo.capture_kind_source is Provenance.REVIEW:
        return
    photo.capture_kind = CaptureKind(decision.kind)
    photo.capture_kind_confidence = decision.confidence
    photo.capture_kind_source = (
        Provenance.METADATA if decision.decided_by_hints else Provenance.MODEL
    )
    findings = [f for f in photo.quality_findings if f.get("code") != UNCERTAIN]
    if decision.confidence < rules.min_confidence:
        findings.append(
            {
                "code": UNCERTAIN,
                "wahrscheinlichkeit": decision.confidence,
                "schwelle": rules.min_confidence,
            }
        )
    photo.quality_findings = findings
    photo.status = PhotoStatus.PROCESSING
    await chain.start(
        db,
        photo,
        decision.kind,
        generation=chain.AUTOMATIC_GENERATION,
        parent_id=job.id,
        created_by=job.created_by,
    )
