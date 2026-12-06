"""Version und Commit der laufenden Anwendung für den Systemstatus."""

from __future__ import annotations

import os
import re
from functools import cache
from pathlib import Path

from feldblick import __version__

ROOT = Path(__file__).resolve().parents[3]
_SHA = re.compile(r"^[0-9a-f]{40}$")
# Abbilder tragen den Commit aus FELDBLICK_COMMIT, meist in der Kurzform von git.
_KURZ = re.compile(r"^[0-9a-f]{7,40}$")
_VERSION = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}$")


def _from_git(root: Path) -> str | None:
    """Liest den Commit ohne Aufruf von git aus `.git/HEAD` und den Verweisen."""
    git = root / ".git"
    if git.is_file():
        pointer = git.read_text(encoding="utf-8").strip()
        if not pointer.startswith("gitdir:"):
            return None
        git = (root / pointer.removeprefix("gitdir:").strip()).resolve()
    head = git / "HEAD"
    if not head.exists():
        return None
    content = head.read_text(encoding="utf-8").strip()
    if _SHA.match(content):
        return content
    if not content.startswith("ref:"):
        return None
    ref = content.removeprefix("ref:").strip()
    common = git
    commondir = git / "commondir"
    if commondir.exists():
        common = (git / commondir.read_text(encoding="utf-8").strip()).resolve()
    for base in (git, common):
        loose = base / ref
        if loose.exists():
            value = loose.read_text(encoding="utf-8").strip()
            return value if _SHA.match(value) else None
    packed = common / "packed-refs"
    if packed.exists():
        for line in packed.read_text(encoding="utf-8").splitlines():
            parts = line.split(" ")
            if len(parts) == 2 and parts[1] == ref and _SHA.match(parts[0]):
                return parts[0]
    return None


@cache
def commit() -> str | None:
    """Commit der laufenden Fassung.

    Reihenfolge: FELDBLICK_COMMIT (setzt der Bau des Abbilds aus .env), dann COMMIT_SHA für
    ältere Aufrufe, dann das Git-Verzeichnis des Quellbaums. Werte, die kein Commit sind, etwa
    die Voreinstellung „unbekannt“, zählen als nicht gesetzt.
    """
    for name in ("FELDBLICK_COMMIT", "COMMIT_SHA"):
        value = os.environ.get(name, "").strip().lower()
        if _KURZ.match(value):
            return value
    try:
        return _from_git(ROOT)
    except OSError:
        return None


@cache
def version() -> str:
    """Version aus FELDBLICK_VERSION (setzt der Bau des Abbilds), sonst die des Pakets."""
    value = os.environ.get("FELDBLICK_VERSION", "").strip()
    if _VERSION.match(value):
        return value
    return __version__
