"""Regeldatei `config/analysewege.yaml` mit Schema und Prüfung beim Start.

Die Datei legt fest, wie die Bildzuordnung arbeitet (Modell, Beschreibungen je
Klasse in Deutsch und Englisch, Hinweise aus den Metadaten), welche Schwellen die
Bildprüfung nutzt und welche Analysen je Aufnahmeart folgen. Eine ungültige Datei
verhindert den Start von Anwendung und App-Worker.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from feldblick.config import Settings
from feldblick_protokoll import ANALYSIS_KINDS, HABITATS

CaptureClass = Literal["CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL"]
CAPTURE_CLASSES: tuple[CaptureClass, ...] = ("CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL")
QueueName = Literal["CPU", "GPU", "APP"]
# Aufgaben des App-Workers, die eine Analysekette anstoßen darf.
APP_KINDS = frozenset({"habitat_context", "composition"})
FILE_NAME = "analysewege.yaml"
SCHEMA_NAME = "analysewege.schema.json"

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")]
Prompt = Annotated[str, Field(min_length=3, max_length=200)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class HintCondition(_Strict):
    """Bedingung über Metadaten. Alle gesetzten Angaben müssen zutreffen."""

    geotiff: bool | None = Field(default=None, description="Bild ist ein GeoTIFF mit Bezugssystem")
    camera_pitch_max: float | None = Field(default=None, ge=-90, le=90)
    camera_pitch_min: float | None = Field(default=None, ge=-90, le=90)
    flight_height_min: float | None = Field(default=None, ge=0)
    flight_height_max: float | None = Field(default=None, ge=0)
    focal_35mm_min: float | None = Field(default=None, gt=0)
    focal_35mm_max: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if all(value is None for value in self.model_dump().values()):
            raise ValueError("Die Bedingung braucht mindestens eine Angabe")
        return self


class Hint(_Strict):
    """Faktoren, mit denen die Wahrscheinlichkeiten der Klassen bei zutreffender Bedingung
    multipliziert werden."""

    id: Name
    description: str = Field(min_length=3, max_length=300)
    when: HintCondition
    factors: dict[CaptureClass, Annotated[float, Field(gt=0, le=1000)]] = Field(min_length=1)


class CaptureKindRules(_Strict):
    prompt_set: str = Field(min_length=1, max_length=80)
    min_confidence: float = Field(ge=0, le=1)
    prompts: dict[CaptureClass, list[Prompt]]
    hints: list[Hint] = Field(default_factory=list)

    @model_validator(mode="after")
    def _complete(self) -> Self:
        missing = [c for c in CAPTURE_CLASSES if c not in self.prompts]
        if missing:
            raise ValueError(f"Beschreibungen fehlen für {', '.join(missing)}")
        for klass, texts in self.prompts.items():
            if not 2 <= len(texts) <= 20:
                raise ValueError(f"{klass} braucht zwischen 2 und 20 Beschreibungen")
        ids = [h.id for h in self.hints]
        if len(ids) != len(set(ids)):
            raise ValueError("Kennungen der Hinweise sind nicht eindeutig")
        return self


HabitatName = Literal[
    "gruenland", "acker", "bluehstreifen", "saum_hecke", "wald", "feuchtgebiet", "siedlung"
]
# Klassen von ESA WorldCover 2021.
LandcoverCode = Literal[10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100]


class HabitatRules(_Strict):
    """Lebensraumvorschlag per Zero-Shot und Abgleich mit der Landbedeckung am Ort."""

    prompt_set: str = Field(min_length=1, max_length=80)
    min_confidence: float = Field(
        ge=0,
        le=1,
        description="Darunter wird der Vorschlag nicht mit der Landbedeckung abgeglichen",
    )
    min_share: float = Field(
        gt=0,
        le=1,
        description="Anteil einer Landbedeckungsklasse im Umkreis, ab dem sie im Abgleich zählt",
    )
    prompts: dict[HabitatName, list[Prompt]]
    landcover: dict[LandcoverCode, list[HabitatName]] = Field(
        description="Lebensraumtypen, die zu einer Klasse der Landbedeckung passen"
    )

    @model_validator(mode="after")
    def _complete(self) -> Self:
        missing = [h for h in HABITATS if h not in self.prompts]
        if missing:
            raise ValueError(f"Beschreibungen fehlen für {', '.join(missing)}")
        for name, texts in self.prompts.items():
            if not 2 <= len(texts) <= 20:
                raise ValueError(f"{name} braucht zwischen 2 und 20 Beschreibungen")
        return self


class QualityRules(_Strict):
    analysis_max_side_px: int = Field(default=1024, ge=128, le=4096)
    blur_laplace_min: float = Field(default=60.0, gt=0)
    bright_level: int = Field(default=250, ge=128, le=255)
    overexposed_share_max: float = Field(default=0.25, gt=0, le=1)
    dark_level: int = Field(default=12, ge=0, le=127)
    underexposed_share_max: float = Field(default=0.5, gt=0, le=1)
    min_side_px: int = Field(default=800, ge=1, le=20_000)


Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")]


class Subject(_Strict):
    """Motiv der Bildzuordnung mit der Kandidatenliste, die es für die Artbestimmung wählt."""

    candidate_list: Slug
    prompts: list[Prompt] = Field(min_length=2, max_length=20)


class SpeciesLists(_Strict):
    """Wahl der Kandidatenliste je Artbestimmung (E-250).

    Vorrang haben die Gruppe einer Markierung, aus der ein Ausschnitt stammt, dann die Liste
    des Projekts, dann das Motiv der Bildzuordnung für die Aufnahmearten in `capture_kinds`,
    zuletzt `default`."""

    default: Slug = "gefaesspflanzen-de"
    min_confidence: float = Field(
        default=0.6,
        ge=0,
        le=1,
        description="Unter dieser Wahrscheinlichkeit des Motivs gilt die Standardliste",
    )
    capture_kinds: list[CaptureClass] = Field(
        default_factory=list, description="Aufnahmearten, bei denen das Motiv die Liste wählt"
    )
    subjects: dict[Name, Subject] = Field(default_factory=dict)
    detection_groups: dict[Name, Slug] = Field(
        default_factory=dict, description="Liste je Gruppe einer Markierung aus der Erkennung"
    )

    @model_validator(mode="after")
    def _subjects(self) -> Self:
        if self.capture_kinds and len(self.subjects) < 2:
            raise ValueError("Die Wahl nach Motiv braucht mindestens zwei Motive")
        return self


class Analysis(_Strict):
    description: str = Field(min_length=3, max_length=300)
    kind: str = Field(min_length=1, max_length=40)
    queue: QueueName
    priority: int = Field(default=100, ge=1, le=1000)
    params: dict[str, Any] = Field(default_factory=dict)
    then: list[Name] = Field(default_factory=list)

    @model_validator(mode="after")
    def _known_kind(self) -> Self:
        if self.queue == "APP":
            if self.kind not in APP_KINDS:
                raise ValueError(f"Unbekannte Aufgabe {self.kind!r} für die Warteschlange APP")
        elif self.kind not in ANALYSIS_KINDS or self.kind == "capture_kind":
            raise ValueError(f"Unbekannte Analyseart {self.kind!r}")
        reserved = {"pathway", "generation", "candidate_list"} & set(self.params)
        if reserved:
            raise ValueError(f"Reservierte Parameter: {', '.join(sorted(reserved))}")
        return self


class Pathways(_Strict):
    """Inhalt von `config/analysewege.yaml`."""

    version: Literal[1]
    capture_kind: CaptureKindRules
    habitat: HabitatRules
    quality: QualityRules = Field(default_factory=QualityRules)
    species_lists: SpeciesLists = Field(default_factory=SpeciesLists)
    analyses: dict[Name, Analysis]
    pathways: dict[CaptureClass, list[Name]]

    @model_validator(mode="after")
    def _references(self) -> Self:
        missing = [c for c in CAPTURE_CLASSES if c not in self.pathways]
        if missing:
            raise ValueError(f"Analysewege fehlen für {', '.join(missing)}")
        for klass, names in self.pathways.items():
            for name in names:
                if name not in self.analyses:
                    raise ValueError(f"Analyseweg {klass} nennt die unbekannte Analyse {name!r}")
            if len(names) != len(set(names)):
                raise ValueError(f"Analyseweg {klass} nennt eine Analyse doppelt")
        for name, analysis in self.analyses.items():
            for follow in analysis.then:
                if follow not in self.analyses:
                    raise ValueError(f"Analyse {name} nennt die unbekannte Folgeanalyse {follow!r}")
        self._check_cycles()
        return self

    def _check_cycles(self) -> None:
        def visit(name: str, path: tuple[str, ...]) -> None:
            if name in path:
                raise ValueError(f"Folgeanalysen bilden einen Kreis: {' > '.join((*path, name))}")
            for follow in self.analyses[name].then:
                visit(follow, (*path, name))

        for name in self.analyses:
            visit(name, ())


class PathwaysError(Exception):
    def __init__(self, path: Path, messages: list[str]) -> None:
        super().__init__("; ".join(messages))
        self.path = path
        self.messages = messages


def default_path() -> Path:
    """`config/analysewege.yaml` im Arbeitsverzeichnis, sonst neben dem Quellbaum."""
    candidates = [
        Path.cwd() / "config" / FILE_NAME,
        Path(__file__).resolve().parents[4] / "config" / FILE_NAME,
    ]
    return next((c for c in candidates if c.is_file()), candidates[0])


def path_for(settings: Settings) -> Path:
    return settings.analysis_pathways_file or default_path()


def _describe(error: Any) -> str:
    where = ".".join(str(part) for part in error["loc"]) or "Datei"
    message = str(error["msg"]).removeprefix("Value error, ")
    return f"{where}: {message}"


def load(path: Path) -> Pathways:
    """Liest und prüft die Regeldatei. Wirft PathwaysError mit deutschen Meldungen."""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError:
        raise PathwaysError(path, ["Die Datei ist nicht lesbar"]) from None
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" in Zeile {mark.line + 1}" if mark is not None else ""
        raise PathwaysError(path, [f"Die Datei ist kein gültiges YAML{where}"]) from None
    if not isinstance(raw, dict):
        raise PathwaysError(path, ["Die Datei enthält keine Zuordnung von Schlüsseln"])
    try:
        return Pathways.model_validate(raw)
    except ValidationError as exc:
        errors = exc.errors(include_input=False, include_url=False)
        raise PathwaysError(path, [_describe(e) for e in errors]) from None


def json_schema() -> str:
    schema = Pathways.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "Analysewege von Feldblick"
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


_active: Pathways | None = None


def configure(settings: Settings) -> Pathways:
    """Lädt die Regeldatei für diesen Prozess."""
    global _active
    _active = load(path_for(settings))
    return _active


def active() -> Pathways:
    """Geltende Regeln. Ohne vorheriges `configure` gilt die Datei am Standardort."""
    global _active
    if _active is None:
        _active = load(default_path())
    return _active
