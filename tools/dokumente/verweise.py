"""Prüft die internen Verweise aller versionierten Markdown-Dateien.

Geprüft werden Links und Bilder in Markdown, deren Ziel im Repository liegt, samt Anker auf
Überschriften, und Pfade in Backticks, die mit einem Ordner des Repositorys beginnen oder eine
Datei im Wurzelverzeichnis nennen. Pfade mit Platzhaltern wie `<Datum>`, `*` oder `…` und Pfade,
die erst im Betrieb entstehen, bleiben außen vor. Ausgabe ist je Befund eine Zeile mit Datei und
Zeile, der Rückgabewert ist 1, wenn ein Verweis ins Leere geht.
"""

from __future__ import annotations

import re
import subprocess
import sys
import unicodedata
from functools import cache
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]

# Versteckte Ordner außer .github gehören nicht zum Quellstand.
GEPRUEFTE_VERSTECKTE = (".github/",)


def ausgenommen(pfad: str) -> bool:
    if "node_modules/" in pfad:
        return True
    return pfad.startswith(".") and "/" in pfad and not pfad.startswith(GEPRUEFTE_VERSTECKTE)


LINK = re.compile(r"!?\[(?:[^\]\[]|\[[^\]]*\])*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
CODE = re.compile(r"`([^`\n]+)`")
UEBERSCHRIFT = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
ZAUN = re.compile(r"^\s*(```|~~~)")
HTML_ANKER = re.compile(r"<a\s+(?:name|id)=\"([^\"]+)\"")

# Wurzeln, unter denen ein Pfad in Backticks als Verweis auf das Repository gilt.
ORDNER = (
    "analyse/",
    "app/",
    "config/",
    "daten/",
    "deploy/",
    "docs/",
    "protokoll/",
    "tools/",
    "web/",
    ".github/",
)
PLATZHALTER = re.compile(r"[<>*{}$…|\[\]]|\s")
# Dateien und Ordner, die erst beim Bau, Test oder im Betrieb entstehen.
ERZEUGT = (
    "web/dist",
    "web/public/karten/",
    "web/test-results",
    "web/playwright-report",
    "docs/validierung/laeufe/",
    "docs/validierung/messung-gpu",
    "daten/demo/paket",
    "daten/geodaten/schutzgebiete/",
)


# Was `.gitignore` ausschließt, für einen Quellstand ohne git wie ein Archiv.
IGNORIERTE_NAMEN = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        "node_modules",
        "htmlcov",
        ".idea",
        ".vscode",
    }
)
IGNORIERTE_PFADE = frozenset(
    {
        "var",
        "modelle",
        "sicherungen",
        "web/dist",
        "web/coverage",
        "web/test-results",
        "web/playwright-report",
        "web/blob-report",
        "web/.vitest",
    }
)


def im_dateisystem() -> list[str]:
    gefunden: list[str] = []
    for ordner, unterordner, namen in WURZEL.walk():
        relativ = ordner.relative_to(WURZEL)
        unterordner[:] = [
            u
            for u in unterordner
            if u not in IGNORIERTE_NAMEN and (relativ / u).as_posix() not in IGNORIERTE_PFADE
        ]
        gefunden += [(relativ / n).as_posix() for n in namen]
    return gefunden


def versioniert() -> list[str]:
    if not (WURZEL / ".git").exists():
        return im_dateisystem()
    ausgabe = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],  # noqa: S607
        cwd=WURZEL,
        check=True,
        capture_output=True,
    ).stdout
    return [p for p in ausgabe.decode("utf-8").split("\0") if p]


@cache
def dateien() -> frozenset[str]:
    return frozenset(versioniert())


@cache
def ordner() -> frozenset[str]:
    gefunden: set[str] = set()
    for datei in dateien():
        teile = datei.split("/")[:-1]
        for i in range(1, len(teile) + 1):
            gefunden.add("/".join(teile[:i]))
    return frozenset(gefunden)


def vorhanden(pfad: str) -> bool:
    pfad = pfad.rstrip("/")
    return pfad in dateien() or pfad in ordner() or pfad == ""


