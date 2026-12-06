"""Erzeugt docs/tests.md mit der Zahl der Tests je Ebene und der Abdeckung der Kernmodule.

Die Zahlen stammen aus der Sammlung von pytest, vitest und Playwright, die Abdeckung aus
dem JSON-Bericht von coverage, den `make abdeckung` schreibt. Aufruf aus dem
Wurzelverzeichnis:

    uv run python tools/dokumente/tests.py [--abdeckung abdeckung.json]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
ZIEL = WURZEL / "docs" / "tests.md"
MINDESTENS = 85.0

# Kernmodule mit den Dateien, die sie umsetzen.
KERNMODULE = {
    "Warteschlange": ["jobs/queue.py"],
    "GPU-Steuerung": ["gpu/controller.py", "gpu/providers.py", "gpu/ticker.py"],
    "Kalibrierung und Vorhersagemengen": ["analysis/uncertainty.py"],
    "Vorwissen": ["analysis/prior.py"],
    "Dichte": ["analysis/density.py"],
    "Export": ["export/collect.py", "export/dwca.py", "export/run.py", "export/tables.py"],
    "Belegprüfung": ["summary/check.py"],
    "Rechte": ["server/deps.py", "auth/sessions.py", "apikeys.py"],
}


def _ausfuehren(befehl: list[str], ordner: Path) -> str:
    ergebnis = subprocess.run(  # noqa: S603  (feste Befehle)
        befehl, cwd=ordner, capture_output=True, text=True, check=True
    )
    return ergebnis.stdout


def pytest_anzahl(auswahl: str) -> int:
    ausgabe = _ausfuehren(
        ["uv", "run", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-m", auswahl],
        WURZEL,
    )
    # Je nach Ausführlichkeit nennt pytest jeden Test mit „::“ oder je Datei „Pfad: Anzahl“.
    anzahl = 0
    for zeile in ausgabe.splitlines():
        je_datei = re.fullmatch(r"\S+\.py: (\d+)", zeile.strip())
        if je_datei:
            anzahl += int(je_datei.group(1))
        elif "::" in zeile:
            anzahl += 1
    return anzahl


def vitest_anzahl() -> int:
    # `vitest list` sieht in Schleifen erzeugte Tests nicht, der Lauf zählt sie mit.
    with tempfile.TemporaryDirectory() as ordner:
        ziel = Path(ordner) / "vitest.json"
        _ausfuehren(
            ["pnpm", "-s", "exec", "vitest", "run", "--reporter=json", f"--outputFile={ziel}"],
            WURZEL / "web",
        )
        anzahl: int = json.loads(ziel.read_text(encoding="utf-8"))["numTotalTests"]
    return anzahl


def playwright_anzahl() -> int:
    ausgabe = _ausfuehren(["pnpm", "-s", "exec", "playwright", "test", "--list"], WURZEL / "web")
    treffer = re.search(r"Total: (\d+) tests?", ausgabe)
    if treffer is None:
        raise SystemExit("Playwright nannte keine Zahl der Tests")
    return int(treffer.group(1))


def abdeckung(pfad: Path) -> list[tuple[str, int, int]]:
    """Zeilen und abgedeckte Zeilen je Kernmodul aus dem JSON-Bericht von coverage."""
    dateien = json.loads(pfad.read_text(encoding="utf-8"))["files"]
    zeilen: list[tuple[str, int, int]] = []
    for name, teile in KERNMODULE.items():
        gesamt = gedeckt = 0
        for teil in teile:
            eintrag = next((v for k, v in dateien.items() if k.endswith(f"feldblick/{teil}")), None)
            if eintrag is None:
                raise SystemExit(f"{teil} fehlt im Bericht der Abdeckung")
            gesamt += int(eintrag["summary"]["num_statements"])
            gedeckt += int(eintrag["summary"]["covered_lines"])
        zeilen.append((name, gesamt, gedeckt))
    return zeilen


def bericht(ebenen: list[tuple[str, str, int]], module: list[tuple[str, int, int]]) -> str:
    stand = datetime.now(UTC).astimezone().strftime("%d.%m.%Y")
    text = [
        "# Tests",
        "",
        f"Erzeugt mit `make testbericht` am {stand}. Andere Dokumente nennen Zahlen zu Tests nur "
        "von hier.",
        "",
        "## Ebenen",
        "",
        "| Ebene | Werkzeug | Tests |",
        "|---|---|---:|",
    ]
    text += [f"| {name} | {werkzeug} | {anzahl} |" for name, werkzeug, anzahl in ebenen]
    text += [f"| Zusammen | | {sum(a for _, _, a in ebenen)} |", ""]
    text += [
        "Einheitentests laufen ohne Datenbank. Integrationstests laufen gegen PostgreSQL 16 mit "
        "PostGIS und pgvector aus `make testdb`. Die End-to-End-Tests laufen gegen den "
        "Entwicklungsbetrieb mit Anwendung, App-Worker, Analyse-Simulator, "
        "Sprachmodell-Simulator und Attrappen der externen Dienste. Der Hauptweg "
        "(`web/e2e/hauptweg.spec.ts`) prüft dabei auch Köderwerte und Netzverbindungen.",
        "",
        "## Abdeckung der Kernmodule",
        "",
        f"Zeilenabdeckung durch die Python-Tests. Verlangt sind mindestens {MINDESTENS:.0f} "
        "Prozent je Modul, die CI prüft das mit `make abdeckung-pruefen`.",
        "",
        "| Modul | Zeilen | abgedeckt | Anteil |",
        "|---|---:|---:|---:|",
    ]
    for name, gesamt, gedeckt in module:
        anteil = 100 * gedeckt / gesamt if gesamt else 100.0
        text.append(f"| {name} | {gesamt} | {gedeckt} | {f'{anteil:.1f}'.replace('.', ',')} % |")
    return "\n".join(text) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--abdeckung", type=Path, default=WURZEL / "abdeckung.json")
    parser.add_argument(
        "--nur-pruefen", action="store_true", help="nur die Abdeckung je Modul prüfen, ohne Bericht"
    )
    args = parser.parse_args()
    module = abdeckung(args.abdeckung)
    if args.nur_pruefen:
        for name, gesamt, gedeckt in module:
            print(f"{name}: {100 * gedeckt / gesamt if gesamt else 100:.1f} Prozent")
        _pruefen(module)
        return
    ebenen = [
        ("Einheitentests Python", "pytest", pytest_anzahl("not db")),
        ("Integrationstests Python mit Datenbank", "pytest", pytest_anzahl("db")),
        ("Einheitentests Oberfläche", "vitest", vitest_anzahl()),
        ("End-to-End", "Playwright", playwright_anzahl()),
    ]
    ZIEL.write_text(bericht(ebenen, module), encoding="utf-8")
    _pruefen(module)


def _pruefen(module: list[tuple[str, int, int]]) -> None:
    zu_wenig = [n for n, g, d in module if g and 100 * d / g < MINDESTENS]
    if zu_wenig:
        raise SystemExit("Abdeckung unter der Vorgabe: " + ", ".join(zu_wenig))


if __name__ == "__main__":
    main()
