"""Kontrast nach WCAG 2.2 für die Akzentfarbe der Instanz."""

from __future__ import annotations

import re
from dataclasses import dataclass

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
# Flächen der Oberfläche, auf denen der Akzent als Schrift und Linie erscheint.
SURFACES = {"flaeche": "#ffffff", "grund": "#f7f8f7"}
# Schriftfarben auf dem Akzent. Die Oberfläche nimmt die lesbarere der beiden.
ON_ACCENT = ("#ffffff", "#161a18")
MINIMUM = 4.5


def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(color: str) -> float:
    if not HEX.match(color):
        raise ValueError(f"Keine Farbe im Format #RRGGBB: {color}")
    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast(a: str, b: str) -> float:
    """Kontrastverhältnis zwischen 1 und 21."""
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


@dataclass(frozen=True)
class AccentCheck:
    color: str
    on_surface: float
    on_accent: float
    text_color: str

    @property
    def passes(self) -> bool:
        return self.on_surface >= MINIMUM and self.on_accent >= MINIMUM

    def as_json(self) -> dict[str, object]:
        return {
            "color": self.color,
            "on_surface": round(self.on_surface, 2),
            "on_accent": round(self.on_accent, 2),
            "text_color": self.text_color,
            "minimum": MINIMUM,
            "passes": self.passes,
        }


def check_accent(color: str) -> AccentCheck:
    """Der Akzent muss auf jeder Fläche und unter seiner Schrift 4,5 zu 1 erreichen."""
    color = color.lower()
    on_surface = min(contrast(color, surface) for surface in SURFACES.values())
    text_color = max(ON_ACCENT, key=lambda text: contrast(color, text))
    return AccentCheck(color, on_surface, contrast(color, text_color), text_color)
