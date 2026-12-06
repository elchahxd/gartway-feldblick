"""Fachliche Einstellungen der Instanz.

Sie liegen in der Datenbank und werden in der Verwaltung gepflegt. Die
Startwerte kommen aus einer YAML-Datei (`config/instanz.example.yaml`).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from feldblick.colors import MINIMUM, check_accent
from feldblick.config import KNOWN_SERVICES

PhotoLicense = Literal["CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "intern"]

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
STORED = "gespeichert"


class Retention(BaseModel):
    """Aufbewahrungsfristen in Tagen. 0 bedeutet unbegrenzt."""

    model_config = ConfigDict(extra="forbid")

    photos_days: int = Field(default=0, ge=0, le=36500)
    logs_days: int = Field(default=90, ge=1, le=3650)
    sessions_days: int = Field(default=30, ge=1, le=365)
    external_cache_days: int = Field(default=180, ge=1, le=3650)
    exports_days: int = Field(default=30, ge=1, le=3650)


class ReviewThresholds(BaseModel):
    """Schwellen der Prüfliste."""

    model_config = ConfigDict(extra="forbid")

    max_set_size: int = Field(default=3, ge=1, le=50)
    min_probability: float = Field(default=0.6, gt=0, lt=1)
    rank_probability: float = Field(default=0.9, gt=0, lt=1)
    random_sample_rate: float = Field(default=0.05, ge=0, le=1)
    conformal_level: float = Field(default=0.9, gt=0.5, lt=1)
    four_eyes: bool = False


class SummarySettings(BaseModel):
    """Regeln der ökologischen Beschreibung."""

    model_config = ConfigDict(extra="forbid")

    unsupported: Literal["entfernen", "markieren"] = "entfernen"
    min_evidence: int = Field(default=2, ge=1, le=20)
    token_budget: int = Field(default=24_000, ge=2_000, le=500_000)


class InstanceSettings(BaseModel):
    """Fachliche Einstellungen. Jede Änderung steht im Audit."""

    model_config = ConfigDict(extra="forbid")

    instance_name: str = Field(default="Feldblick", min_length=1, max_length=60)
    logo_svg: str | None = None
    accent_color: str = "#2a4d80"
    banner_text: str | None = Field(default=None, max_length=200)
    # Fassung für die englische Oberfläche. Fehlt sie, erscheint dort banner_text.
    banner_text_en: str | None = Field(default=None, max_length=200)
    retention: Retention = Field(default_factory=Retention)
    review: ReviewThresholds = Field(default_factory=ReviewThresholds)
    summary: SummarySettings = Field(default_factory=SummarySettings)
    query_grid_degrees: float = Field(default=0.05, ge=0.01, le=1.0)
    prior_radius_km: float = Field(default=10.0, ge=1, le=100)
    prior_years: int = Field(default=25, ge=1, le=100)
    default_photo_license: PhotoLicense = "CC-BY-4.0"
    sensitive_grid_degrees: float = Field(default=0.1, ge=0.01, le=1.0)
    # Zur Laufzeit abgeschaltete Dienste und Offline-Betrieb, zusätzlich zu EXTERNAL_SERVICES.
    services_off: list[str] = Field(default_factory=list)
    offline: bool = False
    # Monatsbudget der GPU in Euro. Ohne Wert gilt GPU_BUDGET_EUR_MONTH.
    gpu_budget_eur_month: float | None = Field(default=None, ge=0, le=100_000)

    @field_validator("accent_color")
    @classmethod
    def _color(cls, value: str, info: ValidationInfo) -> str:
        if not _HEX.match(value):
            raise ValueError("Die Akzentfarbe muss als #RRGGBB angegeben sein.")
        # Gespeicherte Werte werden nur gelesen. Neue Werte müssen den Kontrast erreichen.
        stored = bool(info.context and info.context.get(STORED))
        check = check_accent(value)
        if not stored and not check.passes:
            raise ValueError(
                f"Die Akzentfarbe erreicht nur {min(check.on_surface, check.on_accent):.1f} zu 1 "
                f"Kontrast, nötig sind {MINIMUM} zu 1."
            )
        return value.lower()

    @field_validator("services_off")
    @classmethod
    def _services(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - set(KNOWN_SERVICES))
        if unknown:
            raise ValueError(f"Unbekannte Dienste: {', '.join(unknown)}")
        return sorted(set(value))


def load_instance_defaults(path: Path | None) -> InstanceSettings:
    """Liest die Startwerte. Ohne Datei gelten die eingebauten Werte."""
    if path is None or not path.exists():
        return InstanceSettings()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return InstanceSettings.model_validate(data)
