"""Webhooks je Projekt: anlegen, auflisten, entfernen, testen und Zustellungen einsehen."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from feldblick import audit, webhooks
from feldblick.db.models import Webhook, WebhookDelivery
from feldblick.errors import NotFoundError, PermissionDeniedError
from feldblick.server.deps import (
    Access,
    ApiScope,
    AppSettings,
    CurrentPrincipal,
    DbSession,
    access,
    one_time_secret,
    require_project,
)

router = APIRouter(prefix="/api/v1", tags=["Webhooks"])

Event = Literal["job.succeeded", "job.failed", "job.cancelled"]
EVENTS: tuple[Event, ...] = ("job.succeeded", "job.failed", "job.cancelled")
WEBHOOK_CREATE = "webhook.anlegen"
WEBHOOK_DELETE = "webhook.entfernen"


class WebhookCreate(BaseModel):
    url: str = Field(
        min_length=8, max_length=500, description="HTTPS-Adresse auf einem Host aus WEBHOOK_HOSTS"
    )
    events: list[Event] = Field(default_factory=lambda: list(EVENTS), min_length=1)


class WebhookInfo(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    url: str
    events: list[str]
    active: bool
    created_at: datetime


class WebhookCreated(WebhookInfo):
    secret: str = Field(description="Geheimnis für die Signatur. Erscheint nur in dieser Antwort.")


class DeliveryInfo(BaseModel):
    id: uuid.UUID
    event: str
    attempts: int
    status_code: int | None
    error: str | None
    duration_ms: int | None
    delivered_at: datetime | None
    created_at: datetime
    payload: dict[str, object]


async def _project(project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> None:
    """Prüft das Projekt vor dem Inhalt, damit fremde Projekte immer 403 ergeben."""
    await require_project(db, principal, project_id)


def _info(hook: Webhook) -> WebhookInfo:
    return WebhookInfo(
        id=hook.id,
        project_id=hook.project_id,
        url=hook.url,
        events=[str(e) for e in hook.events],
        active=hook.active,
        created_at=hook.created_at,
    )


async def _own(db: DbSession, principal: CurrentPrincipal, webhook_id: uuid.UUID) -> Webhook:
    hook = await db.get(Webhook, webhook_id)
    if hook is None:
        raise NotFoundError()
    await require_project(db, principal, hook.project_id)
    if hook.account_id != principal.account_id and not principal.is_admin:
        raise PermissionDeniedError("webhook")
    return hook


@router.post(
    "/projects/{project_id}/webhooks",
    status_code=201,
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS), Depends(_project)],
)
async def create_webhook(
    project_id: uuid.UUID,
    body: WebhookCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
) -> WebhookCreated:
    """Legt einen Webhook an. Das Geheimnis für die Signatur steht nur in dieser Antwort."""
    url = webhooks.check_url(settings, body.url)
    hook = Webhook(
        account_id=principal.account_id,
        project_id=project_id,
        url=url,
        events=sorted(set(body.events)),
    )
    db.add(hook)
    await db.flush()
    await db.refresh(hook)
    await audit.record(
        db,
        actor=principal.account_id,
        action=WEBHOOK_CREATE,
        object_type="webhook",
        object_id=hook.id,
        after={"url": url, "events": hook.events, "project_id": str(project_id)},
    )
    info = _info(hook)
    one_time_secret(info)
    return WebhookCreated(**info.model_dump(), secret=webhooks.secret(settings, hook.id))


@router.get(
    "/projects/{project_id}/webhooks",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
)
async def list_webhooks(
    project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> list[WebhookInfo]:
    """Eigene Webhooks im Projekt, für die Administration alle."""
    await require_project(db, principal, project_id)
    query = select(Webhook).where(Webhook.project_id == project_id)
    if not principal.is_admin:
        query = query.where(Webhook.account_id == principal.account_id)
    return [_info(h) for h in await db.scalars(query.order_by(Webhook.created_at))]


@router.delete(
    "/webhooks/{webhook_id}",
    status_code=204,
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)],
)
async def delete_webhook(webhook_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> None:
    """Entfernt einen Webhook samt Zustellungen. Offene Zustellungen entfallen."""
    hook = await _own(db, principal, webhook_id)
    await audit.record(
        db,
        actor=principal.account_id,
        action=WEBHOOK_DELETE,
        object_type="webhook",
        object_id=hook.id,
        before={"url": hook.url, "events": hook.events},
    )
    await db.delete(hook)


@router.post(
    "/webhooks/{webhook_id}/ping",
    status_code=202,
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.JOBS)],
)
async def ping_webhook(
    webhook_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> DeliveryInfo:
    """Stellt eine Testnachricht `ping` zu, etwa um die Prüfung der Signatur zu testen."""
    hook = await _own(db, principal, webhook_id)
    delivery = await webhooks.enqueue(db, hook, webhooks.PING, None)
    await db.refresh(delivery)
    return _delivery(delivery)


def _delivery(item: WebhookDelivery) -> DeliveryInfo:
    return DeliveryInfo(
        id=item.id,
        event=item.event,
        attempts=item.attempts,
        status_code=item.status_code,
        error=item.error,
        duration_ms=item.duration_ms,
        delivered_at=item.delivered_at,
        created_at=item.created_at,
        payload=item.payload,
    )


@router.get(
    "/webhooks/{webhook_id}/deliveries",
    dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)],
)
async def list_deliveries(
    webhook_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[DeliveryInfo]:
    """Letzte Zustellungen mit Versuchen, Antwortcode und Dauer, neueste zuerst."""
    hook = await _own(db, principal, webhook_id)
    rows = await db.scalars(
        select(WebhookDelivery)
        .where(WebhookDelivery.webhook_id == hook.id)
        .order_by(WebhookDelivery.created_at.desc())
        .limit(limit)
    )
    return [_delivery(d) for d in rows]
