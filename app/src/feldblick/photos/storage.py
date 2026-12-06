"""Inhaltsadressierte Ablage unter DATA_DIR.

Originale liegen unter `originale/ab/cd/<sha256>`, abgeleitete Dateien eines
Fotos unter `abgeleitet/<sha256>/`, Berichte als PDF unter `berichte/ab/<sha256>`.
Pfade entstehen nur aus Prüfsummen und festen Namen, nie aus Eingaben.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path

_HEX = re.compile(r"^[0-9a-f]{64}$")
_NAME = re.compile(r"^[a-z0-9_.-]{1,80}$")


class Storage:
    def __init__(self, root: Path) -> None:
        self.root = root

    @property
    def tmp(self) -> Path:
        path = self.root / "tmp"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def original_path(self, key: str) -> Path:
        if not _HEX.match(key):
            raise ValueError("ungültiger Schlüssel")
        return self.root / "originale" / key[:2] / key[2:4] / key

    def derived_dir(self, key: str) -> Path:
        if not _HEX.match(key):
            raise ValueError("ungültiger Schlüssel")
        return self.root / "abgeleitet" / key

    def derived_path(self, key: str, name: str) -> Path:
        parts = name.split("/")
        if not all(_NAME.match(p) and p not in {".", ".."} for p in parts):
            raise ValueError("ungültiger Name")
        return self.derived_dir(key).joinpath(*parts)

    def report_path(self, key: str) -> Path:
        if not _HEX.match(key):
            raise ValueError("ungültiger Schlüssel")
        return self.root / "berichte" / key[:2] / key

    def store_original(self, source: Path) -> str:
        """Verschiebt eine Datei in die Ablage und liefert ihren SHA-256-Schlüssel."""
        key = sha256_file(source)
        _move(source, self.original_path(key))
        return key

    def store_report(self, source: Path, key: str) -> None:
        """Verschiebt einen Bericht mit bekannter Prüfsumme in die Ablage."""
        _move(source, self.report_path(key))

    def new_temp(self, suffix: str = "") -> Path:
        handle, name = tempfile.mkstemp(dir=self.tmp, suffix=suffix)
        os.close(handle)
        return Path(name)

    def remove_derived(self, key: str) -> None:
        shutil.rmtree(self.derived_dir(key), ignore_errors=True)


def _move(source: Path, target: Path) -> None:
    if target.exists():
        source.unlink(missing_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(source, target)
    target.chmod(0o640)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
