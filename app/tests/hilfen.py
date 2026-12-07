"""Hilfen für Tests mit der HTTP-Schnittstelle."""

from __future__ import annotations

import socket
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from feldblick import apikeys
from feldblick.accounts import create_account
from feldblick.auth.sessions import COOKIE_NAME, create_session, csrf_token
from feldblick.config import Settings, parse_settings
from feldblick.db import session as db_session
from feldblick.db.models import Account, AccountRole, Project, ProjectMember, Role
from feldblick.server.app import create_app

PASSWORT = "testpasswort-lang-genug"

BASIS = {
    "APP_URL": "https://test",
    "DATABASE_URL": "postgresql://feldblick:feldblick@localhost/unbenutzt",
    "SESSION_SECRET": "x" * 48,
    "DATA_DIR": "/tmp/feldblick-tests",
    "LLM_BASE_URL": "http://127.0.0.1:9/v1",
    "LLM_MODEL": "simulator",
    "LLM_CONTEXT_TOKENS": "8192",
    "REQUEST_LIMIT_PER_MINUTE": "0",
}


def einstellungen(**abweichungen: str) -> Settings:
    return parse_settings(BASIS | abweichungen, resolver=lambda _h: [])


def baue_app(settings: Settings | None = None) -> FastAPI:
    return create_app(settings or einstellungen(), manage_database=False)


@asynccontextmanager
async def client_fuer(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as client:
        yield client


async def konto(email: str, rollen: list[Role], passwort: str = PASSWORT) -> Account:
    """Konto mit genau den angegebenen Rollen."""
    async with db_session.session_scope() as session:
        account = await create_account(session, email, email, passwort, Role.CONTRIBUTOR)
        await session.execute(
            AccountRole.__table__.delete().where(AccountRole.account_id == account.id)
        )
        for rolle in rollen:
            session.add(AccountRole(account_id=account.id, role=rolle))
        await session.flush()
        return account


async def projekt(name: str, mitglieder: list[Account]) -> Project:
    async with db_session.session_scope() as session:
        project = Project(name=name, default_license="CC-BY-4.0")
        session.add(project)
        await session.flush()
        for account in mitglieder:
            session.add(ProjectMember(project_id=project.id, account_id=account.id))
        await session.flush()
        return project


async def sitzung(app: FastAPI, account: Account) -> dict[str, str]:
    """Meldet ein Konto ohne Passwortprüfung an und liefert Cookie und CSRF-Kopfzeile."""
    settings: Settings = app.state.settings
    async with db_session.session_scope() as session:
        merged = await session.merge(account)
        token = await create_session(session, settings, merged, None)
    return {"Cookie": f"{COOKIE_NAME}={token}", "X-CSRF-Token": csrf_token(settings, token)}


async def schluessel(
    account: Account,
    projekte: list[uuid.UUID],
    rechte: list[str],
    per_minute: int = 1000,
    tage: int | None = 30,
) -> dict[str, str]:
    async with db_session.session_scope() as session:
        new = apikeys.create(
            "test",
            account.id,
            projekte,
            rechte,
            apikeys.default_expiry(tage) if tage else None,
            per_minute,
        )
        session.add(new.key)
    return {"X-Api-Key": new.secret}


def freier_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])
