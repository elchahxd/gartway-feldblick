"""Baumkronen mit dem RetinaNet-Modell von DeepForest (MIT), geladen ohne das Paket deepforest.

Das Paket deepforest bringt GDAL und GEOS mit. Die Gewichte sind ein RetinaNet aus
torchvision mit ResNet-50 und FPN und lassen sich direkt laden.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image

from feldblick_analyse.interfaces import Detection
from feldblick_analyse.runtime import Runtime

SCORE_THRESHOLD = 0.1
NMS_THRESHOLD = 0.05


def build(min_size: int = 800, max_size: int = 1333) -> Any:
    from torchvision.models.detection import retinanet_resnet50_fpn

    model = retinanet_resnet50_fpn(
        weights=None, weights_backbone=None, num_classes=1, min_size=min_size, max_size=max_size
    )
    model.score_thresh = SCORE_THRESHOLD
    model.nms_thresh = NMS_THRESHOLD
    model.detections_per_img = 500
    return model


class RetinaNetCrownDetector:
    def __init__(self, model: Any, *, runtime: Runtime, name: str, revision: str) -> None:
        self.model = model.eval().to(runtime.device)
        self.runtime = runtime
        self.name = name
        self.revision = revision

    @classmethod
    def from_dir(
        cls, path: Path, runtime: Runtime, name: str, revision: str
    ) -> RetinaNetCrownDetector:
        from safetensors.torch import load_file

        model = build()
        state = load_file(path / "model.safetensors")
        state = {k.removeprefix("model."): v for k, v in state.items()}
        model.load_state_dict(state, strict=True)
        return cls(model, runtime=runtime, name=name, revision=revision)

    def detect(self, image: Image.Image) -> list[Detection]:
        array = np.asarray(image.convert("RGB"), dtype=np.float32) / 255
        tensor = torch.from_numpy(array).permute(2, 0, 1).to(self.runtime.device)
        with torch.inference_mode():
            output = self.model([tensor])[0]
        return [
            Detection("Krone", float(score), tuple(float(v) for v in box))  # type: ignore[arg-type]
            for box, score in zip(output["boxes"].tolist(), output["scores"].tolist(), strict=True)
        ]
