"""Bildvorbereitung ohne Abhängigkeit von Prozessorklassen."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import torch
from PIL import Image

RESAMPLE = {
    "bilinear": Image.Resampling.BILINEAR,
    "bicubic": Image.Resampling.BICUBIC,
}


def normalize(
    images: Sequence[Image.Image], mean: Sequence[float], std: Sequence[float]
) -> torch.Tensor:
    """RGB-Bilder gleicher Größe als normierter Tensor (B, 3, H, W)."""
    array = np.stack([np.asarray(im.convert("RGB"), dtype=np.float32) / 255 for im in images])
    tensor = torch.from_numpy(array).permute(0, 3, 1, 2)
    m = torch.tensor(mean, dtype=torch.float32)[None, :, None, None]
    s = torch.tensor(std, dtype=torch.float32)[None, :, None, None]
    return (tensor - m) / s


def resize_exact(image: Image.Image, size: int, resample: str = "bilinear") -> Image.Image:
    return image.convert("RGB").resize((size, size), RESAMPLE[resample])


def resize_shortest_center(image: Image.Image, size: int, resample: str = "bicubic") -> Image.Image:
    """Kürzere Seite auf `size`, dann mittiger Ausschnitt (CLIP-Vorbereitung)."""
    image = image.convert("RGB")
    scale = size / min(image.size)
    width, height = max(round(image.width * scale), size), max(round(image.height * scale), size)
    image = image.resize((width, height), RESAMPLE[resample])
    left, top = (width - size) // 2, (height - size) // 2
    return image.crop((left, top, left + size, top + size))


def pad_square(image: Image.Image, fill: tuple[int, int, int] = (128, 128, 128)) -> Image.Image:
    """Ergänzt rechts und unten zu einem Quadrat. Koordinaten oben links bleiben gleich."""
    image = image.convert("RGB")
    side = max(image.size)
    canvas = Image.new("RGB", (side, side), fill)
    canvas.paste(image, (0, 0))
    return canvas
