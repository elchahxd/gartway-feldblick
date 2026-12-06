"""Angaben, die die Oberfläche vor und nach der Anmeldung braucht.

Das Aussehen der Instanz ist öffentlich, weil schon die Anmeldung Instanzname, Akzentfarbe und
Hinweisband zeigt. Der Zustand der GPU ist für jedes angemeldete Konto sichtbar, damit Wartende
wissen, warum ihr Foto noch nicht ausgewertet ist. Kosten und Anbieter bleiben der
Administration vorbehalten.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from feldblick.analysis import species
from feldblick.config import KNOWN_SERVICES
from feldblick.db.models import GpuSession, GpuState, Job, JobStatus, Queue
from feldblick.external import switches
from feldblick.gpu import controller
from feldblick.jobs import queue
from feldblick.server.deps import (
    Access,
    ApiScope,
    AppSettings,
    DbSession,
    OptionalPrincipal,
    access,
)
from feldblick.server.routes.auth import AccountInfo, account_info

router = APIRouter(prefix="/api/v1/interface", tags=["Oberfläche"])

BASEMAP_ATTRIBUTION = "© GeoBasis-DE / BKG (Jahr des Datenbezugs), CC BY 4.0"


class Basemap(BaseModel):
    enabled: bool
    style_url: str
    attribution: str


class InstanceLook(BaseModel):
    instance_name: str
    logo_svg: str | None
    accent_color: str
    banner_text: str | None
    banner_text_en: str | None
    languages: list[str]
    basemap: Basemap
    offline: bool
    services_off: list[str]


@router.get("/session", dependencies=[access(Access.PUBLIC)])
async def session(principal: OptionalPrincipal, settings: AppSettings) -> AccountInfo | None:
    """Angemeldetes Konto oder null. So fragt die Oberfläche ohne Fehlerantwort nach der Sitzung."""
    return account_info(principal, settings) if principal else None


@router.get("/instance", dependencies=[access(Access.PUBLIC)])
async def instance(db: DbSession, settings: AppSettings) -> InstanceLook:
    """Instanzname, Logo, Akzentfarbe, Hinweisband und Grundkarte."""
    current = await species.instance_settings(db)
    return InstanceLook(
        instance_name=current.instance_name,
        logo_svg=current.logo_svg,
        accent_color=current.accent_color,
        banner_text=current.banner_text,
        banner_text_en=current.banner_text_en,
        languages=["de", "en"],
        offline=current.offline,
        services_off=[s for s in KNOWN_SERVICES if not switches.allowed(settings, current, s)],
        basemap=Basemap(
            enabled=switches.allowed(settings, current, "basemap"),
            style_url=settings.basemap_url,
            attribution=settings.basemap_attribution or BASEMAP_ATTRIBUTION,
        ),
    )


GpuIndicatorState = Literal["ungesteuert", "aus", "startet", "bereit", "arbeitet", "gesperrt"]


class GpuIndicator(BaseModel):
    state: GpuIndicatorState
    queued: int
    running: int
    expected_ready_at: datetime | None
    hint: dict[str, str] | None


@router.get("/gpu", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def gpu(db: DbSession, settings: AppSettings) -> GpuIndicator:
    """Zustand der GPU für die Anzeige im Rahmen, ohne Kosten und Anbieter."""
    now = await queue.db_now(db)
    counts = dict(
        (
            await db.execute(
                select(Job.status, func.count())
                .where(
                    Job.queue == Queue.GPU,
                    Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)),
                )
                .group_by(Job.status)
            )
        ).all()
    )
    queued = int(counts.get(JobStatus.QUEUED, 0))
    running = int(counts.get(JobStatus.RUNNING, 0))
    hint = await controller.waiting_hint(db, settings, now)
    active = await db.scalar(
        select(GpuSession)
        .where(GpuSession.state.in_(controller.ACTIVE))
        .order_by(GpuSession.requested_at.desc())
        .limit(1)
    )
    expected: datetime | None = None
    state: GpuIndicatorState
    if settings.gpu_provider == "none":
        state = "arbeitet" if running else "ungesteuert"
    elif active is not None and active.state is GpuState.STARTING:
        state = "startet"
        recent = (
            await db.execute(
                select(GpuSession.requested_at, GpuSession.ready_at)
                .where(GpuSession.ready_at.is_not(None))
                .order_by(GpuSession.requested_at.desc())
                .limit(10)
            )
        ).all()
        durations = sorted(ready - requested for requested, ready in recent if ready is not None)
        typical = durations[len(durations) // 2] if durations else timedelta(minutes=3)
        expected = active.requested_at + typical
    elif active is not None and active.state is GpuState.READY:
        state = "arbeitet" if running else "bereit"
    elif hint and hint.get("code") == "gpu_budget":
        state = "gesperrt"
    else:
        state = "aus"
    return GpuIndicator(
        state=state, queued=queued, running=running, expected_ready_at=expected, hint=hint
    )
