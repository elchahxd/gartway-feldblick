"""Objektsätze der Objekterkennung aus `config/objekte.yaml`.

Ein Objektsatz nennt Klassen mit Beschreibungen für das Modell, Gruppen für die
Zählung und die Parameter der Kachelung. Die Anwendung gibt dem Worker den ganzen
Satz in den Auftragsparametern mit, der Worker braucht die Datei nicht.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from feldblick.analysis.pathways import Pathways, PathwaysError
from feldblick.config import Settings

FILE_NAME = "objekte.yaml"
SCHEMA_NAME = "objekte.schema.json"
NAME = r"^[a-z][a-z0-9_]{0,39}$"


# Objektsätze aus Vorlagen nach Beispielen heißen `vorlage:<id>` und stehen nicht in der
# Konfiguration.
TEMPLATE_PREFIX = "vorlage:"

# Personen und Kennzeichen für öffentliche Ansichten. Dieser Satz zählt nicht und erscheint nicht
# unter den Klassen für Markierungen.
PRIVACY_SET = "privatsphaere"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Group(_Strict):
    label_de: str = Field(min_length=1, max_length=80)
    label_en: str = Field(min_length=1, max_length=80)


class ObjectClass(_Strict):
    group: str = Field(pattern=NAME)
    label_de: str = Field(min_length=1, max_length=80)
    label_en: str = Field(min_length=1, max_length=80)
    prompts: list[str] = Field(min_length=1, max_length=8)


class ObjectSet(_Strict):
    description: str = Field(min_length=1, max_length=300)
    kind: Literal["FLOWER", "OBJECT"]
    prompt_set: str = Field(min_length=1, max_length=80)
    min_score: float = Field(default=0.05, ge=0.0, le=0.5)
    display_threshold: float = Field(default=0.3, gt=0.0, lt=1.0)
    tile_size: int = Field(default=1024, ge=256, le=4096)
    tile_overlap: float = Field(default=0.25, ge=0.0, le=0.5)
    nms_iou: float = Field(default=0.5, gt=0.0, lt=1.0)
    max_side: int = Field(default=4096, ge=512, le=12000)
    groups: dict[str, Group] = Field(min_length=1)
    classes: dict[str, ObjectClass] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def _references(self) -> Self:
        for name, item in self.classes.items():
            if item.group not in self.groups:
                raise ValueError(f"Klasse {name} nennt die unbekannte Gruppe {item.group}")
        prompts = [p.strip().lower() for c in self.classes.values() for p in c.prompts]
        if len(prompts) != len(set(prompts)):
            raise ValueError("Eine Beschreibung kommt in mehreren Klassen vor")
        if self.display_threshold < self.min_score:
            raise ValueError("Die Anzeigeschwelle liegt unter der Mindestwahrscheinlichkeit")
        return self

    def job_params(self, name: str) -> dict[str, Any]:
        """Alles, was der Worker für diesen Satz braucht."""
        return {
            "object_set": name,
            "prompt_set": self.prompt_set,
            "classes": {k: list(c.prompts) for k, c in self.classes.items()},
            "groups": {k: c.group for k, c in self.classes.items()},
            "min_score": self.min_score,
            "tile_size": self.tile_size,
            "tile_overlap": self.tile_overlap,
            "nms_iou": self.nms_iou,
            "max_side": self.max_side,
        }


class ObjectSets(_Strict):
    version: Literal[1]
    sets: dict[str, ObjectSet] = Field(min_length=1)


def default_path() -> Path:
    candidates = [
        Path.cwd() / "config" / FILE_NAME,
        Path(__file__).resolve().parents[4] / "config" / FILE_NAME,
    ]
    return next((c for c in candidates if c.is_file()), candidates[0])


def path_for(settings: Settings) -> Path:
    return settings.object_sets_file or default_path()


def load(path: Path) -> ObjectSets:
    """Liest und prüft die Datei. Wirft PathwaysError mit deutschen Meldungen."""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError:
        raise PathwaysError(path, ["Die Datei ist nicht lesbar"]) from None
    except yaml.YAMLError:
        raise PathwaysError(path, ["Die Datei ist kein gültiges YAML"]) from None
    if not isinstance(raw, dict):
        raise PathwaysError(path, ["Die Datei enthält keine Zuordnung von Schlüsseln"])
    try:
        return ObjectSets.model_validate(raw)
    except ValidationError as exc:
        messages = []
        for error in exc.errors(include_input=False, include_url=False):
            where = ".".join(str(part) for part in error["loc"]) or "Datei"
            messages.append(f"{where}: {str(error['msg']).removeprefix('Value error, ')}")
        raise PathwaysError(path, messages) from None


def check_references(path: Path, sets: ObjectSets, rules: Pathways) -> None:
    """Jede Erkennung in den Analysewegen muss einen vorhandenen Objektsatz nennen."""
    missing = [
        f"analyses.{name}.params.object_set: unbekannter Objektsatz {a.params.get('object_set')}"
        for name, a in rules.analyses.items()
        if a.kind == "detection" and a.params.get("object_set") not in sets.sets
    ]
    if missing:
        raise PathwaysError(path, missing)


def json_schema() -> str:
    schema = ObjectSets.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "Objektsätze von Feldblick"
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


_active: ObjectSets | None = None


def configure(settings: Settings, rules: Pathways) -> ObjectSets:
    global _active
    path = path_for(settings)
    sets = load(path)
    check_references(path, sets, rules)
    _active = sets
    return sets


def active() -> ObjectSets:
    global _active
    if _active is None:
        _active = load(default_path())
    return _active
