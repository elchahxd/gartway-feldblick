"""Prüft Skripte, Werkzeugaufrufe und Anleitungen auf Befehle, die Geheimnisse ausgeben.

Gesucht wird nach Befehlen, die alle Umgebungsvariablen oder die eingesetzten Werte einer
Konfiguration ausgeben und dabei Passwörter, Schlüssel und Zugangstoken zeigen:

- `docker compose … config` ohne `--no-interpolate`, auch über eine eigene Funktion wie
  `probe_compose config`,
- `env` ohne Befehl, `printenv`, `export -p` und `declare -p` ohne Namen,
- Ablaufverfolgung der Shell mit `set -x`, `set -o xtrace`, `bash -x` oder `sh -x`,
- in Python `print`, `pprint` oder ein Protokollaufruf mit `os.environ` als Ganzem.

Dazu kommen Befehlszeilen, die ein Geheimnis aus einer Variable tragen und damit in der
Prozessliste stehen: `-H` oder `--header` mit Authorization, Cookie, CSRF-Token oder
API-Schlüssel und `curl -u` mit Variable. Solche Kopfzeilen gehen über eine Datei oder die
Standardeingabe (`-H @-`).

Geprüft werden Shell-Skripte, Makefiles, YAML-Dateien wie Compose und Workflows, Dockerfiles,
Python-Dateien und Codeblöcke in Markdown. Kommentarzeilen zählen nicht. Die absichtlich
unsichere Beispieldatei der Tests liegt unter `app/tests/daten/ausgaben/` und bleibt außen
vor. Ausgabe ist je Befund eine Zeile mit Datei, Zeile und Grund, der Rückgabewert ist 1,
wenn es einen Befund gibt.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
BEISPIELE = "app/tests/daten/ausgaben/"
UEBERSPRUNGEN = {"node_modules", ".venv", ".git", "__pycache__", "dist", ".mypy_cache"}
SHELLARTIG = {".sh", ".bash", ".yml", ".yaml", ".mk"}
NAMEN = {"Makefile", "Dockerfile"}
ZAUN = re.compile(r"^\s*(```|~~~)\s*([\w-]*)")
SHELL_SPRACHEN = {"", "bash", "sh", "shell", "console", "zsh", "make", "yaml", "yml", "dockerfile"}

ANFANG = r"(?:^|[;&|(`]\s*|\$\(\s*|\brun:\s*|\bRUN\s+|^\s*-\s+)"
REGELN: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(?:docker[ -]compose|compose|\w+_compose)\b(?:(?![|;&]).)*?\sconfig\b(?![-/.])"
        ),
        "compose config ohne --no-interpolate setzt Geheimnisse aus .env ein",
    ),
    (
        re.compile(ANFANG + r"\s*env\s*(?:$|[|;&>)`])"),
        "env ohne Befehl gibt alle Umgebungsvariablen aus",
    ),
    (re.compile(ANFANG + r"\s*printenv\b"), "printenv gibt Umgebungsvariablen aus"),
    (re.compile(ANFANG + r"\s*export\s+-p\b"), "export -p gibt alle Variablen aus"),
    (
        re.compile(ANFANG + r"\s*declare\s+-[a-zA-Z]*p[a-zA-Z]*\s*(?:$|[|;&>)])"),
        "declare -p ohne Namen gibt alle Variablen aus",
    ),
    (
        re.compile(r"\bset\s+(?:-[a-wyzA-Z]*x[a-zA-Z]*|-o\s+xtrace)\b"),
        "Ablaufverfolgung zeigt eingesetzte Werte",
    ),
    (
        re.compile(r"(?:^|[;&|(]\s*|\brun:\s*)\s*(?:bash|sh)\s+-[a-wyzA-Z]*x"),
        "Ablaufverfolgung zeigt eingesetzte Werte",
    ),
    (
        re.compile(
            r"(?:\s-H|--header)\s*[\"']?(?:proxy-)?(?:authorization|cookie|x-csrf-token|x-api-key)"
            r"\s*:[^\"'\n]*\$",
            re.IGNORECASE,
        ),
        "Geheimnis in der Befehlszeile steht in der Prozessliste",
    ),
    (
        re.compile(r"\bcurl\b.*\s(?:-u|--user)\s*[\"']?[^\s\"']*\$"),
        "Geheimnis in der Befehlszeile steht in der Prozessliste",
    ),
]
PYTHON_REGEL = re.compile(
    r"\b(?:print|pprint|log\w*\.\w+|logger\.\w+|echo)\((?:[^()]|\([^()]*\))*"
    r"(?:os\.environ|dict\(os\.environ\))(?!\s*\.get|\s*\[|\w)"
)


def _ausnahme(zeile: str, grund: str) -> bool:
    return grund.startswith("compose config") and "--no-interpolate" in zeile


NACHKOMMENTAR = re.compile(r"\s+#(?![{!]).*$")


def _ohne_kommentar(zeile: str) -> str:
    """Zeile ohne Kommentar am Ende. Ein # in Anführungszeichen kann dabei mit wegfallen."""
    return NACHKOMMENTAR.sub("", zeile)


