"""Webhooks bei fertigen Aufträgen mit HMAC-Signatur, Wiederholung und Protokoll.

Ein Webhook gehört zu einem Konto und einem Projekt. Endet ein Auftrag des Projekts,
legt `job_finished` je passendem Webhook eine Zustellung an und stellt einen Auftrag
`webhook` in die Warteschlange APP. Der App-Worker sendet die Zustellung mit Signatur,
hält jeden Versuch fest und wiederholt mit wachsender Pause.

Ist der Dienst `webhooks` abgeschaltet oder arbeitet die Instanz offline, wartet die Zustellung
ohne gezählten Versuch und wird alle 15 Minuten erneut geprüft. Nach sieben Tagen ohne Freigabe
wird sie mit dem Grund `verworfen_dienst_abgeschaltet` festgehalten und nicht mehr gesendet.

Der Inhalt nennt nur Kennungen, Art und Status, nie Orte oder Fotos. Ziele sind nur Hosts
aus `WEBHOOK_HOSTS`, und der Dienst `webhooks` lässt sich wie jeder externe Dienst
abschalten.

Das Geheimnis eines Webhooks wird nicht gespeichert. Es entsteht aus `SESSION_SECRET` und
der Kennung des Webhooks und erscheint genau einmal beim Anlegen.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.db.models import Job, JobStatus, Queue, Webhook, WebhookDelivery
from feldblick.errors import ExternalServiceError, ValidationFailedError
from feldblick.jobs import queue
from feldblick.logs import get_logger
from feldblick.worker import Deferred, app_task

log = get_logger("feldblick.webhooks")

KIND = "webhook"
SERVICE = "webhooks"
EVENTS = ("job.succeeded", "job.failed", "job.cancelled")
PING = "ping"
SIGNATURE_HEADER = "Feldblick-Signature"
EVENT_HEADER = "Feldblick-Event"
DELIVERY_HEADER = "Feldblick-Delivery"
TOLERANCE_SECONDS = 300
TIMEOUT_SECONDS = 10.0
MAX_ATTEMPTS = 5
HOLD_SECONDS = 15 * 60
HOLD_LIMIT = timedelta(days=7)
WAITING = "dienst_abgeschaltet"
DISCARDED = "verworfen_dienst_abgeschaltet"
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

_STATUS_EVENT = {
    JobStatus.SUCCEEDED: "job.succeeded",
    JobStatus.FAILED: "job.failed",
    JobStatus.CANCELLED: "job.cancelled",
}


class WebhookDeliveryError(ExternalServiceError):
    status = 502
    code = "webhook_zustellung"
    message_de = "Das Ziel des Webhooks hat die Benachrichtigung nicht angenommen."
    message_en = "The webhook target did not accept the notification."


class WebhookDiscardedError(ExternalServiceError):
    status = 409
    code = "webhook_verworfen"
    message_de = "Die Benachrichtigung wurde verworfen, der Dienst war sieben Tage abgeschaltet."
    message_en = "The notification was discarded, the service was switched off for seven days."


def secret(settings: Settings, webhook_id: uuid.UUID) -> str:
    """Geheimnis des Webhooks, abgeleitet und nicht gespeichert."""
    key = settings.session_secret.get_secret_value().encode()
    digest = hmac.new(key, b"feldblick-webhook:" + webhook_id.bytes, hashlib.sha256).digest()
    return "whsec_" + base64.urlsafe_b64encode(digest).decode().rstrip("=")


def signature(secret_value: str, timestamp: int, body: bytes) -> str:
    """Kopfzeile `t=<Unixzeit>,v1=<HMAC-SHA256 über "<t>.<Inhalt>">`."""
    message = str(timestamp).encode() + b"." + body
    mac = hmac.new(secret_value.encode(), message, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={mac}"


def verify(secret_value: str, header: str, body: bytes, *, now: float | None = None) -> bool:
    """Prüft eine Signatur so, wie es ein Empfänger tun sollte."""
    parts = dict(item.split("=", 1) for item in header.split(",") if "=" in item)
    try:
        timestamp = int(parts["t"])
    except (KeyError, ValueError):
        return False
    current = time.time() if now is None else now
    if abs(current - timestamp) > TOLERANCE_SECONDS:
        return False
    expected = signature(secret_value, timestamp, body).split("v1=", 1)[1]
    return hmac.compare_digest(expected, parts.get("v1", ""))


def check_url(settings: Settings, url: str) -> str:
    """Nur HTTPS an freigegebene Hosts, HTTP nur an den eigenen Rechner."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if (
        parts.scheme not in ("https", "http")
        or not host
        or parts.username
        or parts.password
        or parts.fragment
        or host not in settings.webhook_hosts
        or (parts.scheme == "http" and host not in LOCAL_HOSTS)
    ):
        raise ValidationFailedError(fields=["url"])
    return url.strip()


