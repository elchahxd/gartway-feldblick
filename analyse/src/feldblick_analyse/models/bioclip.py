"""Artbestimmung mit BioCLIP 2 (MIT) über open_clip, ohne Zugriff auf das Netz."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image

from feldblick_analyse.fortschritt import Fortschritt
from feldblick_analyse.preprocess import normalize, resize_shortest_center
from feldblick_analyse.runtime import Runtime

Tokenize = Callable[[Sequence[str]], torch.Tensor]


class OpenClipScorer:
    """Normierte Text- und Bildmerkmale eines CLIP-Modells im open_clip-Format."""

    def __init__(
        self,
        model: Any,
        tokenize: Tokenize,
        *,
        image_size: int,
        mean: Sequence[float],
        std: Sequence[float],
        resample: str,
        runtime: Runtime,
        name: str,
        revision: str,
    ) -> None:
        self.model = model.eval().to(runtime.device)
        self.tokenize = tokenize
        self.image_size = image_size
        self.mean = list(mean)
        self.std = list(std)
        self.resample = resample
        self.runtime = runtime
        self.name = name
        self.revision = revision
        self.logit_scale = float(model.logit_scale.detach().exp())

    @classmethod
    def from_dir(cls, path: Path, runtime: Runtime, name: str, revision: str) -> OpenClipScorer:
        import open_clip
        from safetensors.torch import load_file

        config = json.loads((path / "open_clip_config.json").read_text(encoding="utf-8"))
        model_cfg = config["model_cfg"]
        model = open_clip.CLIP(**model_cfg)
        model.load_state_dict(load_file(path / "open_clip_model.safetensors"), strict=True)
        context = int(model_cfg["text_cfg"].get("context_length", 77))
        tokenizer = open_clip.SimpleTokenizer(context_length=context)
        preprocess = config.get("preprocess_cfg", {})
        return cls(
            model,
            lambda texts: tokenizer(list(texts)),
            image_size=int(model_cfg["vision_cfg"]["image_size"]),
            mean=preprocess.get("mean", (0.48145466, 0.4578275, 0.40821073)),
            std=preprocess.get("std", (0.26862954, 0.26130258, 0.27577711)),
            resample=preprocess.get("interpolation", "bicubic"),
            runtime=runtime,
            name=name,
            revision=revision,
        )

    def text_features(self, texts: Sequence[str]) -> np.ndarray:
        chunks = []
        step = self.runtime.batch("text")
        fortschritt = Fortschritt("textmerkmale", self.name, len(texts))
        with torch.inference_mode(), self.runtime.autocast():
            for start in range(0, len(texts), step):
                tokens = self.tokenize(texts[start : start + step]).to(self.runtime.device)
                chunks.append(self.model.encode_text(tokens, normalize=True).float().cpu())
                fortschritt.weiter(start + step)
        result: np.ndarray = torch.cat(chunks).numpy()
        return result

    def image_features(self, images: Sequence[Image.Image]) -> np.ndarray:
        chunks = []
        step = self.runtime.batch("image")
        with torch.inference_mode(), self.runtime.autocast():
            for start in range(0, len(images), step):
                batch = [
                    resize_shortest_center(im, self.image_size, self.resample)
                    for im in images[start : start + step]
                ]
                pixels = normalize(batch, self.mean, self.std).to(self.runtime.device)
                chunks.append(self.model.encode_image(pixels, normalize=True).float().cpu())
        result: np.ndarray = torch.cat(chunks).numpy()
        return result
