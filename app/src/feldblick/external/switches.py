"""Schalter der externen Dienste zur Laufzeit.

Ein Dienst wird nur abgefragt, wenn er in EXTERNAL_SERVICES freigegeben ist, die
Verwaltung ihn nicht abgeschaltet hat und kein Offline-Betrieb gilt. Sonst greifen
die Abfragen nur auf den Zwischenspeicher zurück.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import instance_store
from feldblick.config import Settings
from feldblick.instance import InstanceSettings


def allowed(settings: Settings, current: InstanceSettings, service: str) -> bool:
    return (
        settings.service_enabled(service)
        and not current.offline
        and service not in current.services_off
    )


async def service_enabled(db: AsyncSession, settings: Settings, service: str) -> bool:
    if not settings.service_enabled(service):
        return False
    return allowed(settings, await instance_store.current(db), service)
