"""Angaben, die die Oberfläche vor und nach der Anmeldung braucht.

Das Aussehen der Instanz ist öffentlich, weil schon die Anmeldung Instanzname, Akzentfarbe und
Hinweisband zeigt. Der Zustand der GPU ist für jedes angemeldete Konto sichtbar, damit Wartende
wissen, warum ihr Foto noch nicht ausgewertet ist. Kosten und Anbieter bleiben der
Administration vorbehalten.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from feldblick.analysis import species
from feldblick.config import KNOWN_SERVICES, TIMEZONE, Settings
from feldblick.db.models import GpuSession, GpuState, Job, JobStatus, Queue
from feldblick.external import switches
from feldblick.geo import basemap, coverage
from feldblick.gpu import controller
from feldblick.instance import InstanceSettings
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


class AttributionLink(BaseModel):
    text: str
    url: str


class WorldBasemap(BaseModel):
    """Zweite Grundkarte für Ausschnitte außerhalb des Gebiets der ersten."""

    kind: Literal["style", "raster"]
    url: str
    maxzoom: int
    attribution: str
    attribution_en: str
    attribution_links: list[AttributionLink]
    attribution_links_en: list[AttributionLink]


class Basemap(BaseModel):
    enabled: bool
    style_url: str
    attribution: str
    #: Verweise in der Namensnennung in der Reihenfolge des Textes.
    attribution_links: list[AttributionLink]
    #: Name der Grundkarte für den Hinweis außerhalb ihres Gebiets, None bei einer eigenen.
    name: str | None
    #: `welt` ohne Grenze, `deutschland` für den mitgelieferten Umriss, sonst `eigene`.
    #: Das Gebiet selbst liefert `/interface/basemap-coverage`.
    coverage: Literal["welt", "deutschland", "eigene"]
    #: None, solange der Dienst basemap_world nicht freigegeben ist.
    world: WorldBasemap | None


class BasemapCoverage(BaseModel):
    region: Literal["deutschland", "eigene"]
    geometry: dict[str, Any]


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
        basemap=_basemap(settings, current),
    )


def _links(found: basemap.Attribution) -> list[AttributionLink]:
    return [AttributionLink(text=link.text, url=link.url) for link in found.links]


def _basemap(settings: Settings, current: InstanceSettings) -> Basemap:
    year = datetime.now(TIMEZONE).year
    first = basemap.attribution(settings.basemap_attribution or basemap.BASEMAP_DE, year)
    area = coverage.resolve(settings.basemap_coverage, settings.basemap_url)
    world: WorldBasemap | None = None
    if switches.allowed(settings, current, basemap.WORLD_SERVICE):
        own = settings.basemap_world_attribution
        german = basemap.attribution(own or basemap.BASEMAP_WORLD, year)
        english = basemap.attribution(own or basemap.BASEMAP_WORLD_EN, year)
        world = WorldBasemap(
            kind=basemap.world_kind(settings.basemap_world_url),
            url=settings.basemap_world_url,
            maxzoom=settings.basemap_world_maxzoom,
            attribution=german.text,
            attribution_en=english.text,
            attribution_links=_links(german),
            attribution_links_en=_links(english),
        )
    return Basemap(
        enabled=switches.allowed(settings, current, basemap.SERVICE),
        style_url=settings.basemap_url,
        attribution=first.text,
        attribution_links=_links(first),
        name="basemap.de" if coverage.is_basemap_de(settings.basemap_url) else None,
        coverage=area.region if area else "welt",
        world=world,
    )


@router.get("/basemap-coverage", dependencies=[access(Access.PUBLIC)])
async def basemap_coverage(settings: AppSettings) -> BasemapCoverage | None:
    """Gebiet, das die Grundkarte abdeckt, als Multipolygon in WGS 84. Ohne Grenze null.

    Außerhalb dieses Gebiets zeigt die Karte einen Hinweis oder die zweite Grundkarte."""
    area = coverage.resolve(settings.basemap_coverage, settings.basemap_url)
    if area is None:
        return None
    return BasemapCoverage(region=area.region, geometry=area.geometry)


GpuIndicatorState = Literal["ungesteuert", "aus", "startet", "bereit", "arbeitet", "gesperrt"]


class GpuIndicator(BaseModel):
    state: GpuIndicatorState
    mode: controller.AnalysisMode
    queued: int
    running: int
    expected_ready_at: datetime | None
    hint: dict[str, str] | None


@router.get("/gpu", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def gpu(db: DbSession, settings: AppSettings) -> GpuIndicator:
    """Zustand der Bildanalyse für die Anzeige im Rahmen, ohne Kosten und Anbieter.

    `mode` nennt die Betriebsart. `bedarf` steht für eine GPU, die die Steuerung startet und
    stoppt, `dauerhaft` für einen ständig verbundenen Worker mit GPU, `cpu` für die Analyse auf
    der CPU ohne GPU und `kein_worker` für eine Warteschlange GPU, die niemand bedient. `queued`
    und `running` zählen in jeder Betriebsart die Aufträge der Warteschlange GPU.
    """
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
    mode = await controller.analysis_mode(db, settings, now)
    active = await db.scalar(
        select(GpuSession)
        .where(GpuSession.state.in_(controller.ACTIVE))
        .order_by(GpuSession.requested_at.desc())
        .limit(1)
    )
    expected: datetime | None = None
    state: GpuIndicatorState
    if mode != "bedarf":
        # Ohne verbundenen Worker rechnet niemand, auch wenn ein Auftrag noch als laufend gilt.
        state = "arbeitet" if running and mode != "kein_worker" else "ungesteuert"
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
        state=state,
        mode=mode,
        queued=queued,
        running=running,
        expected_ready_at=expected,
        hint=hint,
    )
