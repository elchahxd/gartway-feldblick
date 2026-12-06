"""Szenarien des Simulators.

- `normal`: zügige, eindeutige Ergebnisse
- `langsam`: jede Analyse dauert `dauer_sekunden` (Standard 5) mit Fortschrittsmeldungen
- `fehler`: die Analyse scheitert mit der Fehlerklasse `modell`
- `abbruch`: der Worker bricht mitten im Auftrag ab, ohne etwas zu melden
- `unsicher`: flache Verteilungen bei Bildzuordnung und Artbestimmung
- `leer`: keine Erkennungen und keine Kronen
- `kaltstart`: der Worker ist erst nach `kaltstart_sekunden` (Standard 10) bereit

Gewählt wird je Auftrag über `params.scenario`, sonst über `SIM_SZENARIO`.
"""

from __future__ import annotations

from typing import Any, Literal

Scenario = Literal["normal", "langsam", "fehler", "abbruch", "unsicher", "leer", "kaltstart"]
SCENARIOS: tuple[Scenario, ...] = (
    "normal",
    "langsam",
    "fehler",
    "abbruch",
    "unsicher",
    "leer",
    "kaltstart",
)


class SimulatedCrashError(BaseException):
    """Simuliert einen abstürzenden Worker. Erbt bewusst nicht von Exception."""


def choose(params: dict[str, Any], default: str) -> Scenario:
    value = str(params.get("scenario") or default or "normal")
    if value not in SCENARIOS:
        raise ValueError(f"Unbekanntes Szenario {value}")
    return value
