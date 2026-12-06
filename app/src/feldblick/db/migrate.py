"""Programmatischer Zugang zu den Alembic-Migrationen."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.util import CommandError

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def alembic_config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def upgrade(url: str, revision: str = "head") -> None:
    command.upgrade(alembic_config(url), revision)


def is_known(revision: str) -> bool:
    """Ob dieser Codestand die Revision des Schemas kennt."""
    script = ScriptDirectory.from_config(alembic_config("postgresql://"))
    try:
        return script.get_revision(revision) is not None
    except CommandError:
        return False


def upgrade_unless_newer(url: str, current: str | None) -> bool:
    """Migriert, außer die Datenbank trägt das Schema einer neueren Version.

    Migrationen erweitern nur und entfernen erst ein Release später. Eine vorige Version läuft
    deshalb auf dem Schema der neuen weiter, etwa nach einem Rückfall. Gibt zurück, ob migriert
    wurde.
    """
    if current is not None and not is_known(current):
        return False
    upgrade(url)
    return True


def downgrade(url: str, revision: str = "base") -> None:
    command.downgrade(alembic_config(url), revision)
