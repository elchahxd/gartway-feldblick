"""Lebensraumvorschlag per Zero-Shot mit SigLIP 2.

Die Beschreibungen je Lebensraumtyp kommen mit dem Auftrag. Die Anwendung stellt
den Vorschlag neben die Landbedeckung am Ort und zeigt Widersprüche an.
"""

from __future__ import annotations

import asyncio
from typing import Any

from feldblick_analyse.images import load_image
from feldblick_analyse.kinds import Context, Files, register
from feldblick_protokoll import HABITATS, HabitatPayload
from feldblick_protokoll.loop import AnalysisError


def prompts_from(params: dict[str, Any]) -> dict[str, list[str]]:
    raw = params.get("prompts")
    if not isinstance(raw, dict) or set(raw) != set(HABITATS):
        raise AnalysisError("Beschreibungen der Lebensräume fehlen", "eingabe", retryable=False)
    prompts: dict[str, list[str]] = {}
    for name in HABITATS:
        texts = raw[name]
        if not isinstance(texts, list) or not texts or not all(isinstance(t, str) for t in texts):
            raise AnalysisError(f"Beschreibungen für {name} ungültig", "eingabe", retryable=False)
        prompts[name] = texts
    return prompts


def distribution(scores: dict[str, float]) -> dict[str, float]:
    total = sum(max(scores[k], 0.0) for k in HABITATS) or 1.0
    values = {k: round(max(scores[k], 0.0) / total, 6) for k in HABITATS}
    top = max(HABITATS, key=lambda k: values[k])
    values[top] = round(values[top] + 1.0 - sum(values.values()), 6)
    return values


@register("habitat", ("siglip2-base-patch16-224",))
async def habitat(context: Context) -> tuple[HabitatPayload, Files]:
    prompts = prompts_from(dict(context.job.params))
    path = context.inputs.get("bild")
    if path is None:
        raise AnalysisError("Bild fehlt", "eingabe", retryable=False)
    image = await asyncio.to_thread(load_image, path)
    model = context.store.get(context.model)
    scores = await asyncio.to_thread(model.classify, image, prompts)
    payload = HabitatPayload(
        scores=distribution(scores),
        prompt_set=str(context.job.params.get("prompt_set", "ohne_angabe"))[:80],
    )
    return payload, {}