def anker_aus(text: str) -> str:
    """Anker einer Überschrift nach der Regel von GitHub."""
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_~]", "", text).strip().lower()
    erlaubt = []
    for zeichen in text:
        kategorie = unicodedata.category(zeichen)
        if zeichen in " -" or kategorie[0] in "LN" or zeichen == "_":
            erlaubt.append(zeichen)
    return "".join(erlaubt).replace(" ", "-")


@cache
def anker(datei: str) -> frozenset[str]:
    gefunden: set[str] = set()
    zaehler: dict[str, int] = {}
    im_code = False
    for zeile in (WURZEL / datei).read_text(encoding="utf-8").splitlines():
        if ZAUN.match(zeile):
            im_code = not im_code
            continue
        if im_code:
            continue
        gefunden.update(HTML_ANKER.findall(zeile))
        treffer = UEBERSCHRIFT.match(zeile)
        if not treffer:
            continue
        basis = anker_aus(treffer.group(2))
        nummer = zaehler.get(basis, 0)
        zaehler[basis] = nummer + 1
        gefunden.add(basis if nummer == 0 else f"{basis}-{nummer}")
    return frozenset(gefunden)


def ziel_von(quelle: str, ziel: str) -> str:
    basis = Path(ziel.lstrip("/")) if ziel.startswith("/") else Path(quelle).parent / ziel
    teile: list[str] = []
    for teil in basis.parts:
        if teil == "..":
            if teile:
                teile.pop()
            else:
                return "../"
        elif teil != ".":
            teile.append(teil)
    return "/".join(teile)


def pruefe_link(quelle: str, ziel: str) -> str | None:
    if re.match(r"^[a-z][a-z0-9+.-]*:", ziel, re.IGNORECASE):
        return None
    pfad, _, sprung = ziel.partition("#")
    datei = quelle if not pfad else ziel_von(quelle, pfad)
    if datei.startswith("../"):
        return f"Verweis {ziel} führt aus dem Repository"
    if not vorhanden(datei):
        return f"Verweis {ziel} zeigt auf nichts"
    if (
        sprung
        and datei in dateien()
        and datei.endswith(".md")
        and sprung.lower() not in anker(datei)
    ):
        return f"Anker #{sprung} fehlt in {datei}"
    return None


WURZELDATEI = re.compile(r"[A-Z][A-Z_]*\.md|LICENSE|NOTICE|Makefile|compose(\.[a-z]+)?\.yml")


def pfad_in_code(inhalt: str) -> str | None:
    """Gibt den Pfad zurück, wenn der Inhalt eines Codestücks ein Verweis ins Repository ist."""
    inhalt = re.split(r"::|:\d", inhalt.strip())[0]
    if PLATZHALTER.search(inhalt) or "=" in inhalt or inhalt.startswith("-"):
        return None
    if inhalt.startswith(ORDNER):
        return None if inhalt.startswith(ERZEUGT) else inhalt
    if WURZELDATEI.fullmatch(inhalt):
        return inhalt
    return None


def pruefe_datei(datei: str) -> list[str]:
    befunde = []
    im_code = False
    for nummer, zeile in enumerate((WURZEL / datei).read_text(encoding="utf-8").splitlines(), 1):
        if ZAUN.match(zeile):
            im_code = not im_code
            continue
        if im_code:
            continue
        for ziel in LINK.findall(zeile):
            fehler = pruefe_link(datei, ziel)
            if fehler:
                befunde.append(f"{datei}:{nummer}: {fehler}")
        ohne_links = LINK.sub("", zeile)
        for inhalt in CODE.findall(ohne_links):
            pfad = pfad_in_code(inhalt)
            if pfad is None:
                continue
            if "/" not in pfad and vorhanden(ziel_von(datei, pfad)):
                continue
            if not vorhanden(pfad):
                befunde.append(f"{datei}:{nummer}: Pfad {pfad} gibt es nicht")
    return befunde


def main() -> int:
    markdown = sorted(p for p in dateien() if p.endswith(".md") and not ausgenommen(p))
    befunde = [b for datei in markdown for b in pruefe_datei(datei)]
    for befund in befunde:
        print(befund)
    print(f"{len(markdown)} Dokumente geprüft, {len(befunde)} Verweise ins Leere.")
    return 1 if befunde else 0


if __name__ == "__main__":
    sys.exit(main())
