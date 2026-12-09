"""Steuerung der GPU-Instanz im App-Worker.

Ein Durchlauf (`tick`) liest Bedarf und Zustand, entscheidet und hält das Ergebnis in
`gpu_session` fest. Durchläufe sind über eine Sperre in der Datenbank nacheinander
geordnet, zusätzlich verhindert ein eindeutiger Index eine zweite aktive Sitzung.

Schutz vor Kostenfallen:
- Vor jedem Start prüft die Steuerung, ob das Monatsbudget eine Sitzung bis zum
  Leerlaufstopp trägt. Sonst bleibt die Instanz aus und GPU-Aufträge warten.
- Jede Sitzung endet spätestens nach `GPU_MAX_SESSION_MINUTES`.
- Meldet sich kein GPU-Worker innerhalb von `GPU_HEARTBEAT_TIMEOUT_MINUTES`, stoppt
  die Steuerung die Instanz.
- Erreichen die geschätzten Kosten des Monats das Budget, stoppt sie die Instanz.
- Nach einem fehlgeschlagenen Start wartet sie, bevor sie es erneut versucht.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import instance_store
from feldblick.config import Settings
from feldblick.db.models import GpuSession, GpuState, Job, JobStatus, Queue, Worker
from feldblick.errors import GpuBudgetError, GpuProviderError
from feldblick.gpu.providers import GpuProvider, InstanceState
from feldblick.jobs import queue
from feldblick.logs import get_logger

log = get_logger("feldblick.gpu")

ACTIVE = (GpuState.STARTING, GpuState.READY, GpuState.STOPPING)
BILLING_ZONE = ZoneInfo("Europe/Berlin")
# Sperrschlüssel für pg_try_advisory_xact_lock, damit nur ein Durchlauf entscheidet.
LOCK_KEY = 0x4642_4750_55
# Zusätzliche Frist nach GPU_IDLE_MINUTES, in der der Worker die Instanz selbst herunterfährt.
IDLE_GRACE = timedelta(minutes=2)
RETRY_AFTER_FAILURE = timedelta(minutes=5)
STOP_REPEAT = timedelta(minutes=2)
WARN_SHARE = 0.8


@dataclasses.dataclass(frozen=True)
class Budget:
    limit_eur: float
    spent_eur: float
    price_eur_hour: float
    level: str  # ok, warnung, ueberschritten

    @property
    def remaining_eur(self) -> float:
        return max(0.0, self.limit_eur - self.spent_eur)

    def allows_start(self, idle_minutes: int) -> bool:
        """Trägt das Restbudget eine Sitzung, die nach dem Leerlauf endet."""
        if self.price_eur_hour <= 0:
            return True
        planned = self.price_eur_hour * (idle_minutes + IDLE_GRACE.total_seconds() / 60) / 60
        return self.spent_eur + planned <= self.limit_eur

    def as_json(self) -> dict[str, Any]:
        return {
            "limit_eur": round(self.limit_eur, 2),
            "spent_eur": round(self.spent_eur, 2),
            "remaining_eur": round(self.remaining_eur, 2),
            "price_eur_hour": self.price_eur_hour,
            "level": self.level,
        }


def month_start(now: datetime) -> datetime:
    local = now.astimezone(BILLING_ZONE)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


def next_month(start: datetime) -> datetime:
    """Beginn des Folgemonats in der Abrechnungszone, für einen Monatsbeginn aus `month_start`."""
    local = start.astimezone(BILLING_ZONE)
    year, month = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
    return local.replace(year=year, month=month, day=1).astimezone(UTC)


def month_key(start: datetime) -> str:
    local = start.astimezone(BILLING_ZONE)
    return f"{local.year:04d}-{local.month:02d}"


def session_cost(session: GpuSession, until: datetime) -> float:
    """Geschätzte Kosten aus Laufzeit seit der Startanforderung und Stundenpreis."""
    seconds = max(0.0, (until - session.requested_at).total_seconds())
    return round(seconds / 3600 * session.price_eur_hour, 4)


def session_end(session: GpuSession, now: datetime) -> datetime:
    """Ende der abgerechneten Laufzeit: jetzt bei einer aktiven Sitzung, sonst das Stoppen."""
    if session.state in ACTIVE:
        return now
    return session.stopped_at or session.requested_at


def cost_between(session: GpuSession, start: datetime, end: datetime, now: datetime) -> float:
    """Kosten der Laufzeit zwischen `start` und `end` zum Stundenpreis der Sitzung."""
    begin = max(session.requested_at, start)
    finish = min(session_end(session, now), end)
    seconds = max(0.0, (finish - begin).total_seconds())
    return seconds / 3600 * session.price_eur_hour


def month_shares(session: GpuSession, now: datetime) -> list[tuple[str, float, float]]:
    """Monat, Kosten und Stunden je Kalendermonat, den die Laufzeit der Sitzung schneidet.

    Der Monat der Startanforderung steht immer in der Liste, auch ohne Laufzeit.
    """
    end = session_end(session, now)
    start = month_start(session.requested_at)
    shares: list[tuple[str, float, float]] = []
    while True:
        following = next_month(start)
        begin = max(session.requested_at, start)
        seconds = max(0.0, (min(end, following) - begin).total_seconds())
        if seconds > 0 or not shares:
            hours = seconds / 3600
            shares.append((month_key(start), hours * session.price_eur_hour, hours))
        if end <= following:
            return shares
        start = following


async def budget_limit(db: AsyncSession, settings: Settings) -> float:
    """Monatsbudget aus der Verwaltung, sonst aus GPU_BUDGET_EUR_MONTH."""
    override = (await instance_store.current(db)).gpu_budget_eur_month
    return settings.gpu_budget_eur_month if override is None else override


async def budget(db: AsyncSession, settings: Settings, now: datetime) -> Budget:
    """Budget des Monats von `now`.

    Jede Sitzung, deren Laufzeit den Monat schneidet, zählt mit dem Anteil bis `now` und ihrem
    eigenen Stundenpreis. Startfreigabe, Prüfung im Betrieb und Anzeige nutzen diesen Wert.
    """
    start = month_start(now)
    sessions = (
        await db.scalars(
            select(GpuSession).where(
                GpuSession.requested_at <= now,
                or_(
                    GpuSession.state.in_(ACTIVE),
                    GpuSession.stopped_at.is_(None),
                    GpuSession.stopped_at > start,
                ),
            )
        )
    ).all()
    spent = sum(cost_between(item, start, now, now) for item in sessions)
    limit = await budget_limit(db, settings)
    if settings.gpu_price_eur_hour <= 0:
        level = "ok"
    elif spent >= limit:
        level = "ueberschritten"
    elif spent >= WARN_SHARE * limit:
        level = "warnung"
    else:
        level = "ok"
    return Budget(limit, spent, settings.gpu_price_eur_hour, level)


async def demand(db: AsyncSession) -> int:
    """GPU-Aufträge, die warten oder laufen."""
    count = await db.scalar(
        select(func.count())
        .select_from(Job)
        .where(Job.queue == Queue.GPU, Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)))
    )
    return int(count or 0)


async def active_session(db: AsyncSession, provider: str) -> GpuSession | None:
    found: GpuSession | None = await db.scalar(
        select(GpuSession)
        .where(GpuSession.provider == provider, GpuSession.state.in_(ACTIVE))
        .with_for_update()
    )
    return found


async def _last_failure(db: AsyncSession, provider: str) -> GpuSession | None:
    found: GpuSession | None = await db.scalar(
        select(GpuSession)
        .where(GpuSession.provider == provider)
        .order_by(GpuSession.requested_at.desc())
        .limit(1)
    )
    if found is None or found.state is not GpuState.FAILED:
        return None
    return found


async def _gpu_worker_activity(
    db: AsyncSession, since: datetime
) -> tuple[datetime | None, datetime | None]:
    """Letzter Herzschlag und letzte Leerlaufmeldung eines GPU-Workers seit `since`."""
    rows = (await db.scalars(select(Worker).where(Worker.last_seen_at >= since))).all()
    gpu = [w for w in rows if "GPU" in (w.queues or [])]
    seen = max((w.last_seen_at for w in gpu), default=None)
    idle = max(
        (w.idle_reported_at for w in gpu if w.idle_reported_at and w.idle_reported_at >= since),
        default=None,
    )
    return seen, idle


async def _last_job_activity(db: AsyncSession, since: datetime) -> datetime | None:
    value: datetime | None = await db.scalar(
        select(func.max(func.coalesce(Job.finished_at, Job.heartbeat_at, Job.started_at))).where(
            Job.queue == Queue.GPU, Job.started_at >= since
        )
    )
    return value


async def start_session(
    db: AsyncSession,
    settings: Settings,
    provider: GpuProvider,
    now: datetime,
    *,
    reason: str,
    requested_by: Any = None,
) -> GpuSession | None:
    """Legt eine Sitzung an und startet die Instanz. Liefert None, wenn schon eine läuft."""
    current = await budget(db, settings, now)
    if not current.allows_start(settings.gpu_idle_minutes):
        raise GpuBudgetError(spent_eur=round(current.spent_eur, 2))
    session = GpuSession(
        provider=provider.name,
        instance=provider.instance,
        state=GpuState.STARTING,
        reason=reason,
        requested_by=requested_by,
        requested_at=now,
        price_eur_hour=settings.gpu_price_eur_hour,
    )
    try:
        async with db.begin_nested():
            db.add(session)
            await db.flush()
    except IntegrityError:
        return None
    try:
        await provider.start()
    except GpuProviderError as exc:
        session.state = GpuState.FAILED
        session.stopped_at = now
        session.stop_reason = f"start_fehlgeschlagen:{exc.detail or exc.code}"
        log.warning("gpu_start_fehlgeschlagen %s", provider.name)
        return session
    log.info("gpu_start %s %s", provider.name, reason)
    return session


async def _request_stop(
    provider: GpuProvider, session: GpuSession, now: datetime, why: str
) -> None:
    session.state = GpuState.STOPPING
    session.stop_reason = session.stop_reason or why
    session.stopped_at = session.stopped_at or now
    log.info("gpu_stopp %s %s", provider.name, why)
    try:
        await provider.stop()
    except GpuProviderError:
        log.warning("gpu_stopp_fehlgeschlagen %s", provider.name)


async def _finish(db: AsyncSession, session: GpuSession, now: datetime) -> None:
    """Schließt die Sitzung ab und verteilt die Kosten anteilig auf die GPU-Aufträge."""
    end = session.stopped_at or now
    session.state = GpuState.STOPPED
    session.stopped_at = end
    session.cost_eur = session_cost(session, end)
    jobs = (
        await db.scalars(
            select(Job).where(
                Job.queue == Queue.GPU,
                Job.started_at >= session.requested_at,
                Job.started_at <= end,
                Job.gpu_seconds > 0,
            )
        )
    ).all()
    total = sum(job.gpu_seconds for job in jobs)
    if total > 0:
        for job in jobs:
            job.cost_eur = round(session.cost_eur * job.gpu_seconds / total, 6)


async def tick(
    db: AsyncSession, settings: Settings, provider: GpuProvider, now: datetime | None = None
) -> str:
    """Ein Durchlauf der Steuerung. Liefert die getroffene Entscheidung als Kurzwort."""
    if provider.name == "none":
        return "dauerbetrieb"
    locked = await db.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LOCK_KEY})
    if not locked:
        return "gesperrt"
    now = now or await queue.db_now(db)
    session = await active_session(db, provider.name)
    wanted = await demand(db)

    if session is None:
        if wanted == 0:
            return "kein_bedarf"
        failed = await _last_failure(db, provider.name)
        if failed is not None and now - (failed.stopped_at or now) < RETRY_AFTER_FAILURE:
            return "pause_nach_fehler"
        try:
            started = await start_session(db, settings, provider, now, reason="bedarf")
        except GpuBudgetError:
            return "budget_gesperrt"
        if started is None:
            return "laeuft_bereits"
        return "gestartet" if started.state is GpuState.STARTING else "start_fehlgeschlagen"

    try:
        state = await provider.state()
    except GpuProviderError:
        state = InstanceState.UNKNOWN

    if session.state is GpuState.STOPPING:
        if state is InstanceState.STOPPED:
            await _finish(db, session, now)
            return "gestoppt"
        if session.stopped_at is not None and now - session.stopped_at >= STOP_REPEAT:
            session.stopped_at = now
            await _request_stop(provider, session, now, session.stop_reason or "wiederholt")
        return "stoppt"

    limit = timedelta(minutes=settings.gpu_max_session_minutes)
    if now - session.requested_at >= limit:
        await _request_stop(provider, session, now, "hoechstlaufzeit")
        return "hoechstlaufzeit"
    current = await budget(db, settings, now)
    if current.price_eur_hour > 0 and current.spent_eur >= current.limit_eur:
        await _request_stop(provider, session, now, "budget")
        return "budget_erreicht"
    silence = timedelta(minutes=settings.gpu_heartbeat_timeout_minutes)

    if session.state is GpuState.STARTING:
        if state is InstanceState.RUNNING:
            session.state = GpuState.READY
            session.ready_at = now
            log.info("gpu_bereit %s", provider.name)
            return "bereit"
        if now - session.requested_at >= silence:
            await _request_stop(provider, session, now, "start_zeitueberschreitung")
            return "start_zeitueberschreitung"
        return "startet"

    # READY
    if state is InstanceState.STOPPED:
        session.stop_reason = session.stop_reason or "instanz_gestoppt"
        await _finish(db, session, now)
        return "gestoppt"
    seen, idle_reported = await _gpu_worker_activity(db, session.requested_at)
    if seen is not None:
        session.last_heartbeat_at = seen
    last_job = await _last_job_activity(db, session.requested_at)
    if last_job is not None:
        session.last_job_at = last_job
    alive_since = max(t for t in (session.ready_at, session.last_heartbeat_at) if t is not None)
    if now - alive_since >= silence:
        await _request_stop(provider, session, now, "kein_herzschlag")
        return "kein_herzschlag"
    if wanted > 0:
        return "arbeitet"
    if idle_reported is not None and (last_job is None or idle_reported >= last_job):
        await _request_stop(provider, session, now, "leerlauf_gemeldet")
        return "leerlauf_gemeldet"
    busy_since = max(t for t in (session.ready_at, session.last_job_at) if t is not None)
    if now - busy_since >= timedelta(minutes=settings.gpu_idle_minutes) + IDLE_GRACE:
        await _request_stop(provider, session, now, "leerlauf")
        return "leerlauf"
    return "wartet_auf_leerlauf"


async def stop_session(
    db: AsyncSession, provider: GpuProvider, now: datetime, reason: str
) -> GpuSession | None:
    session = await active_session(db, provider.name)
    if session is None or session.state is GpuState.STOPPING:
        return session
    await _request_stop(provider, session, now, reason)
    return session


AnalysisMode = Literal["bedarf", "dauerhaft", "cpu", "kein_worker"]


def is_cpu_device(device: str | None) -> bool:
    """Ob die Gerätemeldung eines Workers eine CPU nennt. Ohne Meldung gilt das nicht."""
    return (device or "").strip().lower().startswith("cpu")


async def analysis_mode(db: AsyncSession, settings: Settings, now: datetime) -> AnalysisMode:
    """Betriebsart der Bildanalyse für die Anzeige im Kopf und die Ansicht Betrieb.

    Mit einem Anbieter startet die GPU nach Bedarf. Ohne Anbieter entscheiden die verbundenen
    Worker an der Warteschlange GPU. Melden alle eine CPU, rechnet die Analyse auf der CPU.
    Meldet einer ein anderes Gerät, ist eine GPU dauerhaft verbunden.
    """
    if settings.gpu_provider != "none":
        return "bedarf"
    recent = now - timedelta(minutes=settings.gpu_heartbeat_timeout_minutes)
    rows = (await db.scalars(select(Worker).where(Worker.last_seen_at >= recent))).all()
    devices = [w.device for w in rows if Queue.GPU.value in (w.queues or [])]
    if not devices:
        return "kein_worker"
    return "cpu" if all(is_cpu_device(d) for d in devices) else "dauerhaft"


HINTS = {
    "gpu_budget": (
        "Das Monatsbudget für die GPU ist erreicht. Der Auftrag wartet, bis die Administration "
        "das Budget erhöht oder der neue Monat beginnt.",
        "The monthly GPU budget is used up. The job waits until the budget is raised or the "
        "next month begins.",
    ),
    "gpu_fehler": (
        "Die GPU-Instanz ließ sich nicht starten. Die Steuerung versucht es in wenigen Minuten "
        "erneut. Analysen auf der CPU laufen weiter.",
        "The GPU instance could not be started. The controller retries in a few minutes. "
        "CPU analyses continue.",
    ),
    "gpu_kein_worker": (
        "Zurzeit ist kein Analyse-Worker verbunden, der diesen Auftrag rechnet. Der Auftrag "
        "wartet, bis einer verfügbar ist.",
        "No analysis worker that runs this job is connected at the moment. The job waits until "
        "one is available.",
    ),
}


async def waiting_hint(
    db: AsyncSession, settings: Settings, now: datetime
) -> dict[str, str] | None:
    """Verständlicher Hinweis, warum GPU-Aufträge warten, oder None, wenn die GPU kommt."""
    code: str | None = None
    if settings.gpu_provider == "none":
        recent = now - timedelta(minutes=settings.gpu_heartbeat_timeout_minutes)
        seen, _ = await _gpu_worker_activity(db, recent)
        if seen is None:
            code = "gpu_kein_worker"
    else:
        active = await db.scalar(
            select(func.count()).select_from(GpuSession).where(GpuSession.state.in_(ACTIVE))
        )
        if not active:
            current = await budget(db, settings, now)
            if not current.allows_start(settings.gpu_idle_minutes):
                code = "gpu_budget"
            elif await _last_failure(db, settings.gpu_provider) is not None:
                code = "gpu_fehler"
    if code is None:
        return None
    german, english = HINTS[code]
    return {"code": code, "de": german, "en": english}
