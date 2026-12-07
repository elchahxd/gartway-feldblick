"""Übernahme der Objekterkennung und Zählung mit Unsicherheit.

Die Erkennungen eines Auftrags werden als Markierungen gespeichert. Je Gruppe des
Objektsatzes entsteht eine Zählung mit Erwartungswert und Intervall aus der
Poisson-Binomial-Verteilung der Wahrscheinlichkeiten. Die Anzeigeschwelle ändert die
Zählung nicht. Sie bestimmt nur, welche Markierungen die Oberfläche zeigt, und die
Zahl darüber steht als eigene Angabe neben dem Erwartungswert.

Ohne Kalibrierung im Modellregister gilt der Modellwert als Wahrscheinlichkeit, und
die Zählung ist als nicht kalibriert gekennzeichnet.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

from sqlalchemy import ColumnElement, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis import counting, objects
from feldblick.db.models import (
    CountResult,
    Detection,
    DetectionKind,
    Job,
    ModelRegistry,
    Provenance,
    ResultStatus,
)
from feldblick.jobs.results import StoredFile, handles
from feldblick_protokoll import DetectionPayload, ResultEnvelope

TASK = "detection"


@dataclass(frozen=True)
class ScoreCalibration:
    a: float = 1.0
    b: float = 0.0
    version: int | None = None

    @property
    def calibrated(self) -> bool:
        return self.version is not None

    def probability(self, score: float) -> float:
        if not self.calibrated:
            return score
        return counting.platt(score, self.a, self.b)


async def calibration_for(db: AsyncSession, model: str, task: str = TASK) -> ScoreCalibration:
    entry = await db.scalar(
        select(ModelRegistry).where(
            ModelRegistry.task == task, ModelRegistry.name == model, ModelRegistry.active
        )
    )
    if entry is None or "platt" not in entry.config:
        return ScoreCalibration()
    platt = dict(entry.config["platt"])
    return ScoreCalibration(float(platt["a"]), float(platt["b"]), entry.config_version)


@handles("detection")
async def take_detection(
    db: AsyncSession, job: Job, envelope: ResultEnvelope, _files: dict[str, StoredFile]
) -> None:
    payload = cast(DetectionPayload, envelope.payload)
    if job.photo_id is None:
        return
    name = payload.object_set or str(job.params.get("object_set") or "")
    known = objects.active().sets.get(name)
    groups: dict[str, str] = dict(job.params.get("groups") or {})
    group_names = sorted(known.groups) if known else sorted(set(groups.values()) or {"objekt"})
    kind = DetectionKind(known.kind) if known else DetectionKind.OBJECT
    threshold = (
        known.display_threshold if known else float(job.params.get("display_threshold", 0.3))
    )
    # Die Kalibrierung gilt für Abfragen mit Text. Werte einer Bildabfrage nach Beispielen
    # bleiben Modellwerte und sind als nicht kalibriert gekennzeichnet.
    calibration = (
        ScoreCalibration()
        if name.startswith(objects.TEMPLATE_PREFIX)
        else await calibration_for(db, envelope.model.name)
    )
    by_group: dict[str, list[float]] = {g: [] for g in group_names}
    for item in payload.detections:
        group = groups.get(item.label, item.label)
        probability = calibration.probability(item.score)
        by_group.setdefault(group, []).append(probability)
        db.add(
            Detection(
                photo_id=job.photo_id,
                job_id=job.id,
                kind=kind,
                label=item.label,
                object_set=name or None,
                group_name=group,
                score=item.score,
                probability=round(probability, 6),
                bbox=[item.box.x0, item.box.y0, item.box.x1, item.box.y1],
                origin=Provenance.MODEL,
                model=envelope.model.name,
                model_revision=envelope.model.revision,
            )
        )
    if name == objects.PRIVACY_SET:
        # Personen und Kennzeichen werden nur für öffentliche Ansichten gesucht, nicht gezählt.
        await db.flush()
        return
    await db.execute(
        update(CountResult)
        .where(
            CountResult.photo_id == job.photo_id,
            CountResult.object_set == name,
            CountResult.current,
        )
        .values(current=False)
    )
    params: dict[str, Any] = {
        k: v for k, v in envelope.params.items() if k not in ("classes", "groups")
    } | {
        "kacheln": payload.tiles,
        "zusammengefuehrt": payload.merged,
        "bildgroesse": list(payload.image_size) if payload.image_size else None,
        "kalibrierung": calibration.version,
    }
    for group, probabilities in sorted(by_group.items()):
        result = counting.estimate(probabilities)
        db.add(
            CountResult(
                photo_id=job.photo_id,
                job_id=job.id,
                object_set=name,
                group_name=group,
                kind=kind,
                model=envelope.model.name,
                model_revision=envelope.model.revision,
                params=params,
                seed=envelope.seed,
                code_version=envelope.code_version,
                detections=len(probabilities),
                expected=round(result.expected, 4),
                lower=result.lower,
                upper=result.upper,
                level=result.level,
                method=result.method,
                display_threshold=threshold,
                above_threshold=sum(1 for p in probabilities if p >= threshold),
                calibrated=calibration.calibrated,
            )
        )
    await db.flush()


def in_current_analysis() -> ColumnElement[bool]:
    """Bedingung für Markierungen, die zum aktuellen Stand ihres Fotos gehören.

    Dazu zählen Markierungen aus dem Auftrag der aktuellen Zählung ihres Objektsatzes, von
    Fachleuten ergänzte und ohne Auftrag angelegte. Markierungen ersetzter Analysen und
    Erkennungen ohne Zählung, etwa von Personen für die Leseansicht, gehören nicht dazu.
    Fotoansicht, Karte und Export verwenden dieselbe Bedingung.
    """
    current = (
        select(CountResult.id)
        .where(
            CountResult.photo_id == Detection.photo_id,
            CountResult.object_set == Detection.object_set,
            CountResult.job_id == Detection.job_id,
            CountResult.current,
        )
        .exists()
    )
    return or_(Detection.origin == Provenance.REVIEW, Detection.job_id.is_(None), current)


def corrected(rows: list[Detection]) -> dict[str, Any] | None:
    """Korrigierte Zählung aus Markierungen eines Auftrags und ergänzten Markierungen.

    Bestätigte und ergänzte zählen sicher, verworfene nicht, ungeprüfte mit ihrer
    Wahrscheinlichkeit. Ohne Korrektur liefert die Funktion None."""
    confirmed = sum(
        1 for d in rows if d.origin is Provenance.MODEL and d.status is ResultStatus.CONFIRMED
    )
    moved = sum(
        1 for d in rows if d.origin is Provenance.MODEL and d.status is ResultStatus.CORRECTED
    )
    rejected = sum(1 for d in rows if d.status is ResultStatus.REJECTED)
    added = sum(
        1 for d in rows if d.origin is Provenance.REVIEW and d.status is not ResultStatus.REJECTED
    )
    if not (confirmed or moved or rejected or added):
        return None
    open_ = [
        float(d.probability if d.probability is not None else d.score or 0.0)
        for d in rows
        if d.origin is Provenance.MODEL and d.status is ResultStatus.PROPOSED
    ]
    estimate = counting.estimate(open_, fixed=confirmed + moved + added)
    return estimate.as_dict() | {
        "confirmed": confirmed + moved,
        "rejected": rejected,
        "added": added,
        "open": len(open_),
    }
