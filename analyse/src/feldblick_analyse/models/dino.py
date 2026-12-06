"""Dichte Merkmale mit DINOv3 oder DINOv2 über dieselbe Schnittstelle wie vividRGB."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image

from feldblick_analyse.models import quiet_transformers
from feldblick_analyse.runtime import Runtime


class DinoEncoder:
    """Rohe Ausschnitt-Token ohne Größenänderung, RGB/255 mit Mittelwert und Streuung."""

    interpolation_backend = "torch"

    def __init__(
        self,
        model: Any,
        *,
        mean: Sequence[float],
        std: Sequence[float],
        runtime: Runtime,
        name: str,
        revision: str,
    ) -> None:
        self.model = model.eval().to(runtime.device)
        self.runtime = runtime
        self.name = name
        self.revision = revision
        self.patch_size = int(model.config.patch_size)
        self.registers = int(getattr(model.config, "num_register_tokens", 0) or 0)
        self.mean = torch.tensor(list(mean), device=runtime.device)[None, :, None, None]
        self.std = torch.tensor(list(std), device=runtime.device)[None, :, None, None]
        self.metadata = {
            "model": name,
            "revision": revision,
            "device": runtime.device,
            "patch_size": self.patch_size,
            "precision": runtime.precision,
        }

    @classmethod
    def from_dir(cls, path: Path, runtime: Runtime, name: str, revision: str) -> DinoEncoder:
        from transformers import AutoModel

        quiet_transformers()
        model = AutoModel.from_pretrained(
            path,
            dtype=torch.float32,
            local_files_only=True,
            use_safetensors=True,
            attn_implementation="sdpa",
        )
        config = json.loads((path / "preprocessor_config.json").read_text(encoding="utf-8"))
        return cls(
            model,
            mean=config["image_mean"],
            std=config["image_std"],
            runtime=runtime,
            name=name,
            revision=revision,
        )

    def synchronize(self) -> None:
        if self.runtime.is_cuda:
            torch.cuda.synchronize(self.runtime.device)

    def encode(self, images: Sequence[Image.Image]) -> np.ndarray:
        arrays = [np.asarray(im.convert("RGB")) for im in images]
        if not arrays or len({a.shape for a in arrays}) != 1:
            raise ValueError("Ein Stapel braucht gleich große RGB-Bilder")
        stacked = np.stack(arrays)
        height, width = stacked.shape[1:3]
        if height % self.patch_size or width % self.patch_size:
            raise ValueError(f"Bildgrößen müssen Vielfache von {self.patch_size} sein")
        pixels = torch.from_numpy(stacked.copy()).permute(0, 3, 1, 2).to(self.runtime.device)
        pixels = (pixels.float() / 255 - self.mean) / self.std
        with torch.inference_mode(), self.runtime.autocast():
            tokens = self.model(pixel_values=pixels).last_hidden_state
        tokens = tokens[:, 1 + self.registers :]
        grid = tokens.reshape(len(images), height // self.patch_size, width // self.patch_size, -1)
        result: np.ndarray = grid.half().cpu().numpy()
        return result
