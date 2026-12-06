"""Kopfzeilen für seitenweise Ausgabe: Gesamtzahl und Verweis auf die nächste Seite."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any

from fastapi import Request, Response
from pydantic import BeforeValidator
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

TOTAL_HEADER = "X-Total-Count"
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _iso_only(value: object) -> object:
    """Zeitpunkte nur im Format ISO 8601. Zahlen deutet Pydantic sonst als Unixzeit."""
    if isinstance(value, str) and _ISO_DATE.match(value):
        return value
    if isinstance(value, datetime):
        return value
    raise ValueError("iso_8601")


IsoDatetime = Annotated[datetime, BeforeValidator(_iso_only)]

# Obergrenze für offset, damit die Datenbank nie eine Zahl außerhalb von bigint erhält.
MAX_OFFSET = 1_000_000_000


async def total(db: AsyncSession, query: Select[Any]) -> int:
    """Zahl der Zeilen einer Abfrage ohne Sortierung und Seite."""
    count = await db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    return int(count or 0)


def page_headers(request: Request, response: Response, count: int, limit: int, offset: int) -> None:
    response.headers[TOTAL_HEADER] = str(count)
    if offset + limit < count:
        following = request.url.include_query_params(offset=offset + limit, limit=limit)
        target = following.path + ("?" + following.query if following.query else "")
        response.headers["Link"] = f'<{target}>; rel="next"'
