"""Serverseitige Sitzungen, CSRF-Token und die angemeldete Person."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.accounts import roles_of
from feldblick.config import Settings, utcnow
from feldblick.db.models import Account, Role, Session

COOKIE_NAME = "feldblick_sitzung"
CSRF_HEADER = "x-csrf-token"
TOUCH_INTERVAL = timedelta(seconds=60)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def csrf_token(settings: Settings, session_token: str) -> str:
    """CSRF-Token, abgeleitet aus der Sitzungskennung. Es wird nicht gespeichert."""
    key = settings.session_secret.get_secret_value().encode()
    return hmac.new(key, b"csrf:" + session_token.encode(), hashlib.sha256).hexdigest()


def csrf_valid(settings: Settings, session_token: str, presented: str | None) -> bool:
    if not presented:
        return False
    return hmac.compare_digest(csrf_token(settings, session_token), presented)


@dataclass(frozen=True)
class Principal:
    """Angemeldete Person, über eine Sitzung oder einen API-Schlüssel."""

    account_id: uuid.UUID
    email: str
    display_name: str
    language: str
    roles: frozenset[Role]
    via: Literal["session", "api_key"]
    session_token: str | None = None
    api_key_id: uuid.UUID | None = None
    scopes: frozenset[str] = field(default_factory=frozenset)
    key_projects: frozenset[uuid.UUID] | None = None

    def has(self, role: Role) -> bool:
        return role in self.roles

    @property
    def is_admin(self) -> bool:
        return Role.ADMIN in self.roles


async def create_session(
    db: AsyncSession, settings: Settings, account: Account, previous_token: str | None
) -> str:
    """Legt eine neue Sitzung mit neuer Kennung an und entfernt eine mitgebrachte alte."""
    if previous_token:
        await db.execute(delete(Session).where(Session.id_hash == digest(previous_token)))
    token = secrets.token_urlsafe(32)
    moment = utcnow()
    db.add(
        Session(
            id_hash=digest(token),
            account_id=account.id,
            created_at=moment,
            last_seen_at=moment,
            expires_at=moment + timedelta(hours=settings.session_max_hours),
        )
    )
    account.last_login_at = moment
    await db.flush()
    return token


async def resolve_session(
    db: AsyncSession, settings: Settings, token: str, moment: datetime | None = None
) -> Principal | None:
    """Liefert die angemeldete Person oder None bei unbekannter oder abgelaufener Sitzung."""
    current = moment or utcnow()
    row = await db.get(Session, digest(token))
    if row is None:
        return None
    idle_limit = row.last_seen_at + timedelta(minutes=settings.session_idle_minutes)
    if current >= row.expires_at or current >= idle_limit:
        await db.delete(row)
        await db.flush()
        return None
    account = await db.scalar(select(Account).where(Account.id == row.account_id))
    if account is None or not account.active:
        await db.delete(row)
        await db.flush()
        return None
    if current - row.last_seen_at >= TOUCH_INTERVAL:
        row.last_seen_at = current
    return Principal(
        account_id=account.id,
        email=account.email,
        display_name=account.display_name,
        language=account.language,
        roles=frozenset(await roles_of(db, account.id)),
        via="session",
        session_token=token,
        scopes=frozenset({"lesen", "auftraege"}),
    )


async def end_session(db: AsyncSession, token: str) -> None:
    await db.execute(delete(Session).where(Session.id_hash == digest(token)))


async def end_all_sessions(db: AsyncSession, account_id: uuid.UUID) -> None:
    await db.execute(delete(Session).where(Session.account_id == account_id))
