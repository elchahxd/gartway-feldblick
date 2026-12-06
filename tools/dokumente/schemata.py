"""Schreibt die JSON-Schemata der Regeldateien und Prüfsatz-Manifeste nach `config/`."""

from __future__ import annotations

from pathlib import Path

from feldblick.analysis import objects, pathways
from feldblick.validation import manifest, runconfig

CONFIG = Path(__file__).resolve().parents[2] / "config"


def main() -> None:
    for name, schema in (
        (pathways.SCHEMA_NAME, pathways.json_schema()),
        (objects.SCHEMA_NAME, objects.json_schema()),
        (manifest.SCHEMA_NAME, manifest.json_schema()),
        (runconfig.SCHEMA_NAME, runconfig.json_schema()),
    ):
        ziel = CONFIG / name
        ziel.write_text(schema, encoding="utf-8")
        print(f"config/{name} geschrieben")


if __name__ == "__main__":
    main()
