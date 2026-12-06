"""Vorschaubilder, Kachelpyramide und Wahrnehmungs-Hash."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

SIZES = {"klein": 320, "mittel": 1280, "gross": 2560}
TILE_SIZE = 510
TILE_OVERLAP = 1
PYRAMID_FROM = 4096


def oriented_rgb(image: Image.Image) -> Image.Image:
    """Wendet die EXIF-Ausrichtung an und liefert RGB."""
    transposed = ImageOps.exif_transpose(image)
    result = transposed if transposed is not None else image
    return result.convert("RGB")


def write_previews(image: Image.Image, target: Path) -> dict[str, list[int]]:
    """WebP-Vorschaubilder in drei Größen. Kleine Bilder werden nicht vergrößert."""
    target.mkdir(parents=True, exist_ok=True)
    sizes: dict[str, list[int]] = {}
    for name, edge in SIZES.items():
        copy = image.copy()
        copy.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        copy.save(target / f"{name}.webp", "WEBP", quality=82, method=4)
        sizes[name] = [copy.width, copy.height]
    return sizes


def dzi_levels(width: int, height: int) -> int:
    return math.ceil(math.log2(max(width, height))) + 1


def write_pyramid(image: Image.Image, target: Path, *, lossless: bool = False) -> dict[str, Any]:
    """Kachelpyramide im Deep-Zoom-Format mit WebP-Kacheln.

    Verlustfrei für Karten mit festen Farben wie Clusterkarten."""
    options: dict[str, Any] = {"lossless": True} if lossless else {"quality": 80}
    levels = dzi_levels(image.width, image.height)
    current = image
    for level in range(levels - 1, -1, -1):
        folder = target / str(level)
        folder.mkdir(parents=True, exist_ok=True)
        cols = math.ceil(current.width / TILE_SIZE)
        rows = math.ceil(current.height / TILE_SIZE)
        for col in range(cols):
            for row in range(rows):
                x0 = max(col * TILE_SIZE - TILE_OVERLAP, 0)
                y0 = max(row * TILE_SIZE - TILE_OVERLAP, 0)
                x1 = min((col + 1) * TILE_SIZE + TILE_OVERLAP, current.width)
                y1 = min((row + 1) * TILE_SIZE + TILE_OVERLAP, current.height)
                current.crop((x0, y0, x1, y1)).save(
                    folder / f"{col}_{row}.webp", "WEBP", method=3, **options
                )
        if level > 0:
            size = (max(1, math.ceil(current.width / 2)), max(1, math.ceil(current.height / 2)))
            resample = Image.Resampling.NEAREST if lossless else Image.Resampling.LANCZOS
            current = current.resize(size, resample)
    descriptor = {
        "Image": {
            "xmlns": "http://schemas.microsoft.com/deepzoom/2008",
            "Format": "webp",
            "Overlap": str(TILE_OVERLAP),
            "TileSize": str(TILE_SIZE),
            "Size": {"Width": str(image.width), "Height": str(image.height)},
        }
    }
    (target / "pyramide.json").write_text(json.dumps(descriptor), encoding="utf-8")
    return descriptor


def _dct_matrix(n: int) -> np.ndarray:
    k = np.arange(n)[:, None]
    i = np.arange(n)[None, :]
    matrix = np.cos(np.pi * (2 * i + 1) * k / (2 * n)) * math.sqrt(2 / n)
    matrix[0] /= math.sqrt(2)
    return matrix


_DCT32 = _dct_matrix(32)


def perceptual_hash(image: Image.Image) -> str:
    """64-Bit-pHash als 16 Hexzeichen (DCT über 32 mal 32 Graustufen)."""
    small = image.convert("L").resize((32, 32), Image.Resampling.LANCZOS)
    pixels = np.asarray(small, dtype=np.float64)
    coefficients = _DCT32 @ pixels @ _DCT32.T
    block = coefficients[:8, :8].flatten()
    median = np.median(block[1:])
    bits = block > median
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return f"{value:016x}"


def hamming(first: str, second: str) -> int:
    return (int(first, 16) ^ int(second, 16)).bit_count()
