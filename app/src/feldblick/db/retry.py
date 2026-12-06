"""Wiederholung einer Schreibfolge nach einer Verklemmung in PostgreSQL.

Liefert ein Worker ein Ergebnis, während jemand dasselbe Foto neu bestimmen lässt, sperren
beide Seiten Foto und Auftrag in verschiedener Reihenfolge. PostgreSQL bricht dann eine Seite
mit dem Code 40P01 ab. Die abgebrochene Folge lässt sich gefahrlos wiederholen, weil die
Datenbank sie vollständig zurückgerollt hat.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

DEADLOCK = "40P01"
ATTEMPTS = 3


def is_deadlock(exc: BaseException) -> bool:
    """Ob die Ausnahme oder eine ihrer Ursachen eine Verklemmung meldet."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if getattr(current, "sqlstate", None) == DEADLOCK:
            return True
        current = getattr(current, "orig", None) or current.__cause__
    return False


async def after_deadlock[T](
    db: AsyncSession, action: Callable[[], Awaitable[T]], attempts: int = ATTEMPTS
) -> T:
    """Führt `action` aus und wiederholt sie nach einer Verklemmung mit kurzer Pause."""
    for attempt in range(1, attempts + 1):
        try:
            return await action()
        except DBAPIError as exc:
            if attempt == attempts or not is_deadlock(exc):
                raise
            await db.rollback()
            await asyncio.sleep(0.05 * attempt)
    raise AssertionError("unerreichbar")
