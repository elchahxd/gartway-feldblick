"""Eingabebilder laden: in Aufnahmerichtung, optional als Ausschnitt, verkleinert."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

from feldblick_protokoll.loop import AnalysisError
from feldblick_protokoll.payloads import Box

DEFAULT_MAX_SIDE = 1024


def load_image(
    path: Path, max_side: int = DEFAULT_MAX_SIDE, region: Box | None = None
) -> Image.Image:
    """Bild in Aufnahmerichtung. Ein Ausschnitt gilt in Pixeln des gedrehten Bildes.

    Ohne Ausschnitt dekodiert JPEG nur in der nötigen Auflösung."""
    try:
        with Image.open(path) as image:
            if image.format == "JPEG" and region is None:
                image.draft("RGB", (max_side, max_side))
            image.load()
            oriented = ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError):
        raise AnalysisError("Bild nicht lesbar", "eingabe", retryable=False) from None
    if region is not None:
        x1, y1 = min(region.x1, oriented.width), min(region.y1, oriented.height)
        if x1 - region.x0 < 8 or y1 - region.y0 < 8:
            raise AnalysisError("Ausschnitt liegt außerhalb des Bildes", "eingabe", retryable=False)
        oriented = oriented.crop((int(region.x0), int(region.y0), int(x1), int(y1)))
    oriented.thumbnail((max_side, max_side), Image.Resampling.BICUBIC)
    return oriented
