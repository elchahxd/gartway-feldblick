"""Manifest eines Prüfsatzes.

Ein Manifest beschreibt jeden Eintrag mit Quelle und Kennung, Adresse des Mediums,
SHA-256, Lizenz, Urheber, Quelldatensatz, Labels, Aufteilung und Dublettengruppe. Manifeste
liegen im Repository unter `daten/pruefsaetze/<satz>/manifest.json`, Medien nur unter dem
Datenverzeichnis `~/feldblick-daten/pruefsaetze/<satz>/`. Das JSON-Schema steht in
`config/pruefsatz.schema.json` und wird mit `make schemata` erzeugt.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

from feldblick.validation import licenses
from feldblick.validation.split import CALIBRATION, TEST

SCHEMA_NAME = "pruefsatz.schema.json"
MANIFEST_NAME = "manifest.json"
Kind = Literal["SPECIES", "CROWNS", "CAPTURE_KIND", "FLOWERS", "EVIDENCE", "REVIEW"]
SPLIT_DB = {CALIBRATION: "CALIBRATION", TEST: "TEST"}
# Im Code erzeugte Einträge und interne Fotos aus der Begutachtung eines Projekts.
SPECIAL_LICENSES = frozenset({"erzeugt", "intern"})


class Source(BaseModel):
    """Quelle eines Prüfsatzes mit Lizenz und Zitierweise."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=300)
    url: HttpUrl | None = None
    license: str = Field(min_length=1, max_length=60)
    citation: str = Field(min_length=1, max_length=2000)
    retrieved_at: datetime | None = None


class Entry(BaseModel):
    """Ein Eintrag des Prüfsatzes. Bilder liegen unter `file` im Datenverzeichnis des Satzes."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[A-Za-z0-9_.:-]{1,200}$")
    source: str = Field(min_length=1, max_length=120)
    external_id: str = Field(min_length=1, max_length=200)
    media_url: HttpUrl | None = None
    file: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_./-]{1,300}$")
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    license: str = Field(min_length=1, max_length=60)
    creator: str | None = Field(default=None, max_length=300)
    source_dataset: str | None = Field(default=None, max_length=300)
    labels: dict[str, Any]
    split: Literal["kalibrierung", "pruefung"]
    duplicate_group: str | None = Field(default=None, max_length=200)

    @field_validator("file")
    @classmethod
    def _relative(cls, value: str | None) -> str | None:
        if value is not None and (value.startswith("/") or ".." in value.split("/")):
            raise ValueError("Der Dateipfad muss relativ und ohne `..` sein.")
        return value

    @field_validator("license")
    @classmethod
    def _open(cls, value: str) -> str:
        if value not in SPECIAL_LICENSES and (
            licenses.normalize(value) != value or licenses.restricted(value)
        ):
            raise ValueError("Nur offene Lizenzen ohne NC und ND in einheitlicher Schreibweise.")
        return value

    @model_validator(mode="after")
    def _checksum(self) -> Entry:
        if self.file is not None and self.sha256 is None:
            raise ValueError("Ein Eintrag mit Datei braucht eine Prüfsumme.")
        return self


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    slug: str = Field(pattern=r"^[a-z0-9-]{3,80}$")
    name: str = Field(min_length=1, max_length=200)
    kind: Kind
    built_at: datetime
    code_version: str
    seed: int
    selection: dict[str, Any]
    sources: list[Source] = Field(min_length=1)
    counts: dict[str, Any]
    entries: list[Entry]

    @model_validator(mode="after")
    def _unique(self) -> Manifest:
        ids = [e.id for e in self.entries]
        if len(ids) != len(set(ids)):
            raise ValueError("Kennungen der Einträge sind nicht eindeutig.")
        return self

    def licenses(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for entry in self.entries:
            result[entry.license] = result.get(entry.license, 0) + 1
        return dict(sorted(result.items()))

    def splits(self) -> dict[str, int]:
        result = {CALIBRATION: 0, TEST: 0}
        for entry in self.entries:
            result[entry.split] += 1
        return result


def json_schema() -> str:
    return json.dumps(Manifest.model_json_schema(), ensure_ascii=False, indent=2) + "\n"


def dump(manifest: Manifest) -> str:
    return manifest.model_dump_json(indent=1, exclude_none=True) + "\n"


def write(manifest: Manifest, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / MANIFEST_NAME
    target.write_text(dump(manifest), encoding="utf-8")
    return target


def read(path: Path) -> Manifest:
    return Manifest.model_validate_json(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
