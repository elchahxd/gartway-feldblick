"""Verwaltung: Protokoll der Änderungen mit Filtern und Export als CSV."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import Select, or_, select

from feldblick.db.models import Account, AuditEvent
from feldblick.server.deps import Access, DbSession, access

router = APIRouter(prefix="/api/v1/admin", tags=["Verwaltung"])

PAGE = 100
CSV_LIMIT = 50_000
# Tabellenprogramme werten Zellen mit diesen Anfangszeichen als Formel.
FORMULA = ("=", "+", "-", "@", "\t", "\r")


class AuditRow(BaseModel):
    id: int
    at: datetime
    actor: str
    actor_name: str | None
    action: str
    object_type: str
    object_id: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    request_id: str | None


class AuditPage(BaseModel):
    events: list[AuditRow]
    next_before: int | None
    actions: list[str]
    object_types: list[str]


def _filtered(
    action: str | None,
    object_type: str | None,
    actor: str | None,
    since: datetime | None,
    until: datetime | None,
) -> Select[AuditEvent, str, str]:
    statement = select(AuditEvent, Account.email, Account.display_name).outerjoin(
        Account, Account.id == AuditEvent.actor_id
    )
    if action:
        statement = statement.where(AuditEvent.action == action)
    if object_type:
        statement = statement.where(AuditEvent.object_type == object_type)
    if actor:
        pattern = f"%{actor.strip()}%"
        statement = statement.where(
            or_(
                Account.email.ilike(pattern),
                Account.display_name.ilike(pattern),
                AuditEvent.actor_label.ilike(pattern),
            )
        )
    if since:
        statement = statement.where(AuditEvent.at >= since)
    if until:
        statement = statement.where(AuditEvent.at < until)
    return statement


def _row(event: AuditEvent, email: str | None, name: str | None) -> AuditRow:
    return AuditRow(
        id=event.id,
        at=event.at,
        actor=email or event.actor_label,
        actor_name=name,
        action=event.action,
        object_type=event.object_type,
        object_id=event.object_id,
        before=event.before,
        after=event.after,
        request_id=event.request_id,
    )


@router.get("/audit", dependencies=[access(Access.ADMIN)])
async def audit_log(
    db: DbSession,
    action: str | None = None,
    object_type: str | None = None,
    actor: str | None = Query(default=None, max_length=120),
    since: datetime | None = None,
    until: datetime | None = None,
    before: int | None = Query(default=None, ge=1),
) -> AuditPage:
    """Neueste Einträge zuerst, seitenweise über die Kennung des letzten Eintrags."""
    statement = _filtered(action, object_type, actor, since, until)
    if before is not None:
        statement = statement.where(AuditEvent.id < before)
    events = (await db.execute(statement.order_by(AuditEvent.id.desc()).limit(PAGE + 1))).all()
    actions = (
        await db.scalars(select(AuditEvent.action).distinct().order_by(AuditEvent.action))
    ).all()
    types = (
        await db.scalars(select(AuditEvent.object_type).distinct().order_by(AuditEvent.object_type))
    ).all()
    page = events[:PAGE]
    return AuditPage(
        events=[_row(e, email, name) for e, email, name in page],
        next_before=page[-1][0].id if len(events) > PAGE else None,
        actions=list(actions),
        object_types=list(types),
    )


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, dict | list):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    elif isinstance(value, datetime):
        text = value.isoformat()
    else:
        text = str(value)
    return "'" + text if text.startswith(FORMULA) else text


@router.get("/audit.csv", dependencies=[access(Access.ADMIN)])
async def audit_csv(
    db: DbSession,
    action: str | None = None,
    object_type: str | None = None,
    actor: str | None = Query(default=None, max_length=120),
    since: datetime | None = None,
    until: datetime | None = None,
) -> StreamingResponse:
    """Dieselben Filter als CSV in UTF-8, höchstens 50 000 Zeilen, älteste zuerst."""
    statement = (
        _filtered(action, object_type, actor, since, until).order_by(AuditEvent.id).limit(CSV_LIMIT)
    )
    events = (await db.execute(statement)).all()
    header = ["id", "zeit", "wer", "aktion", "objektart", "objekt", "vorher", "nachher", "anfrage"]

    async def lines() -> AsyncIterator[str]:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\r\n")
        writer.writerow(header)
        yield buffer.getvalue()
        for event, email, _name in events:
            buffer.seek(0)
            buffer.truncate()
            writer.writerow(
                [
                    _cell(v)
                    for v in (
                        event.id,
                        event.at,
                        email or event.actor_label,
                        event.action,
                        event.object_type,
                        event.object_id,
                        event.before,
                        event.after,
                        event.request_id,
                    )
                ]
            )
            yield buffer.getvalue()

    return StreamingResponse(
        lines(),
        media_type="text/csv; charset=utf-8",
        headers={"content-disposition": 'attachment; filename="protokoll.csv"'},
    )
