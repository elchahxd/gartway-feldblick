"""Zellen für CSV-Dateien, die in Tabellenprogrammen geöffnet werden.

Ein Text, der mit `=`, `+`, `-`, `@`, Tabulator oder Wagenrücklauf beginnt, erhält ein
Apostroph davor. Tabellenprogramme zeigen ihn dann als Text und werten ihn nicht als Formel
aus. Zahlen bleiben Zahlen, auch negative Messwerte und Koordinaten. Alle CSV-Dateien der
Anwendung schreiben ihre Zellen mit `cell`, der Export, das Protokoll und die schwierigen
Fälle der Qualität.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal

FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def text_cell(text: str) -> str:
    """Text, der in einem Tabellenprogramm als Text erscheint."""
    return "'" + text if text.startswith(FORMULA_START) else text


def cell(value: object) -> object:
    """Wert einer Zelle. Zahlen bleiben Zahlen, alles andere wird zu entschärftem Text."""
    if value is None:
        return ""
    if isinstance(value, bool | int | float | Decimal):
        return value
    if isinstance(value, dict | list):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    elif isinstance(value, datetime | date):
        text = value.isoformat()
    else:
        text = str(value)
    return text_cell(text)


def row(values: list[object]) -> list[object]:
    return [cell(v) for v in values]
