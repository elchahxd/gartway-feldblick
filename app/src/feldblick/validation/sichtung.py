"""Übernahme einer Sichtung der Labels eines Prüfsatzes der Bildzuordnung.

Der Sichtungsbogen exportiert eine CSV mit den Spalten `id`, `aufnahmeart`, `vorher`, `teil` und
`bemerkung`. Jede Zeile ist ein gesichteter Eintrag. Die Übernahme setzt dessen Label auf die
gewählte Aufnahmeart, nimmt die Markierung „vorläufig“ weg und vermerkt Herkunft und Datum.
Einträge ohne Zeile bleiben vorläufig. Das Manifest erhält eine neue Fassung, damit frühere Läufe
ihrem alten Stand zugeordnet bleiben (E-294).
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from feldblick.validation.evaluate import CAPTURE_CLASSES
from feldblick.validation.manifest import Manifest

COLUMNS = ("id", "aufnahmeart")
STATUS = "gesichtet"
# Deutsche Namen der Aufnahmearten, wie sie im Bogen und in der Oberfläche stehen.
NAMES = {
    "nahaufnahme": "CLOSEUP",
    "draufsicht": "TOPDOWN",
    "schrägaufnahme": "OBLIQUE",
    "schraegaufnahme": "OBLIQUE",
    "landschaft": "LANDSCAPE",
    "luftbild": "AERIAL",
}


@dataclass(frozen=True)
class Change:
    """Gesichtete Aufnahmeart eines Eintrags mit optionaler Bemerkung."""

    klasse: str
    bemerkung: str = ""


@dataclass
class Reading:
    """Gültige Zeilen und Gründe für die ungültigen, mit Zeilennummer der Datei."""

    changes: dict[str, Change] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Applied:
    manifest: Manifest
    sighted: int
    changed: int
    open: int


def _klasse(value: str) -> str | None:
    text = value.strip()
    if text.upper() in CAPTURE_CLASSES:
        return text.upper()
    return NAMES.get(text.lower())


def read_csv(text: str, known: set[str]) -> Reading:
    """Liest die CSV des Bogens. Unbekannte Kennungen, unbekannte Aufnahmearten und doppelte
    Zeilen werden mit Grund gemeldet und nicht übernommen."""
    reading = Reading()
    rows = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    missing = [c for c in COLUMNS if c not in (rows.fieldnames or [])]
    if missing:
        reading.problems.append(f"Spalten fehlen: {', '.join(missing)}.")
        return reading
    seen: dict[str, int] = {}
    for number, row in enumerate(rows, start=2):
        key = (row.get("id") or "").strip()
        value = row.get("aufnahmeart") or ""
        klasse = _klasse(value)
        if not key:
            reading.problems.append(f"Zeile {number}: Kennung fehlt.")
        elif key not in known:
            reading.problems.append(f"Zeile {number}: Kennung {key} gehört nicht zum Prüfsatz.")
        elif key in seen:
            reading.problems.append(
                f"Zeile {number}: Kennung {key} steht schon in Zeile {seen[key]}."
            )
        elif klasse is None:
            reading.problems.append(
                f"Zeile {number}: Aufnahmeart „{value.strip()}“ ist unbekannt, erlaubt sind "
                f"{', '.join(CAPTURE_CLASSES)}."
            )
        else:
            seen[key] = number
            reading.changes[key] = Change(klasse, (row.get("bemerkung") or "").strip())
    return reading


def apply(manifest: Manifest, changes: dict[str, Change], by: str, when: datetime) -> Applied:
    """Neue Fassung des Manifests mit den gesichteten Labels.

    `built_at` wird der Zeitpunkt der Sichtung, weil die Version eines Prüfsatzes aus diesem
    Datum entsteht. Der vorige Stand steht in `counts.sichtung`."""
    if manifest.kind != "CAPTURE_KIND":
        raise ValueError(
            "Eine Sichtung der Aufnahmearten gilt nur für Prüfsätze der Bildzuordnung."
        )
    source = f"Sichtung {by.strip()}"
    day = when.date().isoformat()
    entries = []
    changed = 0
    for entry in manifest.entries:
        change = changes.get(entry.id)
        if change is None:
            entries.append(entry)
            continue
        labels: dict[str, Any] = dict(entry.labels)
        if labels.get("klasse") != change.klasse:
            labels["klasse_vor_sichtung"] = labels.get("klasse")
            changed += 1
        labels |= {
            "klasse": change.klasse,
            "vorlaeufig": False,
            "status": STATUS,
            "herkunft": source,
            "gesichtet_am": day,
        }
        if change.bemerkung:
            labels["bemerkung"] = change.bemerkung
        entries.append(entry.model_copy(update={"labels": labels}))
    still_open = sum(1 for e in entries if e.labels.get("vorlaeufig", False))
    per_class: dict[str, int] = {}
    for entry in entries:
        per_class[entry.labels["klasse"]] = per_class.get(entry.labels["klasse"], 0) + 1
    counts = dict(manifest.counts) | {
        "je_klasse": dict(sorted(per_class.items())),
        "sichtung": {
            "herkunft": source,
            "datum": day,
            "gesichtet": len(changes),
            "geaendert": changed,
            "vorlaeufig": still_open,
            "vorige_fassung": manifest.built_at.strftime("%Y%m%d"),
        },
    }
    updated = manifest.model_copy(
        update={"entries": entries, "counts": counts, "built_at": when.replace(microsecond=0)}
    )
    return Applied(Manifest.model_validate(updated.model_dump()), len(changes), changed, still_open)


def labels(count: int) -> str:
    return f"{count} Label" if count == 1 else f"{count} Labels"


def manifest_path(repo_root: Path, slug: str) -> Path:
    return repo_root / "daten" / "pruefsaetze" / slug / "manifest.json"
