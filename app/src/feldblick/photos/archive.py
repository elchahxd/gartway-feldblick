"""Entpacken von ZIP-Archiven mit Grenzen für Zahl, Größe, Verhältnis und Pfade."""

from __future__ import annotations

import stat
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from feldblick.errors import ArchiveRejectedError

MAX_ENTRIES = 2000
MAX_RATIO = 200


@dataclass(frozen=True)
class ArchiveEntry:
    name: str
    path: Path


def _safe_name(name: str) -> str | None:
    """Prüft einen Pfad im Archiv. Ordner und versteckte Dateien werden übersprungen."""
    if "\\" in name or name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        raise ArchiveRejectedError("pfad")
    parts = PurePosixPath(name).parts
    if any(part in ("..", "") for part in parts):
        raise ArchiveRejectedError("pfad")
    if name.endswith("/"):
        return None
    if parts[0] == "__MACOSX" or any(part.startswith(".") for part in parts):
        return None
    return parts[-1]


def extract(archive: Path, target: Path, max_file_bytes: int) -> Iterator[ArchiveEntry]:
    """Entpackt Datei für Datei in `target`. Bricht beim ersten Verstoß ab."""
    try:
        handle = zipfile.ZipFile(archive)
    except zipfile.BadZipFile:
        raise ArchiveRejectedError("defekt") from None
    with handle:
        infos = handle.infolist()
        if len(infos) > MAX_ENTRIES:
            raise ArchiveRejectedError("anzahl")
        total = 0
        checked: list[tuple[zipfile.ZipInfo, str]] = []
        for info in infos:
            name = _safe_name(info.filename)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ArchiveRejectedError("verweis")
            if name is None:
                continue
            if info.file_size > max_file_bytes:
                raise ArchiveRejectedError("groesse")
            if info.compress_size and info.file_size / info.compress_size > MAX_RATIO:
                raise ArchiveRejectedError("verhaeltnis")
            total += info.file_size
            if total > max_file_bytes * 4:
                raise ArchiveRejectedError("gesamtgroesse")
            checked.append((info, name))
        target.mkdir(parents=True, exist_ok=True)
        for index, (info, name) in enumerate(checked):
            out = target / f"{index:05d}"
            written = 0
            with handle.open(info) as source, out.open("wb") as sink:
                while chunk := source.read(1024 * 1024):
                    written += len(chunk)
                    if written > info.file_size or written > max_file_bytes:
                        raise ArchiveRejectedError("groesse")
                    sink.write(chunk)
            yield ArchiveEntry(name=name, path=out)
