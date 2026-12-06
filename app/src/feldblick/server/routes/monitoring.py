"""Überwachung: Kennzahlen für Prometheus und bestehende Störungen."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import or_, select

from feldblick.db.models import AlertState
from feldblick.jobs import queue
from feldblick.monitoring import metrics as monitoring_metrics
from feldblick.server.deps import Access, ApiScope, AppSettings, DbSession, access

router = APIRouter(tags=["Betrieb"])

RECENT = timedelta(days=7)


@router.get(
    "/metrics",
    dependencies=[access(Access.ADMIN, ApiScope.READ)],
    response_class=PlainTextResponse,
    responses={200: {"content": {"text/plain": {}}, "description": "Textformat von Prometheus"}},
)
async def prometheus(db: DbSession, settings: AppSettings) -> PlainTextResponse:
    """Kennzahlen des Betriebs. Prometheus fragt mit einem API-Schlüssel der Administration als
    Bearer-Token ab."""
    now = await queue.db_now(db)
    return PlainTextResponse(
        await monitoring_metrics.render(db, settings, now),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


class AlertView(BaseModel):
    key: str
    code: str
    active: bool
    severity: str
    text_de: str
    text_en: str
    first_at: datetime
    last_seen_at: datetime
    notified_at: datetime | None
    resolved_at: datetime | None


class AlertOverview(BaseModel):
    alerts: list[AlertView]
    email: bool
    webhook: bool


@router.get("/api/v1/operations/alerts", dependencies=[access(Access.ADMIN)])
async def alerts(db: DbSession, settings: AppSettings) -> AlertOverview:
    """Bestehende Störungen und die in den letzten sieben Tagen behobenen, neueste zuerst."""
    now = await queue.db_now(db)
    rows = await db.scalars(
        select(AlertState)
        .where(or_(AlertState.active, AlertState.resolved_at >= now - RECENT))
        .order_by(AlertState.active.desc(), AlertState.last_seen_at.desc())
    )
    return AlertOverview(
        alerts=[
            AlertView(
                key=s.key,
                code=s.code,
                active=s.active,
                severity=str((s.details or {}).get("schwere", "warnung")),
                text_de=str((s.details or {}).get("de", s.code)),
                text_en=str((s.details or {}).get("en", s.code)),
                first_at=s.first_at,
                last_seen_at=s.last_seen_at,
                notified_at=s.notified_at,
                resolved_at=s.resolved_at,
            )
            for s in rows
        ],
        email=bool(settings.alert_emails and settings.smtp_host),
        webhook=bool(settings.alert_webhook_url),
    )
