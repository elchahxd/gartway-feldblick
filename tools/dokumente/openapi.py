"""Schreibt die OpenAPI-Beschreibung der Schnittstelle nach `docs/openapi.json`.

Die Datei entsteht mit `make build` und `make openapi`. Ein Test prüft, dass sie zur Anwendung
passt. Die Beschreibung hängt nicht von der Konfiguration ab.
"""

from __future__ import annotations

import json
from pathlib import Path

from feldblick.server import openapi
from feldblick.server.app import api_routes

ZIEL = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"


def text() -> str:
    return json.dumps(openapi.build(api_routes()), ensure_ascii=False, indent=2) + "\n"


def main() -> None:
    ZIEL.write_text(text(), encoding="utf-8")
    print("docs/openapi.json geschrieben")


if __name__ == "__main__":
    main()
