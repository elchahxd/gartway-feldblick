"""Konten über die Kommandozeile anlegen."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import select
from typer.testing import CliRunner

from feldblick.accounts import implied_roles, normalize_email, parse_role
from feldblick.cli import app
from feldblick.config import override_settings
from feldblick.db import session as db_session
from feldblick.db.models import Account, AccountRole, Role


@pytest.fixture
def umgebung(database_url: str, db: None) -> Iterator[None]:
    alt = dict(os.environ)
    os.environ.update(
        {
            "APP_URL": "http://localhost:8000",
            "DATABASE_URL": database_url,
            "SESSION_SECRET": "s" * 40,
            "DATA_DIR": "/tmp/feldblick-test",
            "LLM_BASE_URL": "http://127.0.0.1:9/v1",
            "LLM_MODEL": "simulator",
            "LLM_CONTEXT_TOKENS": "8192",
            "FELDBLICK_PASSWORT": "ein-langes-testpasswort",
        }
    )
    override_settings(None)
    yield
    os.environ.clear()
    os.environ.update(alt)
    override_settings(None)


def test_rollen() -> None:
    assert parse_role("Begutachtung") is Role.REVIEWER
    assert implied_roles(Role.MANAGER) == {Role.CONTRIBUTOR, Role.REVIEWER, Role.MANAGER}
    with pytest.raises(ValueError, match="Unbekannte Rolle"):
        parse_role("chef")
    assert normalize_email(" Person@Example.ORG ") == "person@example.org"
    with pytest.raises(ValueError, match="ungültig"):
        normalize_email("kein-at")


@pytest.mark.db
async def test_konto_anlegen_ueber_kommandozeile(umgebung: None, database_url: str) -> None:
    import asyncio

    ergebnis = await asyncio.to_thread(
        CliRunner().invoke,
        app,
        ["konto", "anlegen", "--email", "Leitung@Example.org", "--rolle", "projektleitung"],
    )
    assert ergebnis.exit_code == 0, ergebnis.output
    assert "leitung@example.org" in ergebnis.output
    db_session.configure(database_url)
    async with db_session.factory()() as session:
        konto = await session.scalar(select(Account).where(Account.email == "leitung@example.org"))
        assert konto is not None
        assert konto.password_hash.startswith("$argon2id$")
        rollen = set(
            await session.scalars(
                select(AccountRole.role).where(AccountRole.account_id == konto.id)
            )
        )
        assert rollen == {Role.CONTRIBUTOR, Role.REVIEWER, Role.MANAGER}
    doppelt = await asyncio.to_thread(
        CliRunner().invoke,
        app,
        ["konto", "anlegen", "--email", "leitung@example.org", "--rolle", "erfassung"],
    )
    assert doppelt.exit_code == 2
    assert "besteht bereits" in doppelt.output
