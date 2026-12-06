"""Datenbankverbindung mit SQLAlchemy (async) und asyncpg."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

_engine: AsyncEngine | None = None
_factory: async_sessionmaker[AsyncSession] | None = None


def create_engine(url: str, pool_size: int = 10) -> AsyncEngine:
    return create_async_engine(
        url,
        pool_size=pool_size,
        max_overflow=5,
        pool_pre_ping=True,
        connect_args={"server_settings": {"timezone": "UTC"}},
    )


def configure(url: str, pool_size: int = 10) -> AsyncEngine:
    """Richtet Engine und Sitzungsfabrik des Prozesses ein."""
    global _engine, _factory
    _engine = create_engine(url, pool_size)
    _factory = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def engine() -> AsyncEngine:
    if _engine is None:
        raise RuntimeError("Datenbank ist nicht eingerichtet")
    return _engine


async def ping() -> bool:
    """Ob die Datenbank eine einfache Abfrage beantwortet."""
    from sqlalchemy import text

    try:
        async with engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        return False
    return True


async def schema_revision() -> str | None:
    """Revision des Schemas laut `alembic_version`, None bei einer leeren Datenbank."""
    from sqlalchemy import text

    async with engine().connect() as conn:
        if not await conn.scalar(text("SELECT to_regclass('alembic_version') IS NOT NULL")):
            return None
        revision: str | None = await conn.scalar(
            text("SELECT version_num FROM alembic_version LIMIT 1")
        )
    return revision


def factory() -> async_sessionmaker[AsyncSession]:
    if _factory is None:
        raise RuntimeError("Datenbank ist nicht eingerichtet")
    return _factory


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Sitzung mit Commit am Ende und Rollback bei Fehlern."""
    async with factory()() as session:
        try:
            yield session
            await session.commit()
        except BaseException:
            await session.rollback()
            raise


async def dispose() -> None:
    global _engine, _factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _factory = None
