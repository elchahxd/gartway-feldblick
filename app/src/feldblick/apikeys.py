"""API-Schlüssel für die Schnittstelle.

Ein Schlüssel wird einmal angezeigt und nur als SHA-256 gespeichert. Er gehört zu
einem Konto, hat einen Namen, Projekte, Rechte (lesen, Aufträge anlegen), einen
Ablauf und eine eigene Begrenzung der Anfragen je Minute.
"""

from __future__ import annotations

import hashlib
import secrets
import time
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.accounts import roles_of
from feldblick.auth.sessions import Principal
from feldblick.config import utcnow
from feldblick.db.models import Account, ApiKey

PREFIX = "fbk_"
WINDOW = 60.0
SCOPES = ("lesen", "auftraege")


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


@dataclass(frozen=True)
class NewKey:
    key: ApiKey
    secret: str


def create(
    name: str,
    account_id: uuid.UUID,
    project_ids: list[uuid.UUID],
    scopes: list[str],
    expires_at: datetime | None,
    per_minute: int = 60,
) -> NewKey:
    """Erzeugt einen Schlüssel. Der Klartext existiert nur im Rückgabewert."""
    unknown = set(scopes) - set(SCOPES)
    if unknown or not scopes:
        raise ValueError("Erlaubte Rechte sind lesen und auftraege.")
    secret = PREFIX + secrets.token_urlsafe(32)
    key = ApiKey(
        id=uuid.uuid4(),
        name=name,
        key_hash=hash_key(secret),
        prefix=secret[: len(PREFIX) + 6],
        account_id=account_id,
        project_ids=[str(p) for p in project_ids],
        scopes=sorted(set(scopes)),
        rate_limit_per_minute=per_minute,
        expires_at=expires_at,
    )
    return NewKey(key, secret)


def default_expiry(days: int = 365) -> datetime:
    return utcnow() + timedelta(days=days)


async def lookup(session: AsyncSession, raw: str | None) -> tuple[ApiKey, Principal] | None:
    """Gültiger Schlüssel zum Klartext mit der Person dahinter, ohne Grund bei Ablehnung.

    Der Schlüssel gilt nur, solange sein Konto aktiv ist. Rollenwechsel wirken sofort."""
    if not raw or not raw.startswith(PREFIX) or len(raw) > 200:
        return None
    key = await session.scalar(select(ApiKey).where(ApiKey.key_hash == hash_key(raw)))
    if key is None or key.revoked_at is not None:
        return None
    if key.expires_at is not None and key.expires_at <= utcnow():
        return None
    owner = await session.get(Account, key.account_id)
    if owner is None or not owner.active:
        return None
    principal = Principal(
        account_id=owner.id,
        email=owner.email,
        display_name=owner.display_name,
        language=owner.language,
        roles=frozenset(await roles_of(session, owner.id)),
        via="api_key",
        api_key_id=key.id,
        scopes=frozenset(key.scopes),
        key_projects=frozenset(uuid.UUID(p) for p in key.project_ids),
    )
    return key, principal


class KeyLimiter:
    """Gleitendes Fenster von einer Minute je Schlüssel im Speicher des Prozesses."""

    def __init__(self) -> None:
        self.seen: dict[uuid.UUID, deque[float]] = {}

    def allow(self, key_id: uuid.UUID, per_minute: int) -> float | None:
        """None, wenn die Anfrage erlaubt ist, sonst die Wartezeit in Sekunden."""
        current = time.monotonic()
        stamps = self.seen.setdefault(key_id, deque())
        while stamps and current - stamps[0] > WINDOW:
            stamps.popleft()
        if len(stamps) >= per_minute:
            return max(1.0, WINDOW - (current - stamps[0]))
        stamps.append(current)
        return None


LIMITER = KeyLimiter()
