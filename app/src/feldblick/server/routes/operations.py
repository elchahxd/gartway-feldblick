"""Betrieb: GPU-Zustand, Budget, Sitzungen und manueller Start oder Stopp."""

from __future__ import annotations

import statistics
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit, external, instance_store
from feldblick.config import KNOWN_SERVICES, Settings
from feldblick.db.models import (
    ExternalCache,
    GpuSession,
    Job,
    JobStatus,
    Project,
    Queue,
    Worker,
)
from feldblick.errors import GpuNotControlledError, NotFoundError
from feldblick.external import switches
from feldblick.external.transport import limit_for
from feldblick.gpu import controller
from feldblick.gpu.providers import GpuProvider, provider_for
from feldblick.jobs import queue
from feldblick.server.deps import Access, AppSettings, CurrentPrincipal, DbSession, access

router = APIRouter(prefix="/api/v1/operations", tags=["Betrieb"])

SESSION_LIST = 20
HISTORY = timedelta(days=90)
MONTHS = 12
TOP_JOBS = 20


class GpuSessionInfo(BaseModel):
    id: str
    provider: str
    instance: str
    state: str
    reason: str
    requested_at: datetime
    ready_at: datetime | None
    cold_start_seconds: float | None
    stopped_at: datetime | None
    stop_reason: str | None
    last_heartbeat_at: datetime | None
    last_job_at: datetime | None
    price_eur_hour: float
    cost_eur: float
    cost_estimated: bool


class GpuStatus(BaseModel):
    provider: str
    controlled: bool
    idle_minutes: int
    max_session_minutes: int
    heartbeat_timeout_minutes: int
    budget: dict[str, Any]
    budget_override: bool
    budget_default_eur: float
    active: GpuSessionInfo | None
    cold_start_median_seconds: float | None
    queue: dict[str, int]
    workers: list[dict[str, Any]]
    hint: dict[str, str] | None
    sessions: list[GpuSessionInfo]


def _session_info(session: GpuSession, now: datetime) -> GpuSessionInfo:
    active = session.state in controller.ACTIVE
    cold = (
        (session.ready_at - session.requested_at).total_seconds()
        if session.ready_at is not None
        else None
    )
    return GpuSessionInfo(
        id=str(session.id),
        provider=session.provider,
        instance=session.instance,
        state=session.state.value,
        reason=session.reason,
        requested_at=session.requested_at,
        ready_at=session.ready_at,
        cold_start_seconds=cold,
        stopped_at=session.stopped_at,
        stop_reason=session.stop_reason,
        last_heartbeat_at=session.last_heartbeat_at,
        last_job_at=session.last_job_at,
        price_eur_hour=session.price_eur_hour,
        cost_eur=controller.session_cost(session, now) if active else session.cost_eur,
        cost_estimated=True,
    )


async def _queue_counts(db: AsyncSession) -> dict[str, int]:
    rows = (
        await db.execute(
            select(Job.queue, Job.status, func.count())
            .where(Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)))
            .group_by(Job.queue, Job.status)
        )
    ).all()
    counts = {f"{q.value.lower()}_{s.value.lower()}": int(n) for q, s, n in rows}
    return {
        key: counts.get(key, 0)
        for key in (
            "gpu_queued",
            "gpu_running",
            "cpu_queued",
            "cpu_running",
            "app_queued",
            "app_running",
        )
    }


async def gpu_status(db: AsyncSession, settings: Settings) -> GpuStatus:
    now = await queue.db_now(db)
    sessions = (
        await db.scalars(
            select(GpuSession).order_by(GpuSession.requested_at.desc()).limit(SESSION_LIST)
        )
    ).all()
    active = next((s for s in sessions if s.state in controller.ACTIVE), None)
    starts = [
        (s.ready_at - s.requested_at).total_seconds() for s in sessions if s.ready_at is not None
    ]
    recent = now - timedelta(minutes=settings.gpu_heartbeat_timeout_minutes)
    workers = (
        await db.scalars(select(Worker).where(Worker.last_seen_at >= recent).order_by(Worker.id))
    ).all()
    current = await controller.budget(db, settings, now)
    instance = await instance_store.current(db)
    return GpuStatus(
        provider=settings.gpu_provider,
        controlled=settings.gpu_provider != "none",
        idle_minutes=settings.gpu_idle_minutes,
        max_session_minutes=settings.gpu_max_session_minutes,
        heartbeat_timeout_minutes=settings.gpu_heartbeat_timeout_minutes,
        budget=current.as_json(),
        budget_override=instance.gpu_budget_eur_month is not None,
        budget_default_eur=settings.gpu_budget_eur_month,
        active=_session_info(active, now) if active else None,
        cold_start_median_seconds=statistics.median(starts) if starts else None,
        queue=await _queue_counts(db),
        workers=[
            {
                "id": w.id,
                "queues": list(w.queues),
                "device": w.device,
                "code_version": w.code_version,
                "last_seen_at": w.last_seen_at.isoformat(),
            }
            for w in workers
            if Queue.GPU.value in (w.queues or [])
        ],
        hint=await controller.waiting_hint(db, settings, now),
        sessions=[_session_info(s, now) for s in sessions],
    )


