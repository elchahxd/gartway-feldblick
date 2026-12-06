"""Konfiguration eines Validierungslaufs.

Eine Konfiguration hat einen Namen, eine Version und einen Grund. Ändert sich eine Angabe,
steigt die Version, und der Grund nennt, warum. Je Arbeitsablauf stehen die Einstellungen in
einem eigenen Abschnitt. Schwellen, Temperatur, Konformitätswerte und das Gewicht des
Vorwissens stehen nicht in der Konfiguration. Der Lauf wählt sie auf dem Kalibrierteil und
berichtet den Prüfteil.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

QueueName = Literal["CPU", "GPU"]
WORKFLOWS = (
    "artbestimmung",
    "bildzuordnung",
    "kronen",
    "blueten",
    "struktur",
    "beschreibung",
)
Workflow = Literal[
    "artbestimmung", "bildzuordnung", "kronen", "blueten", "struktur", "beschreibung"
]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SpeciesSection(_Section):
    candidate_list: str = Field(default="gefaesspflanzen-de", min_length=1, max_length=120)
    # Ohne Angabe rechnet das Standardmodell des Workers. Ein Name verlangt ein bestimmtes
    # Modell, etwa für einen Modellvergleich, und nur Worker mit diesem Modell holen die Aufträge.
    model: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9._-]{0,79}$")
    levels: tuple[float, ...] = (0.8, 0.9, 0.95)
    prior: bool = False
    prior_weights: tuple[float, ...] = (0.0, 0.25, 0.5, 0.75, 1.0)
    queue: QueueName = "GPU"

    @field_validator("levels")
    @classmethod
    def _levels(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if not value or any(not 0.5 <= v < 1 for v in value):
            raise ValueError("Niveaus zwischen 0,5 und 1 nötig")
        return tuple(sorted(value))

    @field_validator("prior_weights")
    @classmethod
    def _weights(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if not value or any(not 0 <= v <= 3 for v in value):
            raise ValueError("Gewichte zwischen 0 und 3 nötig")
        return tuple(sorted(value))


class CaptureSection(_Section):
    queue: QueueName = "CPU"


class BoxSection(_Section):
    """Kronen und Blüten. `object_set` gilt nur für die Blütenzählung."""

    iou: tuple[float, ...] = (0.4, 0.5)
    object_set: str = Field(default="blueten", min_length=1, max_length=40)
    queue: QueueName = "GPU"

    @field_validator("iou")
    @classmethod
    def _iou(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if not value or any(not 0 < v < 1 for v in value):
            raise ValueError("IoU zwischen 0 und 1 nötig")
        return tuple(sorted(value))


class StructureSection(_Section):
    seeds: tuple[int, ...] = (1, 2, 3)
    flips: bool = True
    quality: Literal["voll", "vorschau"] = "vorschau"
    clusters: int = Field(default=6, ge=2, le=24)
    limit: int = Field(default=10, ge=1, le=500)
    queue: QueueName = "GPU"

    @field_validator("seeds")
    @classmethod
    def _seeds(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        if len(set(value)) < 2:
            raise ValueError("Mindestens zwei verschiedene Startwerte nötig")
        return value


class SummarySection(_Section):
    languages: tuple[Literal["de", "en"], ...] = ("de",)


class SimulatorSection(_Section):
    """Trefferquote, mit der der Simulator im Validierungsmodus die Wahrheit trifft."""

    hit_rate: float = Field(default=0.8, gt=0, le=1)


class RunConfig(_Section):
    name: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9][a-z0-9-]*$")
    version: int = Field(ge=1)
    reason: str = Field(min_length=5, max_length=500)
    seed: int = Field(default=20_261_201, ge=0, le=2**31 - 1)
    species: SpeciesSection = SpeciesSection()
    capture_kind: CaptureSection = CaptureSection()
    crowns: BoxSection = BoxSection()
    flowers: BoxSection = BoxSection()
    structure: StructureSection = StructureSection()
    summary: SummarySection = SummarySection()
    simulator: SimulatorSection = SimulatorSection()

    @property
    def label(self) -> str:
        return f"{self.name}@{self.version}"


def load(path: Path) -> RunConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return RunConfig.model_validate(data)


SCHEMA_NAME = "validierungslauf.schema.json"


def json_schema() -> str:
    schema = RunConfig.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "Konfiguration eines Validierungslaufs"
    return json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
