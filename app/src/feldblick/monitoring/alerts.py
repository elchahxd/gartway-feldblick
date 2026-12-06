"""Regeln der Überwachung und Benachrichtigung bei Störungen.

Jede Regel liefert die Störungen, die gerade bestehen. Der Takt des App-Workers vergleicht sie
mit dem gespeicherten Zustand in `alert_state`: Eine neue Störung wird einmal gemeldet, eine
bestehende nach `REMIND` erneut, eine behobene einmal als behoben. Gemeldet wird per E-Mail über
SMTP und per Webhook, je nachdem, was die Konfiguration nennt.

- `fehlschlaege`: mindestens 5 fehlgeschlagene Aufträge in 15 Minuten
- `gpu_budget_80`, `gpu_budget_100`: GPU-Kosten des Monats bei 80 und 100 Prozent des Budgets
- `gpu_herzschlag`: GPU-Instanz länger als GPU_HEARTBEAT_TIMEOUT_MINUTES ohne Herzschlag
- `platte`: Datenverzeichnis zu mehr als 85 Prozent belegt
- `dienst`: die letzten drei Aufträge einer Art, die einen Dienst braucht, sind fehlgeschlagen,
  oder auf der CPU wartet Arbeit ohne verbundenen Analyse-Worker
- `sicherung`: letzte vermerkte Sicherung älter als 26 Stunden
"""

from __future__ import annotations

import asyncio
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.db.models import (
    Account,
    AlertState,
    AuditEvent,
    GpuSession,
    GpuState,
    Job,
    JobStatus,
    Queue,
    Worker,
)
from feldblick.jobs import queue
from feldblick.logs import get_logger

log = get_logger("feldblick.ueberwachung")

FAILURE_WINDOW = timedelta(minutes=15)
FAILURE_COUNT = 5
DISK_SHARE = 0.85
BACKUP_AGE = timedelta(hours=26)
SERVICE_RUN = 3
SERVICE_WINDOW = timedelta(hours=2)
WORKER_SEEN = timedelta(minutes=5)
WAITING = timedelta(minutes=15)
REMIND = timedelta(hours=24)
INTERVAL_SECONDS = 60.0
BACKUP_ACTION = "sicherung.angelegt"
# Auftragsarten, die einen Dienst brauchen, mit dem Namen des Dienstes.
SERVICES = {
    "taxon_info": ("GBIF, GloBI und EoL", "GBIF, GloBI and EoL"),
    "species_prior": ("GBIF", "GBIF"),
    "habitat_context": ("ESA WorldCover", "ESA WorldCover"),
    "summary": ("Sprachmodell", "language model"),
    "webhook": ("Webhooks", "webhooks"),
}

Severity = Literal["warnung", "kritisch"]


@dataclass(frozen=True)
class Alert:
    key: str
    code: str
    severity: Severity
    de: str
    en: str
    details: dict[str, Any] = field(default_factory=dict)


async def _failures(db: AsyncSession, now: datetime) -> list[Alert]:
    count = int(
        await db.scalar(
            select(func.count(Job.id)).where(
                Job.status == JobStatus.FAILED, Job.finished_at >= now - FAILURE_WINDOW
            )
        )
        or 0
    )
    if count < FAILURE_COUNT:
        return []
    return [
        Alert(
            "fehlschlaege",
            "fehlschlaege",
            "kritisch",
            f"In den letzten 15 Minuten sind {count} Aufträge fehlgeschlagen.",
            f"{count} jobs failed in the last 15 minutes.",
            {"anzahl": count},
        )
    ]


