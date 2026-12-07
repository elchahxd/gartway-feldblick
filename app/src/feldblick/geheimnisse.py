"""Legt die Geheimnisse für den Betrieb in Containern an.

Jedes Geheimnis steht in einer eigenen Datei, die Dienste lesen sie über `NAME_FILE`. Eine
vorhandene Datei bleibt unverändert, ein zweiter Lauf ändert also nichts. Neue Dateien und ein
neuer Ordner sind nur für den Eigentümer und seine Gruppe lesbar, unabhängig von der umask des
Prozesses. Die Gruppe braucht etwa die Datenbank, die ihr Passwort aus der Datei liest. Einen
vorhandenen Ordner und vorhandene Dateien verwaltet der Betrieb, ihre Rechte bleiben, wie sie
sind. Die Werte erscheinen nie auf der Konsole.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from urllib.parse import quote

from feldblick.config import hash_token


def _write(target: Path, name: str, value: str) -> bool:
    path = target / name
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    except FileExistsError:
        return False
    # Die umask kann beim Anlegen Rechte der Gruppe wegnehmen, fchmod setzt sie danach genau.
    os.fchmod(handle, 0o640)
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(value + "\n")
    return True


def _read(target: Path, name: str) -> str:
    return (target / name).read_text(encoding="utf-8").strip()


def create(target: Path, *, host: str = "db", database: str = "feldblick") -> list[str]:
    """Legt fehlende Geheimnisse an und liefert die Namen der neuen Dateien."""
    new_directory = not target.exists()
    target.mkdir(mode=0o750, parents=True, exist_ok=True)
    if new_directory:
        target.chmod(0o750)
    created = []
    if _write(target, "postgres_passwort", secrets.token_urlsafe(32)):
        created.append("postgres_passwort")
    password = quote(_read(target, "postgres_passwort"), safe="")
    url = f"postgresql://feldblick:{password}@{host}:5432/{database}"
    if _write(target, "database_url", url):
        created.append("database_url")
    if _write(target, "session_secret", secrets.token_urlsafe(48)):
        created.append("session_secret")
    if _write(target, "worker_token", "fbw_" + secrets.token_urlsafe(32)):
        created.append("worker_token")
    if _write(target, "worker_tokens", hash_token(_read(target, "worker_token"))):
        created.append("worker_tokens")
    return created
