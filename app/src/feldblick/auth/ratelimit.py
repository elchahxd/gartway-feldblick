"""Begrenzung der Anmeldeversuche je Konto und Adresse."""

from __future__ import annotations

import hashlib
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import utcnow as now
from feldblick.db.models import LoginAttempt

WINDOW = timedelta(minutes=15)
MAX_PER_ACCOUNT = 5
MAX_PER_ADDRESS = 20


def _key(kind: str, value: str) -> str:
    return hashlib.sha256(f"{kind}:{value}".encode()).hexdigest()


def keys(email: str, address: str) -> tuple[str, str]:
    return _key("konto", email.strip().lower()), _key("adresse", address)


async def _failures(db: AsyncSession, key: str, *, reset_on_success: bool) -> int:
    since = now() - WINDOW
    last_success = None
    if reset_on_success:
        last_success = await db.scalar(
            select(func.max(LoginAttempt.attempted_at)).where(
                LoginAttempt.key_hash == key, LoginAttempt.success.is_(True)
            )
        )
    start = max(since, last_success) if last_success else since
    count = await db.scalar(
        select(func.count())
        .select_from(LoginAttempt)
        .where(
            LoginAttempt.key_hash == key,
            LoginAttempt.success.is_(False),
            LoginAttempt.attempted_at > start,
        )
    )
    return int(count or 0)


async def is_blocked(db: AsyncSession, email: str, address: str) -> bool:
    """Gesperrt nach 5 Fehlversuchen des Kontos seit seiner letzten Anmeldung oder 20 der Adresse.

    Eine gelungene Anmeldung setzt nur den Zähler des Kontos zurück. Sonst könnte jemand mit einem
    eigenen Konto den Zähler seiner Adresse immer wieder leeren und fremde Konten durchprobieren."""
    account_key, address_key = keys(email, address)
    if await _failures(db, account_key, reset_on_success=True) >= MAX_PER_ACCOUNT:
        return True
    return await _failures(db, address_key, reset_on_success=False) >= MAX_PER_ADDRESS


async def record_attempt(db: AsyncSession, email: str, address: str, success: bool) -> None:
    moment = now()
    for key in keys(email, address):
        db.add(LoginAttempt(key_hash=key, success=success, attempted_at=moment))
    await db.flush()
