"""Objekterkennung mit offenem Vokabular über OWLv2 (Apache-2.0)."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image

from feldblick_analyse.interfaces import Detection
from feldblick_analyse.models import quiet_transformers
from feldblick_analyse.preprocess import normalize, pad_square, resize_exact
from feldblick_analyse.runtime import Runtime

Tokenize = Callable[[Sequence[str]], dict[str, torch.Tensor]]


class Owlv2Detector:
    """Ergänzt das Bild zum Quadrat, skaliert auf die Eingabegröße und rechnet zurück."""

    def __init__(
        self,
        model: Any,
        tokenize: Tokenize,
        *,
        mean: Sequence[float],
        std: Sequence[float],
        runtime: Runtime,
        name: str,
        revision: str,
    ) -> None:
        self.model = model.eval().to(runtime.device)
        self.tokenize = tokenize
        self.image_size = int(model.config.vision_config.image_size)
        self.mean = list(mean)
        self.std = list(std)
        self.runtime = runtime
        self.name = name
        self.revision = revision

    @classmethod
    def from_dir(cls, path: Path, runtime: Runtime, name: str, revision: str) -> Owlv2Detector:
        from transformers import AutoTokenizer, Owlv2ForObjectDetection

        quiet_transformers()
        model = Owlv2ForObjectDetection.from_pretrained(
            path, dtype=torch.float32, local_files_only=True, use_safetensors=True
        )
        tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        config = json.loads((path / "preprocessor_config.json").read_text(encoding="utf-8"))

        def tokenize(texts: Sequence[str]) -> dict[str, torch.Tensor]:
            encoded = tokenizer(
                list(texts),
                padding="max_length",
                max_length=16,
                truncation=True,
                return_tensors="pt",
            )
            return {"input_ids": encoded["input_ids"], "attention_mask": encoded["attention_mask"]}

        return cls(
            model,
            tokenize,
            mean=config["image_mean"],
            std=config["image_std"],
            runtime=runtime,
            name=name,
            revision=revision,
        )

    def _pixels(self, image: Image.Image) -> torch.Tensor:
        square = resize_exact(pad_square(image), self.image_size)
        return normalize([square], self.mean, self.std).to(self.runtime.device)

    def detect(
        self, image: Image.Image, queries: Sequence[str], threshold: float
    ) -> list[Detection]:
        if not queries:
            return []
        tokens = {k: v.to(self.runtime.device) for k, v in self.tokenize(queries).items()}
        with torch.inference_mode(), self.runtime.autocast():
            output = self.model(pixel_values=self._pixels(image), **tokens)
        return _detections(image, output.logits[0], output.pred_boxes[0], list(queries), threshold)

    def _features(self, image: Image.Image) -> tuple[torch.Tensor, torch.Tensor]:
        """Merkmale je Bildausschnitt (1, N, D) und vorhergesagte Rahmen (1, N, 4)."""
        feature_map = self.model.image_embedder(pixel_values=self._pixels(image))[0]
        batch, rows, columns, depth = feature_map.shape
        features = feature_map.reshape(batch, rows * columns, depth)
        return features, self.model.box_predictor(features, feature_map)

    def embed_examples(
        self, image: Image.Image, boxes: Sequence[tuple[float, float, float, float]]
    ) -> np.ndarray:
        """Je Beispielrahmen der Klassenvektor des vorhergesagten Rahmens mit der höchsten IoU.

        So arbeitet auch die Bildabfrage von OWL-ViT. Der Vektor beschreibt das Objekt so, wie
        das Modell es selbst eingerahmt hätte, und passt damit zum Klassenkopf."""
        if not boxes:
            return np.zeros((0, 0), dtype=np.float32)
        side = max(image.size)
        with torch.inference_mode(), self.runtime.autocast():
            features, predicted = self._features(image)
            class_embeds = self.model.class_predictor(features)[1]
        corners = _corners(predicted[0].float()) * side
        wanted = torch.tensor(boxes, dtype=torch.float32, device=corners.device)
        best = _iou(wanted, corners).argmax(dim=1)
        result: np.ndarray = class_embeds[0, best].float().cpu().numpy()
        return result

    def detect_examples(
        self, image: Image.Image, queries: np.ndarray, threshold: float
    ) -> list[Detection]:
        if len(queries) == 0:
            return []
        query = torch.from_numpy(np.asarray(queries, dtype=np.float32))[None].to(
            self.runtime.device
        )
        mask = torch.ones(query.shape[:2], dtype=torch.bool, device=self.runtime.device)
        with torch.inference_mode(), self.runtime.autocast():
            features, predicted = self._features(image)
            logits = self.model.class_predictor(features, query.to(features.dtype), mask)[0]
        labels = ["beispiel"] * len(queries)
        return _detections(image, logits[0], predicted[0], labels, threshold)


def _corners(boxes: torch.Tensor) -> torch.Tensor:
    """Rahmen von (cx, cy, w, h) nach (x0, y0, x1, y1)."""
    cx, cy, w, h = boxes.unbind(-1)
    return torch.stack((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), dim=-1)


def _iou(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    """IoU jedes Rahmens aus a mit jedem aus b, (len(a), len(b))."""
    upper_left = torch.maximum(a[:, None, :2], b[None, :, :2])
    lower_right = torch.minimum(a[:, None, 2:], b[None, :, 2:])
    inter = (lower_right - upper_left).clamp(min=0).prod(-1)
    area_a = (a[:, 2:] - a[:, :2]).clamp(min=0).prod(-1)
    area_b = (b[:, 2:] - b[:, :2]).clamp(min=0).prod(-1)
    return inter / (area_a[:, None] + area_b[None, :] - inter).clamp(min=1e-9)


def _detections(
    image: Image.Image,
    logits: torch.Tensor,
    boxes: torch.Tensor,
    labels: list[str],
    threshold: float,
) -> list[Detection]:
    """Rahmen über der Schwelle in Pixeln des Bildes, das Quadrat aus dem Auffüllen entfällt."""
    side = max(image.size)
    scores = torch.sigmoid(logits.float())
    best, label = scores.max(dim=-1)
    keep = best >= threshold
    result = []
    for score, index, (cx, cy, w, h) in zip(
        best[keep].tolist(), label[keep].tolist(), boxes.float()[keep].tolist(), strict=True
    ):
        x0 = max((cx - w / 2) * side, 0.0)
        y0 = max((cy - h / 2) * side, 0.0)
        x1 = min((cx + w / 2) * side, float(image.width))
        y1 = min((cy + h / 2) * side, float(image.height))
        if x1 > x0 and y1 > y0:
            result.append(Detection(labels[index], float(score), (x0, y0, x1, y1)))
    return result
