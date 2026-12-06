"""Bildzuordnung per Zero-Shot mit SigLIP 2.

Die Beschreibungen je Klasse kommen mit dem Auftrag aus `config/analysewege.yaml`
der Anwendung. So stehen sie im Ergebnis und lassen sich nachvollziehen. Hinweise
aus den Metadaten verrechnet die Anwendung, der Worker liefert nur die Modellwerte.
Nennt der Auftrag Beschreibungen von Motiven (`subject_prompts`), ordnet dasselbe
Modell das Foto zusätzlich einem Motiv zu, etwa Pflanze, Bestäuber, Pilz oder Moos.
"""

from __future__ import annotations

import asyncio
from typing import Any

from feldblick_analyse.images import load_image
from feldblick_analyse.kinds import Context, Files, register
from feldblick_protokoll import CaptureKindPayload
from feldblick_protokoll.loop import AnalysisError

CLASSES = ("CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL")


def prompts_from(params: dict[str, Any]) -> dict[str, list[str]]:
    raw = params.get("prompts")
    if not isinstance(raw, dict) or set(raw) != set(CLASSES):
        raise AnalysisError("Beschreibungen der Klassen fehlen", "eingabe", retryable=False)
    prompts: dict[str, list[str]] = {}
    for klass in CLASSES:
        texts = raw[klass]
        if not isinstance(texts, list) or not texts or not all(isinstance(t, str) for t in texts):
            raise AnalysisError(f"Beschreibungen für {klass} ungültig", "eingabe", retryable=False)
        prompts[klass] = texts
    return prompts


def subject_prompts_from(params: dict[str, Any]) -> dict[str, list[str]] | None:
    raw = params.get("subject_prompts")
    if raw is None:
        return None
    valid = isinstance(raw, dict) and len(raw) >= 2
    if valid:
        valid = all(
            isinstance(t, list) and t and all(isinstance(x, str) for x in t) for t in raw.values()
        )
    if not valid:
        raise AnalysisError("Beschreibungen der Motive ungültig", "eingabe", retryable=False)
    return {str(k): list(v) for k, v in raw.items()}


def distribution(scores: dict[str, float], classes: tuple[str, ...] = CLASSES) -> dict[str, float]:
    """Auf sechs Stellen gerundete Verteilung, deren Summe genau eins ergibt."""
    total = sum(max(scores[k], 0.0) for k in classes) or 1.0
    values = {k: round(max(scores[k], 0.0) / total, 6) for k in classes}
    top = max(classes, key=lambda k: values[k])
    values[top] = round(values[top] + 1.0 - sum(values.values()), 6)
    return values


@register("capture_kind", ("siglip2-base-patch16-224",))
async def capture_kind(context: Context) -> tuple[CaptureKindPayload, Files]:
    prompts = prompts_from(dict(context.job.params))
    subject_prompts = subject_prompts_from(dict(context.job.params))
    path = context.inputs.get("bild")
    if path is None:
        raise AnalysisError("Bild fehlt", "eingabe", retryable=False)
    image = await asyncio.to_thread(load_image, path)
    model = context.store.get(context.model)
    scores = await asyncio.to_thread(model.classify, image, prompts)
    subjects = None
    if subject_prompts:
        found = await asyncio.to_thread(model.classify, image, subject_prompts)
        subjects = distribution(found, tuple(subject_prompts))
    payload = CaptureKindPayload(
        scores=distribution(scores),
        prompt_set=str(context.job.params.get("prompt_set", "ohne_angabe"))[:80],
        subjects=subjects,
    )
    return payload, {}