async def _budget(db: AsyncSession, settings: Settings, now: datetime) -> list[Alert]:
    from feldblick.gpu.controller import budget

    current = await budget(db, settings, now)
    spent = f"{current.spent_eur:.2f} von {current.limit_eur:.2f} Euro"
    spent_en = f"{current.spent_eur:.2f} of {current.limit_eur:.2f} euros"
    details = current.as_json()
    if current.level == "ueberschritten":
        return [
            Alert(
                "gpu_budget_100",
                "gpu_budget",
                "kritisch",
                f"Das GPU-Budget des Monats ist aufgebraucht, {spent}. "
                "Neue Sitzungen starten nicht.",
                f"The monthly GPU budget is used up, {spent_en}. New sessions do not start.",
                details,
            )
        ]
    if current.level == "warnung":
        return [
            Alert(
                "gpu_budget_80",
                "gpu_budget",
                "warnung",
                f"80 Prozent des GPU-Budgets des Monats sind erreicht, {spent}.",
                f"80 percent of the monthly GPU budget is reached, {spent_en}.",
                details,
            )
        ]
    return []


async def _heartbeat(db: AsyncSession, settings: Settings, now: datetime) -> list[Alert]:
    silence = timedelta(minutes=settings.gpu_heartbeat_timeout_minutes)
    found = []
    stopped = (GpuSession.stop_reason == "kein_herzschlag") & (
        GpuSession.stopped_at >= now - silence
    )
    sessions = await db.scalars(
        select(GpuSession).where((GpuSession.state == GpuState.READY) | stopped)
    )
    for session in sessions:
        times = (session.ready_at, session.last_heartbeat_at, session.requested_at)
        seen = max(t for t in times if t)
        if session.state is GpuState.READY and now - seen < silence:
            continue
        minutes = int((now - seen).total_seconds() // 60)
        found.append(
            Alert(
                f"gpu_herzschlag:{session.id}",
                "gpu_herzschlag",
                "kritisch",
                f"Die GPU-Instanz {session.instance} meldet seit {minutes} Minuten keinen "
                "Herzschlag des Workers.",
                f"The GPU instance {session.instance} has sent no worker heartbeat for "
                f"{minutes} minutes.",
                {"sitzung": str(session.id), "instanz": session.instance, "minuten": minutes},
            )
        )
    return found


def disk_share(path: Path) -> float:
    """Belegter Anteil aus Sicht der Anwendung, also alles, was ihr nicht mehr frei steht."""
    usage = shutil.disk_usage(path)
    return 1 - usage.free / usage.total if usage.total else 0.0


async def _disk(settings: Settings) -> list[Alert]:
    path = settings.data_dir if settings.data_dir.exists() else settings.data_dir.parent
    share = await asyncio.to_thread(disk_share, path)
    if share < DISK_SHARE:
        return []
    percent = round(share * 100)
    return [
        Alert(
            "platte",
            "platte",
            "kritisch" if share >= 0.95 else "warnung",
            f"Das Datenverzeichnis ist zu {percent} Prozent belegt.",
            f"The data directory is {percent} percent full.",
            {"anteil": round(share, 4)},
        )
    ]


async def _services(db: AsyncSession, now: datetime) -> list[Alert]:
    found = []
    for kind, (name_de, name_en) in SERVICES.items():
        last = list(
            await db.scalars(
                select(Job.status)
                .where(
                    Job.kind == kind,
                    Job.status.in_((JobStatus.SUCCEEDED, JobStatus.FAILED)),
                    Job.finished_at >= now - SERVICE_WINDOW,
                )
                .order_by(Job.finished_at.desc())
                .limit(SERVICE_RUN)
            )
        )
        if len(last) == SERVICE_RUN and all(s is JobStatus.FAILED for s in last):
            found.append(
                Alert(
                    f"dienst:{kind}",
                    "dienst",
                    "warnung",
                    f"Die letzten {SERVICE_RUN} Aufträge, die {name_de} brauchen, sind "
                    "fehlgeschlagen. Der Dienst ist vermutlich nicht erreichbar.",
                    f"The last {SERVICE_RUN} jobs that need {name_en} failed. The service is "
                    "probably unreachable.",
                    {"auftragsart": kind},
                )
            )
    waiting = await db.scalar(
        select(func.min(Job.created_at)).where(
            Job.queue == Queue.CPU, Job.status == JobStatus.QUEUED
        )
    )
    if waiting is not None and now - waiting >= WAITING:
        workers = await db.scalars(select(Worker).where(Worker.last_seen_at >= now - WORKER_SEEN))
        if not any("CPU" in (w.queues or []) for w in workers):
            minutes = int((now - waiting).total_seconds() // 60)
            found.append(
                Alert(
                    "dienst:analyse-worker",
                    "dienst",
                    "kritisch",
                    f"Aufträge warten seit {minutes} Minuten auf der CPU, und kein Analyse-Worker "
                    "ist verbunden.",
                    f"Jobs have been waiting on the CPU for {minutes} minutes, and no analysis "
                    "worker is connected.",
                    {"minuten": minutes},
                )
            )
    return found


async def last_backup(db: AsyncSession) -> datetime | None:
    found: datetime | None = await db.scalar(
        select(func.max(AuditEvent.at)).where(AuditEvent.action == BACKUP_ACTION)
    )
    return found


async def _backup(db: AsyncSession, now: datetime) -> list[Alert]:
    last = await last_backup(db)
    if last is None:
        # Eine neue Instanz hat einen Tag Zeit für die erste Sicherung.
        since = await db.scalar(select(func.min(Account.created_at)))
        if since is None or now - since < BACKUP_AGE:
            return []
        de = "Für diese Instanz ist noch keine Sicherung vermerkt."
        en = "No backup has been recorded for this instance yet."
    elif now - last >= BACKUP_AGE:
        hours = int((now - last).total_seconds() // 3600)
        de = f"Die letzte vermerkte Sicherung ist {hours} Stunden alt."
        en = f"The last recorded backup is {hours} hours old."
    else:
        return []
    details = {"letzte": last.isoformat() if last else None}
    return [Alert("sicherung", "sicherung", "warnung", de, en, details)]


async def evaluate(db: AsyncSession, settings: Settings, now: datetime) -> list[Alert]:
    """Alle Störungen, die gerade bestehen."""
    found: list[Alert] = []
    found += await _failures(db, now)
    found += await _budget(db, settings, now)
    found += await _heartbeat(db, settings, now)
    found += await _disk(settings)
    found += await _services(db, now)
    found += await _backup(db, now)
    return found


@dataclass(frozen=True)
class Message:
    alert: Alert
    kind: Literal["neu", "erinnerung", "behoben"]


async def reconcile(db: AsyncSession, current: list[Alert], now: datetime) -> list[Message]:
    """Gleicht die Störungen mit dem Zustand ab und liefert, was zu melden ist."""
    states = {s.key: s for s in await db.scalars(select(AlertState))}
    messages: list[Message] = []
    for alert in current:
        state = states.get(alert.key)
        if state is None or not state.active:
            if state is None:
                state = AlertState(key=alert.key, code=alert.code, active=True, first_at=now)
                db.add(state)
            state.active, state.first_at, state.resolved_at = True, now, None
            state.notified_at = now
            messages.append(Message(alert, "neu"))
        elif state.notified_at is None or now - state.notified_at >= REMIND:
            state.notified_at = now
            messages.append(Message(alert, "erinnerung"))
        state.code = alert.code
        state.last_seen_at = now
        state.details = {"de": alert.de, "en": alert.en, "schwere": alert.severity} | alert.details
    keys = {a.key for a in current}
    for state in states.values():
        if state.active and state.key not in keys:
            state.active = False
            state.resolved_at = now
            details = state.details or {}
            resolved = Alert(
                state.key,
                state.code,
                "warnung",
                f"Behoben: {details.get('de', state.code)}",
                f"Resolved: {details.get('en', state.code)}",
            )
            messages.append(Message(resolved, "behoben"))
    await db.flush()
    return messages


_last_tick = 0.0


async def alert_tick(settings: Settings) -> None:
    """Prüft höchstens einmal je Minute die Regeln und verschickt die Meldungen."""
    from feldblick.monitoring import channels

    global _last_tick
    clock = time.monotonic()
    if clock - _last_tick < INTERVAL_SECONDS:
        return
    _last_tick = clock
    async with db_session.session_scope() as db:
        now = await queue.db_now(db)
        messages = await reconcile(db, await evaluate(db, settings, now), now)
    for message in messages:
        log.info("stoerung", extra={"regel": message.alert.key, "art": message.kind})
        await channels.send(settings, message)
