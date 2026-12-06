"""Kurze Bildbeschreibung mit dem offenen Bild-Sprach-Modell Qwen3-VL (Apache-2.0).

Das Modell beschreibt Aufbau, sichtbare Strukturen und Blühaspekt eines Fotos in wenigen
Sätzen, je Sprache mit eigener Anweisung. Die Anweisung verbietet Artnamen und Zahlen, weil
die Anwendung beides nur aus geprüften Analysen übernimmt. Gerechnet wird ohne Zufall
(greedy), dieselbe Eingabe ergibt mit demselben Modell dieselbe Beschreibung.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import torch
from PIL import Image

from feldblick_analyse.models import quiet_transformers
from feldblick_analyse.runtime import Runtime

PROMPT_VERSION = "beschreibung-1"
PROMPTS = {
    "de": (
        "Beschreibe dieses Foto einer Vegetationsaufnahme in höchstens drei sachlichen Sätzen "
        "auf Deutsch. Nenne den Aufbau des Bestands, sichtbare Strukturen wie offenen Boden, "
        "Streu, Steine oder Gehölze und die Farben der Blüten. Nenne keine Pflanzenarten, "
        "keine Gattungen und keine Zahlen."
    ),
    "en": (
        "Describe this photo of vegetation in at most three factual sentences in English. "
        "Name the structure of the stand, visible features such as bare soil, litter, stones "
        "or woody plants and the colours of the flowers. Do not name plant species or genera "
        "and do not give numbers."
    ),
}
MAX_SIDE = 896
MAX_NEW_TOKENS = 160


def shrink(image: Image.Image, max_side: int = MAX_SIDE) -> Image.Image:
    """Verkleinert auf höchstens `max_side` Pixel an der längeren Seite, das begrenzt die
    Zahl der Bildtoken und damit Speicher und Laufzeit."""
    if max(image.size) <= max_side:
        return image
    copy = image.copy()
    copy.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return copy


class VisionLanguageDescriber:
    """Beschreibt ein Foto je Sprache in wenigen Sätzen."""

    def __init__(
        self,
        model: Any,
        processor: Any,
        *,
        runtime: Runtime,
        name: str,
        revision: str,
        max_new_tokens: int = MAX_NEW_TOKENS,
    ) -> None:
        self.model = model.eval().to(runtime.device)
        self.processor = processor
        self.runtime = runtime
        self.name = name
        self.revision = revision
        self.max_new_tokens = max_new_tokens

    @classmethod
    def from_dir(
        cls, path: Path, runtime: Runtime, name: str, revision: str
    ) -> VisionLanguageDescriber:
        from transformers import AutoModelForImageTextToText, AutoProcessor

        quiet_transformers()
        dtype = runtime.dtype if runtime.is_cuda else torch.float32
        model = AutoModelForImageTextToText.from_pretrained(
            path, dtype=dtype, local_files_only=True, use_safetensors=True
        )
        processor = AutoProcessor.from_pretrained(path, local_files_only=True)
        return cls(model, processor, runtime=runtime, name=name, revision=revision)

    def describe(self, image: Image.Image, language: str) -> str:
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": shrink(image)},
                    {"type": "text", "text": PROMPTS[language]},
                ],
            }
        ]
        inputs = self.processor.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_dict=True,
            return_tensors="pt",
        ).to(self.runtime.device)
        with torch.inference_mode():
            output = self.model.generate(
                **inputs, max_new_tokens=self.max_new_tokens, do_sample=False
            )
        new_tokens = output[:, inputs["input_ids"].shape[1] :]
        text = self.processor.batch_decode(new_tokens, skip_special_tokens=True)[0]
        return " ".join(str(text).split())
