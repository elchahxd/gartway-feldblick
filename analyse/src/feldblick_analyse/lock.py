"""Modellsperre `deploy/modelle.lock` lesen und Gewichte prüfen.

Eine Zeile je Datei, Felder durch Tabulator getrennt: Modell, Aufgabe, Quelle,
Revision, Datei, SHA-256, Bytes, Lizenz und Zugang (`offen` oder `token`).
Zeilen mit `#` am Anfang sind Kommentare.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

FIELDS = ("model", "task", "source", "revision", "path", "sha256", "size", "license", "access")
# offen: wird immer geladen, token: nur mit HF_TOKEN, auswahl: nur wenn ausdrücklich genannt
ACCESS = ("offen", "token", "auswahl")


class ModelLockError(RuntimeError):
    """Gewichte fehlen oder weichen von der Modellsperre ab."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class LockedFile:
    model: str
    task: str
    source: str
    revision: str
    path: str
    sha256: str
    size: int
    license: str
    access: str

    @property
    def folder(self) -> str:
        return self.source.replace("/", "--")


def read_lock(path: Path) -> list[LockedFile]:
    entries: list[LockedFile] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != len(FIELDS):
            raise ValueError(f"Zeile {number} hat {len(parts)} statt {len(FIELDS)} Felder")
        values = dict(zip(FIELDS, parts, strict=True))
        if len(values["sha256"]) != 64 or values["access"] not in ACCESS:
            raise ValueError(f"Zeile {number} ist ungültig")
        entries.append(LockedFile(**{**values, "size": int(values["size"])}))  # type: ignore[arg-type]
    return entries


def by_model(entries: Iterable[LockedFile]) -> dict[str, list[LockedFile]]:
    grouped: dict[str, list[LockedFile]] = {}
    for entry in entries:
        grouped.setdefault(entry.model, []).append(entry)
    return grouped


def model_dir(root: Path, entries: list[LockedFile]) -> Path:
    return root / entries[0].folder


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(4 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def verify(root: Path, entries: Iterable[LockedFile]) -> list[str]:
    """Liefert die Abweichungen. Eine leere Liste bedeutet: alles wie gesperrt."""
    problems: list[str] = []
    for entry in entries:
        target = root / entry.folder / entry.path
        try:
            if not target.is_file():
                problems.append(f"{entry.model}: {entry.path} fehlt")
            elif target.stat().st_size != entry.size:
                problems.append(f"{entry.model}: {entry.path} hat eine andere Größe")
            elif sha256_file(target) != entry.sha256:
                problems.append(f"{entry.model}: {entry.path} hat eine abweichende Prüfsumme")
        except PermissionError:
            problems.append(f"{entry.model}: {entry.path} ist nicht lesbar")
    return problems


def exists(path: Path) -> bool:
    try:
        return path.is_file()
    except PermissionError:
        return False


def require(root: Path, entries: Iterable[LockedFile]) -> None:
    """Verweigert den Start, wenn eine Datei fehlt oder abweicht."""
    problems = verify(root, entries)
    if problems:
        raise ModelLockError(problems)