def payload(event: str, job: Job | None, at: datetime) -> dict[str, Any]:
    body: dict[str, Any] = {"event": event, "created_at": at.isoformat()}
    if job is not None:
        body["job"] = {
            "id": str(job.id),
            "kind": job.kind,
            "status": job.status.value,
            "project_id": str(job.project_id) if job.project_id else None,
            "photo_id": str(job.photo_id) if job.photo_id else None,
            "finished_at": job.finished_at.isoformat() if job.finished_at else None,
            "error_class": job.error_class if job.status is JobStatus.FAILED else None,
        }
        body["links"] = {"job": f"/api/v1/jobs/{job.id}"}
        if job.photo_id:
            body["links"]["photo"] = f"/api/v1/photos/{job.photo_id}"
    return body


async def enqueue(db: AsyncSession, hook: Webhook, event: str, job: Job | None) -> WebhookDelivery:
    delivery = WebhookDelivery(
        webhook_id=hook.id, event=event, payload=payload(event, job, await queue.db_now(db))
    )
    db.add(delivery)
    await db.flush()
    await queue.enqueue(
        db,
        queue=Queue.APP,
        kind=KIND,
        params={"delivery_id": str(delivery.id)},
        project_id=hook.project_id,
        priority=200,
        max_attempts=MAX_ATTEMPTS,
    )
    return delivery


async def job_finished(db: AsyncSession, job: Job) -> None:
    """Legt Zustellungen für einen beendeten Auftrag an. Zustellungen selbst melden nichts."""
    event = _STATUS_EVENT.get(job.status)
    if event is None or job.kind == KIND or job.project_id is None:
        return
    hooks = (
        await db.scalars(
            select(Webhook).where(Webhook.project_id == job.project_id, Webhook.active.is_(True))
        )
    ).all()
    for hook in hooks:
        if event in hook.events:
            await enqueue(db, hook, event, job)


async def _record(
    delivery_id: uuid.UUID,
    *,
    status_code: int | None,
    error: str | None,
    duration_ms: int,
    delivered: bool,
) -> None:
    """Hält den Versuch in eigener Transaktion fest, damit er auch einen Fehler überdauert."""
    from feldblick.db import session as db_session

    async with db_session.session_scope() as own:
        record = await own.get(WebhookDelivery, delivery_id, with_for_update=True)
        if record is None:
            return
        record.attempts += 1
        record.status_code = status_code
        record.error = error
        record.duration_ms = duration_ms
        if delivered:
            record.delivered_at = await queue.db_now(own)


async def _note(delivery_id: uuid.UUID, reason: str) -> None:
    """Vermerkt, warum eine Zustellung wartet oder verworfen wurde, ohne Versuch zu zählen."""
    from feldblick.db import session as db_session

    async with db_session.session_scope() as own:
        record = await own.get(WebhookDelivery, delivery_id, with_for_update=True)
        if record is not None and record.delivered_at is None:
            record.error = reason


@app_task(KIND)
async def deliver(db: AsyncSession, settings: Settings, job: Job) -> dict[str, Any]:
    from feldblick import external
    from feldblick.external import switches

    delivery = await db.get(WebhookDelivery, uuid.UUID(str(job.params["delivery_id"])))
    if delivery is None:
        return {"zugestellt": False, "grund": "zustellung_fehlt"}
    hook = await db.get(Webhook, delivery.webhook_id)
    if hook is None or not hook.active:
        return {"zugestellt": False, "grund": "webhook_inaktiv"}
    if not await switches.service_enabled(db, settings, SERVICE):
        if await queue.db_now(db) - delivery.created_at >= HOLD_LIMIT:
            await _note(delivery.id, DISCARDED)
            log.info("webhook_verworfen", extra={"webhook_id": str(hook.id), "grund": DISCARDED})
            raise WebhookDiscardedError()
        await _note(delivery.id, WAITING)
        raise Deferred(HOLD_SECONDS, WAITING)
    url = check_url(settings, hook.url)
    body = json.dumps(delivery.payload, ensure_ascii=False, separators=(",", ":")).encode()
    headers = {
        "content-type": "application/json",
        SIGNATURE_HEADER: signature(secret(settings, hook.id), int(time.time()), body),
        EVENT_HEADER: delivery.event,
        DELIVERY_HEADER: str(delivery.id),
    }
    started = time.monotonic()
    status_code: int | None = None
    error: str | None = None
    try:
        async with external.client() as client:
            response = await client.post(
                url, content=body, headers=headers, timeout=TIMEOUT_SECONDS
            )
        status_code = response.status_code
        if not 200 <= status_code < 300:
            error = f"status_{status_code}"
    except Exception as exc:
        error = type(exc).__name__[:200]
    duration = round((time.monotonic() - started) * 1000)
    delivered = error is None
    await _record(
        delivery.id, status_code=status_code, error=error, duration_ms=duration, delivered=delivered
    )
    log.info(
        "webhook_zustellung",
        extra={"webhook_id": str(hook.id), "status": status_code, "zugestellt": delivered},
    )
    if not delivered:
        raise WebhookDeliveryError()
    return {"zugestellt": True, "status": status_code}
