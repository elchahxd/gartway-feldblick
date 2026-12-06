"""Kurze Bildbeschreibung durch ein Bild-Sprach-Modell, deutsch und englisch.

Die Anwendung legt die Beschreibung als Beleg „Bildbeschreibung durch Modell, ungeprüft“ ab.
In der ökologischen Beschreibung trägt sie nie allein ein Taxon oder eine Zahl.
"""

from __future__ import annotations

import asyncio

from feldblick_analyse.images import load_image
from feldblick_analyse.kinds import Context, Files, register
from feldblick_analyse.models.vlm import PROMPT_VERSION
from feldblick_protokoll import ImageDescriptionPayload
from feldblick_protokoll.loop import AnalysisError

MAX_TEXT = 1200


def trimmed(text: str) -> str:
    """Höchstens `MAX_TEXT` Zeichen, gekürzt am letzten vollständigen Satz."""
    text = " ".join(text.split())
    if len(text) <= MAX_TEXT:
        return text
    cut = text[:MAX_TEXT]
    end = cut.rfind(". ")
    return cut[: end + 1] if end > 0 else cut.rsplit(" ", 1)[0]


@register("image_description", ("qwen3-vl-2b-instruct",))
async def image_description(context: Context) -> tuple[ImageDescriptionPayload, Files]:
    path = context.inputs.get("bild")
    if path is None:
        raise AnalysisError("Bild fehlt", "eingabe", retryable=False)
    image = await asyncio.to_thread(load_image, path)
    model = context.store.get(context.model)
    texts: dict[str, str] = {}
    for step, language in enumerate(("de", "en")):
        context.control.raise_if_cancelled()
        text = trimmed(await asyncio.to_thread(model.describe, image, language))
        if not text:
            raise AnalysisError("Das Modell lieferte keine Beschreibung", "modell")
        texts[language] = text
        context.control.report((step + 1) / 2)
    payload = ImageDescriptionPayload(de=texts["de"], en=texts["en"], prompt_version=PROMPT_VERSION)
    return payload, {}
