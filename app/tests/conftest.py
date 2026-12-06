"""Gemeinsame Testumgebung mit echter PostgreSQL-Datenbank (PostGIS, pgvector)."""

from __future__ import annotations

import asyncio
import os
import secrets
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import asyncpg
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import external
from feldblick.config import hash_token
from feldblick.db import migrate
from feldblick.db import session as db_session
from feldblick.db.models import Role

from .hilfen import baue_app, einstellungen, konto, projekt, sitzung
from .worker_hilfen import TOKEN, Anlage

TEST_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://feldblick:feldblick@localhost:5432/feldblick_test"
)


def _plain(url: str) -> str:
    return "postgresql://" + url.split("://", 1)[1]


def _with_db(url: str, name: str) -> str:
    return url.rsplit("/", 1)[0] + "/" + name


async def _admin(statement: str) -> None:
    conn = await asyncpg.connect(_plain(_with_db(TEST_URL, "postgres")))
    try:
        await conn.execute(statement)
    finally:
        await conn.close()


def create_database() -> tuple[str, str]:
    name = "fb_test_" + secrets.token_hex(4)
    asyncio.run(_admin(f'CREATE DATABASE "{name}"'))
    url = "postgresql+asyncpg://" + _with_db(TEST_URL, name).split("://", 1)[1]
    return name, url


def drop_database(name: str) -> None:
    asyncio.run(_admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


class KeinNetz(httpx.AsyncBaseTransport):
    """Das Testpaket spricht nie mit echten Diensten. Tests setzen eigene Attrappen ein."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Im Testpaket gibt es kein Netz", request=request)


@pytest.fixture(autouse=True)
def kein_netz() -> Iterator[None]:
    vorher = external.TRANSPORT
    external.TRANSPORT = KeinNetz()
    yield
    external.TRANSPORT = vorher


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    name, url = create_database()
    migrate.upgrade(url)
    yield url
    drop_database(name)


TABLES_SQL = """
SELECT tablename FROM pg_tables
WHERE schemaname = 'public' AND tablename NOT IN ('alembic_version', 'spatial_ref_sys')
"""


@pytest.fixture
async def db(database_url: str) -> AsyncIterator[None]:
    """Leere Datenbank je Test."""
    engine = db_session.configure(database_url, pool_size=5)
    async with engine.begin() as conn:
        tables = [r[0] for r in (await conn.execute(text(TABLES_SQL))).all()]
        await conn.execute(text("SET session_replication_role = replica"))
        await conn.execute(text(f"TRUNCATE {', '.join(tables)} CASCADE"))
        await conn.execute(text("SET session_replication_role = DEFAULT"))
    yield
    await db_session.dispose()


@pytest.fixture
async def session(db: None) -> AsyncIterator[AsyncSession]:
    async with db_session.factory()() as s:
        yield s


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    """Anwendung mit Worker-Token, Projekt und angemeldeter Person."""
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings)
    person = await konto("auftraege@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Aufträge", [person])
    kopf = await sitzung(app, person)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return Anlage(app, settings, kopf, eigenes.id, transport)
