"""Bildzuordnung per Zero-Shot mit SigLIP 2 (Apache-2.0).

Auf Wunsch eines Auftrags dient das Modell auch als allgemeine Vergleichsgröße der Artbestimmung.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image

from feldblick_analyse.fortschritt import Fortschritt
from feldblick_analyse.models import pooled, quiet_transformers
from feldblick_analyse.preprocess import normalize, resize_exact
from feldblick_analyse.runtime import Runtime

Tokenize = Callable[[Sequence[str]], dict[str, torch.Tensor]]


class SiglipClassifier:
    """Wahrscheinlichkeiten je Klasse aus mittleren Textmerkmalen der Beschreibungen."""

    def __init__(
        self,
        model: Any,
        tokenize: Tokenize,
        *,
        image_size: int,
        mean: Sequence[float],
        std: Sequence[float],
        runtime: Runtime,
        name: str,
        revision: str,
    ) -> None:
        self.model = model.eval().to(runtime.device)
        self.tokenize = tokenize
        self.image_size = image_size
        self.mean = list(mean)
        self.std = list(std)
        self.runtime = runtime
        self.name = name
        self.revision = revision
        self._text_cache: dict[tuple[str, ...], torch.Tensor] = {}
        self.logit_scale = float(self.model.logit_scale.detach().exp())

    @classmethod
    def from_dir(cls, path: Path, runtime: Runtime, name: str, revision: str) -> SiglipClassifier:
        from transformers import AutoModel, AutoTokenizer

        quiet_transformers()
        model = AutoModel.from_pretrained(
            path, dtype=torch.float32, local_files_only=True, use_safetensors=True
        )
        tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        config = json.loads((path / "preprocessor_config.json").read_text(encoding="utf-8"))

        def tokenize(texts: Sequence[str]) -> dict[str, torch.Tensor]:
            # SigLIP wurde mit auf 64 Token aufgefüllten Texten trainiert.
            encoded = tokenizer(
                [t.lower() for t in texts],
                padding="max_length",
                max_length=64,
                truncation=True,
                return_tensors="pt",
            )
            return {"input_ids": encoded["input_ids"]}

        return cls(
            model,
            tokenize,
            image_size=int(config["size"]["height"]),
            mean=config["image_mean"],
            std=config["image_std"],
            runtime=runtime,
            name=name,
            revision=revision,
        )

    def _texts(self, texts: Sequence[str]) -> torch.Tensor:
        key = tuple(texts)
        if key not in self._text_cache:
            features = []
            step = self.runtime.batch("text")
            with torch.inference_mode(), self.runtime.autocast():
                for start in range(0, len(texts), step):
                    tokens = self.tokenize(texts[start : start + step])
                    tokens = {k: v.to(self.runtime.device) for k, v in tokens.items()}
                    features.append(pooled(self.model.get_text_features(**tokens)).float())
            stacked = torch.cat(features)
            self._text_cache[key] = stacked / stacked.norm(dim=-1, keepdim=True)
        return self._text_cache[key]

    def text_features(self, texts: Sequence[str]) -> np.ndarray:
        """Normierte Textmerkmale (N, D) ohne Zwischenspeicher, für lange Kandidatenlisten."""
        chunks = []
        step = self.runtime.batch("text")
        fortschritt = Fortschritt("textmerkmale", self.name, len(texts))
        with torch.inference_mode(), self.runtime.autocast():
            for start in range(0, len(texts), step):
                tokens = self.tokenize(texts[start : start + step])
                tokens = {k: v.to(self.runtime.device) for k, v in tokens.items()}
                features = pooled(self.model.get_text_features(**tokens)).float()
                chunks.append((features / features.norm(dim=-1, keepdim=True)).cpu())
                fortschritt.weiter(start + step)
        result: np.ndarray = torch.cat(chunks).numpy()
        return result

    def image_features(self, images: Sequence[Image.Image]) -> np.ndarray:
        """Normierte Bildmerkmale (B, D)."""
        pixels = normalize(
            [resize_exact(im, self.image_size) for im in images], self.mean, self.std
        )
        with torch.inference_mode(), self.runtime.autocast():
            output = self.model.get_image_features(pixel_values=pixels.to(self.runtime.device))
        features = pooled(output).float()
        result: np.ndarray = (features / features.norm(dim=-1, keepdim=True)).cpu().numpy()
        return result

    def classify(self, image: Image.Image, prompts: dict[str, list[str]]) -> dict[str, float]:
        classes = list(prompts)
        flat = [text for name in classes for text in prompts[name]]
        text = self._texts(flat)
        means = []
        offset = 0
        for name in classes:
            count = len(prompts[name])
            mean = text[offset : offset + count].mean(dim=0)
            means.append(mean / mean.norm())
            offset += count
        class_features = torch.stack(means)
        pixels = normalize([resize_exact(image, self.image_size)], self.mean, self.std)
        with torch.inference_mode(), self.runtime.autocast():
            output = self.model.get_image_features(pixel_values=pixels.to(self.runtime.device))
        features = pooled(output).float()
        features = features / features.norm(dim=-1, keepdim=True)
        logits = (features @ class_features.T)[0] * self.logit_scale
        probabilities = torch.softmax(logits, dim=0).cpu().numpy().astype(np.float64)
        return {name: float(p) for name, p in zip(classes, probabilities, strict=True)}