def _provider(settings: Settings, http: httpx.AsyncClient) -> GpuProvider:
    if settings.gpu_provider == "none":
        raise GpuNotControlledError()
    return provider_for(settings, http=http)


@router.get("/gpu", dependencies=[access(Access.ADMIN)])
async def get_gpu(db: DbSession, settings: AppSettings) -> GpuStatus:
    """Zustand der GPU-Steuerung mit Budget, aktiver Sitzung, Kaltstart und Warteschlange."""
    return await gpu_status(db, settings)


@router.post("/gpu/start", dependencies=[access(Access.ADMIN)])
async def start_gpu(principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> GpuStatus:
    """Startet die GPU-Instanz von Hand, etwa vor einer größeren Auswertung."""
    async with httpx.AsyncClient(timeout=30) as http:
        provider = _provider(settings, http)
        now = await queue.db_now(db)
        session = await controller.start_session(
            db, settings, provider, now, reason="manuell", requested_by=principal.account_id
        )
    if session is not None:
        await db.flush()
        await audit.record(
            db,
            actor=principal.account_id,
            action="gpu.starten",
            object_type="gpu_session",
            object_id=session.id,
            after={"state": session.state.value, "provider": session.provider},
        )
    return await gpu_status(db, settings)


@router.post("/gpu/stop", dependencies=[access(Access.ADMIN)])
async def stop_gpu(principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> GpuStatus:
    """Stoppt die GPU-Instanz von Hand. Laufende Aufträge gehen über den Lease zurück."""
    async with httpx.AsyncClient(timeout=30) as http:
        provider = _provider(settings, http)
        now = await queue.db_now(db)
        session = await controller.stop_session(db, provider, now, "manuell")
    if session is not None:
        await db.flush()
        await audit.record(
            db,
            actor=principal.account_id,
            action="gpu.stoppen",
            object_type="gpu_session",
            object_id=session.id,
            after={"state": session.state.value, "stop_reason": session.stop_reason},
        )
    return await gpu_status(db, settings)


class Probe(BaseModel):
    at: datetime
    ok: bool
    latency_ms: float | None
    status_code: int | None
    host: str


# Letzte Verbindungsprüfung je Dienst in diesem Serverprozess.
PROBES: dict[str, Probe] = {}


class ServiceStatus(BaseModel):
    name: str
    purpose: dict[str, str]
    sends: dict[str, str]
    license: str
    configured: bool
    switched_off: bool
    enabled: bool
    offline_mode: bool
    hosts: list[dict[str, Any]]
    cache_entries: int
    last_retrieved_at: datetime | None
    probe: Probe | None


class ServiceList(BaseModel):
    offline: bool
    offline_from_environment: bool
    services: list[ServiceStatus]


async def service_list(db: AsyncSession, settings: Settings) -> ServiceList:
    rows = {
        r.service: (int(r.entries), r.last)
        for r in await db.execute(
            select(
                ExternalCache.service,
                func.count().label("entries"),
                func.max(ExternalCache.retrieved_at).label("last"),
            ).group_by(ExternalCache.service)
        )
    }
    hosts = external.service_hosts(settings)
    current = await instance_store.current(db)
    result = []
    for info in external.SERVICES:
        entries, last = rows.get(info.name, (0, None))
        result.append(
            ServiceStatus(
                name=info.name,
                purpose={"de": info.purpose_de, "en": info.purpose_en},
                sends={"de": info.sends_de, "en": info.sends_en},
                license=info.license,
                configured=info.name in settings.external_services,
                switched_off=info.name in current.services_off,
                enabled=switches.allowed(settings, current, info.name),
                offline_mode=settings.offline_mode or current.offline,
                hosts=[
                    {
                        "host": host,
                        "concurrent": limit_for(host).concurrent,
                        "interval_seconds": limit_for(host).interval_seconds,
                    }
                    for host in hosts.get(info.name, [])
                ],
                cache_entries=entries,
                last_retrieved_at=last,
                probe=PROBES.get(info.name),
            )
        )
    return ServiceList(
        offline=settings.offline_mode or current.offline,
        offline_from_environment=settings.offline_mode,
        services=result,
    )


@router.get("/services", dependencies=[access(Access.ADMIN)])
async def services(db: DbSession, settings: AppSettings) -> ServiceList:
    """Externe Dienste mit Zweck, gesendeten Angaben, Schalter, Zwischenspeicher und Prüfung."""
    return await service_list(db, settings)


class ServiceSwitch(BaseModel):
    enabled: bool


@router.put("/services/{name}", dependencies=[access(Access.ADMIN)])
async def switch_service(
    name: str,
    payload: ServiceSwitch,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
) -> ServiceList:
    """Schaltet einen Dienst zur Laufzeit ab oder zu. Abgeschaltet gilt nur der Speicher."""
    if name not in KNOWN_SERVICES:
        raise NotFoundError()
    off = set((await instance_store.current(db)).services_off)
    if payload.enabled:
        off.discard(name)
    else:
        off.add(name)
    await instance_store.update(
        db, principal.account_id, {"services_off": sorted(off)}, action=audit.SERVICE_TOGGLE
    )
    return await service_list(db, settings)


class OfflineSwitch(BaseModel):
    offline: bool


@router.put("/offline", dependencies=[access(Access.ADMIN)])
async def switch_offline(
    payload: OfflineSwitch, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> ServiceList:
    """Offline-Betrieb: keine Anfrage an externe Dienste, nur der Zwischenspeicher gilt."""
    await instance_store.update(
        db, principal.account_id, {"offline": payload.offline}, action=audit.SERVICE_TOGGLE
    )
    return await service_list(db, settings)


@router.post("/services/{name}/probe", dependencies=[access(Access.ADMIN)])
async def probe_service(name: str, db: DbSession, settings: AppSettings) -> ServiceList:
    """Misst die Antwortzeit des Hosts mit einer Anfrage ohne Inhalt. Es gehen keine Daten mit."""
    if name not in KNOWN_SERVICES:
        raise NotFoundError()
    bases = external.service_bases(settings).get(name, [])
    if bases and await switches.service_enabled(db, settings, name):
        base = bases[0]
        host = httpx.URL(base).host
        start = time.perf_counter()
        status_code: int | None = None
        try:
            async with external.client() as http:
                response = await http.head(base, timeout=10)
            status_code = response.status_code
            ok = status_code < 500
        except httpx.HTTPError:
            ok = False
        latency = round((time.perf_counter() - start) * 1000, 1) if ok else None
        PROBES[name] = Probe(
            at=datetime.now(UTC), ok=ok, latency_ms=latency, status_code=status_code, host=host
        )
    return await service_list(db, settings)


class MonthCost(BaseModel):
    month: str
    cost_eur: float
    sessions: int
    hours: float


class ProjectCost(BaseModel):
    project_id: str | None
    name: str | None
    cost_eur: float
    gpu_seconds: float
    jobs: int


class JobCost(BaseModel):
    id: str
    kind: str
    project_name: str | None
    cost_eur: float
    gpu_seconds: float
    finished_at: datetime | None
    provisional: bool = False


class GpuCosts(BaseModel):
    months: list[MonthCost]
    projects: list[ProjectCost]
    jobs: list[JobCost]
    history: list[GpuSessionInfo]
    # Kosten der laufenden Sitzung sind vorläufig nach bisheriger GPU-Zeit verteilt.
    provisional: bool = False
    month_start: datetime
    now: datetime


@router.get("/gpu/costs", dependencies=[access(Access.ADMIN)])
async def gpu_costs(db: DbSession, settings: AppSettings) -> GpuCosts:
    """Kosten je Monat, Projekt und Auftrag und der Verlauf der Sitzungen über 90 Tage.

    Die Kosten sind Schätzungen aus Laufzeit und Stundenpreis. Je Auftrag zählt sein Anteil
    an der GPU-Zeit, je Projekt die Summe seiner Aufträge im laufenden Monat."""
    now = await queue.db_now(db)
    month_start = controller.month_start(now)
    sessions = (
        await db.scalars(
            select(GpuSession)
            .where(GpuSession.requested_at >= now - timedelta(days=31 * MONTHS))
            .order_by(GpuSession.requested_at)
        )
    ).all()
    months: dict[str, MonthCost] = {}
    for item in sessions:
        local = item.requested_at.astimezone(controller.BILLING_ZONE)
        key = f"{local.year:04d}-{local.month:02d}"
        entry = months.setdefault(key, MonthCost(month=key, cost_eur=0, sessions=0, hours=0))
        active = item.state in controller.ACTIVE
        end = now if active else (item.stopped_at or item.requested_at)
        entry.cost_eur = round(
            entry.cost_eur + (controller.session_cost(item, now) if active else item.cost_eur), 4
        )
        entry.sessions += 1
        entry.hours = round(entry.hours + (end - item.requested_at).total_seconds() / 3600, 3)
    # Die Steuerung verteilt die Kosten einer Sitzung erst an ihrem Ende. Bis dahin verteilt die
    # Übersicht die bisherigen Kosten der laufenden Sitzung vorläufig nach der GPU-Zeit.
    provisional: dict[uuid.UUID, float] = {}
    for item in sessions:
        if item.state not in controller.ACTIVE:
            continue
        running = (
            await db.execute(
                select(Job.id, Job.gpu_seconds).where(
                    Job.queue == Queue.GPU,
                    Job.started_at >= item.requested_at,
                    Job.gpu_seconds > 0,
                )
            )
        ).all()
        total = sum(seconds for _, seconds in running)
        if total > 0:
            cost = controller.session_cost(item, now)
            provisional |= {job_id: cost * seconds / total for job_id, seconds in running}
    shares: dict[uuid.UUID | None, float] = {}
    if provisional:
        for job_id, project_id in (
            await db.execute(select(Job.id, Job.project_id).where(Job.id.in_(provisional)))
        ).all():
            shares[project_id] = shares.get(project_id, 0.0) + provisional[job_id]
    projects = [
        ProjectCost(
            project_id=str(pid) if pid else None,
            name=name,
            cost_eur=round(float(cost or 0) + shares.get(pid, 0.0), 6),
            gpu_seconds=round(float(seconds or 0), 1),
            jobs=int(count),
        )
        for pid, name, cost, seconds, count in (
            await db.execute(
                select(
                    Job.project_id,
                    Project.name,
                    func.sum(Job.cost_eur),
                    func.sum(Job.gpu_seconds),
                    func.count(),
                )
                .outerjoin(Project, Project.id == Job.project_id)
                .where(Job.queue == Queue.GPU, Job.created_at >= month_start)
                .group_by(Job.project_id, Project.name)
                .order_by(func.sum(Job.cost_eur).desc())
            )
        ).all()
    ]
    projects.sort(key=lambda p: p.cost_eur, reverse=True)
    expensive = select(Job, Project.name).outerjoin(Project, Project.id == Job.project_id)
    candidates = [
        *(
            await db.execute(
                expensive.where(
                    Job.queue == Queue.GPU, Job.created_at >= month_start, Job.gpu_seconds > 0
                )
                .order_by(Job.cost_eur.desc(), Job.gpu_seconds.desc())
                .limit(TOP_JOBS)
            )
        ).all()
    ]
    if provisional:
        candidates += (await db.execute(expensive.where(Job.id.in_(provisional)))).all()
    jobs = sorted(
        {
            job.id: JobCost(
                id=str(job.id),
                kind=job.kind,
                project_name=name,
                cost_eur=round(job.cost_eur + provisional.get(job.id, 0.0), 6),
                gpu_seconds=round(job.gpu_seconds, 1),
                finished_at=job.finished_at,
                provisional=job.id in provisional,
            )
            for job, name in candidates
        }.values(),
        key=lambda j: (j.cost_eur, j.gpu_seconds),
        reverse=True,
    )[:TOP_JOBS]
    return GpuCosts(
        months=sorted(months.values(), key=lambda m: m.month),
        projects=projects,
        jobs=jobs,
        history=[_session_info(s, now) for s in sessions if s.requested_at >= now - HISTORY],
        provisional=bool(provisional),
        month_start=month_start,
        now=now,
    )


class BudgetChange(BaseModel):
    limit_eur: float | None = Field(default=None, ge=0, le=100_000)


@router.put("/gpu/budget", dependencies=[access(Access.ADMIN)])
async def change_budget(
    payload: BudgetChange, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> GpuStatus:
    """Setzt das Monatsbudget. Ohne Wert gilt wieder GPU_BUDGET_EUR_MONTH."""
    await instance_store.update(
        db, principal.account_id, {"gpu_budget_eur_month": payload.limit_eur}
    )
    return await gpu_status(db, settings)
