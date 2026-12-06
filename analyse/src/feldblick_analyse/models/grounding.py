"""Objekterkennung mit Grounding DINO (Apache-2.0) als Vergleich zu OWLv2."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import torch
from PIL import Image

from feldblick_analyse.interfaces import Detection
from feldblick_analyse.models import quiet_transformers
from feldblick_analyse.runtime import Runtime

TEXT_THRESHOLD = 0.25


class GroundingDinoDetector:
    """Abfragen werden als ein Satz mit Punkten übergeben, wie Grounding DINO es erwartet."""

    def __init__(
        self, model: Any, processor: Any, *, runtime: Runtime, name: str, revision: str
    ) -> None:
        self.model = model.eval().to(runtime.device)
        self.processor = processor
        self.runtime = runtime
        self.name = name
        self.revision = revision

    @classmethod
    def from_dir(
        cls, path: Path, runtime: Runtime, name: str, revision: str
    ) -> GroundingDinoDetector:
        from transformers import AutoProcessor, GroundingDinoForObjectDetection

        quiet_transformers()
        model = GroundingDinoForObjectDetection.from_pretrained(
            path, dtype=torch.float32, local_files_only=True, use_safetensors=True
        )
        processor = AutoProcessor.from_pretrained(path, local_files_only=True)
        return cls(model, processor, runtime=runtime, name=name, revision=revision)

    def detect(
        self, image: Image.Image, queries: Sequence[str], threshold: float
    ) -> list[Detection]:
        if not queries:
            return []
        text = " ".join(q.strip().rstrip(".").lower() + "." for q in queries)
        inputs = self.processor(images=image.convert("RGB"), text=text, return_tensors="pt")
        inputs = {k: v.to(self.runtime.device) for k, v in inputs.items()}
        with torch.inference_mode(), self.runtime.autocast():
            output = self.model(**inputs)
        result = self.processor.post_process_grounded_object_detection(
            output,
            inputs["input_ids"],
            threshold=threshold,
            text_threshold=TEXT_THRESHOLD,
            target_sizes=[(image.height, image.width)],
        )[0]
        lowered = {q.strip().rstrip(".").lower(): q for q in queries}
        labels = result["text_labels"] if "text_labels" in result else result["labels"]
        detections = []
        for box, score, label in zip(
            result["boxes"].tolist(), result["scores"].tolist(), labels, strict=True
        ):
            name = lowered.get(str(label).strip(), str(label).strip())
            x0, y0, x1, y1 = (float(v) for v in box)
            x0, y0 = max(x0, 0.0), max(y0, 0.0)
            x1, y1 = min(x1, float(image.width)), min(y1, float(image.height))
            if name and x1 > x0 and y1 > y0:
                detections.append(Detection(name, float(score), (x0, y0, x1, y1)))
        return detections
