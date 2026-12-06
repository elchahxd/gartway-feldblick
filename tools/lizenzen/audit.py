"""Prüft die Abhängigkeiten auf bekannte Schwachstellen und schreibt docs/sicherheit-audit.md.

pip-audit prüft die Python-Umgebung gegen die Datenbank von PyPI, pnpm audit die Pakete der
Oberfläche. PyTorch und torchvision tragen lokal die Kennung `+cpu`, die PyPI nicht kennt. Sie
werden deshalb zusätzlich mit ihrer Version ohne Kennung geprüft. Beide Werkzeuge brauchen
Netz. Aufruf aus dem Wurzelverzeichnis:

    uv run python tools/lizenzen/audit.py
"""

from __future__ import annotations

import importlib.metadata as metadata
import json
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
ZIEL = WURZEL / "docs" / "sicherheit-audit.md"
LOKAL = ("torch", "torchvision")


def _json(befehl: list[str], ordner: Path) -> dict[str, object]:
    ergebnis = subprocess.run(  # noqa: S603  (feste Befehle)
        befehl, cwd=ordner, capture_output=True, text=True, check=False
    )
    if not ergebnis.stdout.strip():
        raise SystemExit(f"{befehl[0]} lieferte kein Ergebnis. {ergebnis.stderr.strip()[:300]}")
    daten: dict[str, object] = json.loads(ergebnis.stdout)
    return daten


def python_audit() -> tuple[int, list[str], list[str]]:
    """Zahl der geprüften Pakete, Funde und übersprungene Pakete."""
    umgebung = _json(
        ["uv", "run", "pip-audit", "--skip-editable", "--progress-spinner", "off", "-f", "json"],
        WURZEL,
    )
    with tempfile.TemporaryDirectory() as ordner:
        liste = Path(ordner) / "lokal.txt"
        liste.write_text(
            "".join(f"{n}=={metadata.version(n).split('+')[0]}\n" for n in LOKAL), encoding="utf-8"
        )
        lokal = _json(
            [
                "uv",
                "run",
                "pip-audit",
                "--no-deps",
                "--disable-pip",
                "-r",
                str(liste),
                "-f",
                "json",
            ],
            WURZEL,
        )
    pakete = [
        *umgebung["dependencies"],  # type: ignore[misc]
        *lokal["dependencies"],
    ]
    geprueft = [p for p in pakete if not p.get("skip_reason")]
    funde = [f"{p['name']} {p['version']}: {v['id']}" for p in geprueft for v in p.get("vulns", [])]
    # Die eigenen Pakete von Feldblick liegen nicht auf PyPI und zählen nicht als übersprungen.
    uebersprungen = sorted(
        {
            p["name"]
            for p in pakete
            if p.get("skip_reason") and not p["name"].startswith("feldblick")
        }
        - {p["name"] for p in geprueft}
    )
    return len(geprueft), funde, uebersprungen


def npm_audit() -> tuple[int, dict[str, int]]:
    daten = _json(["pnpm", "audit", "--json"], WURZEL / "web")
    meta = daten["metadata"]
    return int(meta["totalDependencies"]), dict(meta["vulnerabilities"])  # type: ignore[index]


def main() -> None:
    anzahl, funde, uebersprungen = python_audit()
    npm_anzahl, npm_funde = npm_audit()
    stand = datetime.now(UTC).astimezone().strftime("%d.%m.%Y")
    text = [
        "# Prüfung auf bekannte Schwachstellen",
        "",
        f"Erzeugt mit `make audit` am {stand}. Das Ergebnis gilt für die Versionen in "
        "`uv.lock` und `pnpm-lock.yaml` zu diesem Zeitpunkt.",
        "",
        "| Bereich | Werkzeug | geprüfte Pakete | bekannte Schwachstellen |",
        "|---|---|---:|---:|",
        f"| Python | pip-audit | {anzahl} | {len(funde)} |",
        f"| Oberfläche | pnpm audit | {npm_anzahl} | {sum(npm_funde.values())} |",
        "",
        "PyTorch und torchvision wurden mit ihrer Version ohne die lokale Kennung `+cpu` geprüft.",
    ]
    if uebersprungen:
        text += [
            "",
            "Nicht auf PyPI und deshalb nicht geprüft sind " + ", ".join(uebersprungen) + ".",
        ]
    if funde:
        text += ["", "## Funde", "", *[f"- {f}" for f in funde]]
    ZIEL.write_text("\n".join(text) + "\n", encoding="utf-8")
    if funde or sum(npm_funde.values()):
        raise SystemExit("Bekannte Schwachstellen gefunden, siehe docs/sicherheit-audit.md")


if __name__ == "__main__":
    main()