def _shell_zeilen(text: str) -> Iterator[tuple[int, str]]:
    for nummer, zeile in enumerate(text.splitlines(), start=1):
        if zeile.lstrip().startswith("#"):
            continue
        yield nummer, _ohne_kommentar(zeile)


def _markdown_zeilen(text: str) -> Iterator[tuple[int, str]]:
    im_block = False
    sprache = ""
    for nummer, zeile in enumerate(text.splitlines(), start=1):
        zaun = ZAUN.match(zeile)
        if zaun:
            im_block = not im_block
            sprache = zaun.group(2).lower() if im_block else ""
            continue
        if im_block and sprache in SHELL_SPRACHEN and not zeile.lstrip().startswith("#"):
            yield nummer, _ohne_kommentar(zeile)


def befunde_in(pfad: Path, text: str) -> list[tuple[int, str]]:
    """Zeile und Grund je Befund in einer Datei."""
    gefunden: list[tuple[int, str]] = []
    if pfad.suffix == ".py":
        for nummer, zeile in _shell_zeilen(text):
            if PYTHON_REGEL.search(zeile):
                gefunden.append((nummer, "os.environ als Ganzes wird ausgegeben"))
        return gefunden
    zeilen = _markdown_zeilen(text) if pfad.suffix == ".md" else _shell_zeilen(text)
    for nummer, zeile in zeilen:
        for muster, grund in REGELN:
            if muster.search(zeile) and not _ausnahme(zeile, grund):
                gefunden.append((nummer, grund))
                break
    return gefunden


def _geprueft(pfad: Path) -> bool:
    return (
        pfad.suffix in SHELLARTIG
        or pfad.suffix in {".py", ".md"}
        or pfad.name in NAMEN
        or pfad.name.startswith("Dockerfile")
    )


def dateien(wurzel: Path = WURZEL) -> Iterable[Path]:
    for pfad in sorted(wurzel.rglob("*")):
        teile = pfad.relative_to(wurzel).parts
        if any(t in UEBERSPRUNGEN for t in teile):
            continue
        if any(t.startswith(".") and t != ".github" for t in teile):
            continue
        relativ = pfad.relative_to(wurzel).as_posix()
        if relativ.startswith(BEISPIELE) or not pfad.is_file() or not _geprueft(pfad):
            continue
        yield pfad


def main(argumente: list[str]) -> int:
    ziele = [Path(a) for a in argumente] or list(dateien())
    anzahl = 0
    for pfad in ziele:
        text = pfad.read_text(encoding="utf-8", errors="replace")
        for nummer, grund in befunde_in(pfad, text):
            name = (
                pfad.resolve().relative_to(WURZEL)
                if pfad.resolve().is_relative_to(WURZEL)
                else pfad
            )
            print(f"{name}:{nummer}: {grund}")
            anzahl += 1
    if anzahl:
        print(f"{anzahl} Befehle können Geheimnisse ausgeben.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
