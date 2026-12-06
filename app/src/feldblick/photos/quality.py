"""Bildprüfung: Unschärfe, Belichtung und Auflösung.

Die Befunde sind Hinweise. Sie verändern weder Priorität noch Analysekette.
Gemessen wird auf einer verkleinerten Graustufenfassung, damit die Schwelle der
Unschärfe nicht von der Bildgröße abhängt.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

from feldblick.analysis.pathways import QualityRules


def laplace_variance(gray: np.ndarray) -> float:
    """Varianz des diskreten Laplace-Operators (4er-Nachbarschaft)."""
    if gray.shape[0] < 3 or gray.shape[1] < 3:
        return 0.0
    center = gray[1:-1, 1:-1]
    laplace = gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:] - 4.0 * center
    return float(laplace.var())


def grayscale(image: Image.Image, max_side: int) -> np.ndarray:
    small = image.convert("L")
    if max(small.size) > max_side:
        small = small.copy()
        small.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
    return np.asarray(small, dtype=np.float64)


def assess(image: Image.Image, rules: QualityRules) -> list[dict[str, Any]]:
    """Befunde in fester Reihenfolge: Unschärfe, Überbelichtung, Unterbelichtung, Auflösung."""
    findings: list[dict[str, Any]] = []
    gray = grayscale(image, rules.analysis_max_side_px)
    sharpness = laplace_variance(gray)
    if sharpness < rules.blur_laplace_min:
        findings.append(
            {"code": "unscharf", "wert": round(sharpness, 1), "schwelle": rules.blur_laplace_min}
        )
    bright = float((gray >= rules.bright_level).mean())
    if bright > rules.overexposed_share_max:
        findings.append(
            {
                "code": "ueberbelichtet",
                "anteil": round(bright, 3),
                "schwelle": rules.overexposed_share_max,
            }
        )
    dark = float((gray <= rules.dark_level).mean())
    if dark > rules.underexposed_share_max:
        findings.append(
            {
                "code": "unterbelichtet",
                "anteil": round(dark, 3),
                "schwelle": rules.underexposed_share_max,
            }
        )
    short = min(image.width, image.height)
    if short < rules.min_side_px:
        findings.append(
            {"code": "aufloesung_gering", "kurze_seite_px": short, "schwelle": rules.min_side_px}
        )
    return findings
