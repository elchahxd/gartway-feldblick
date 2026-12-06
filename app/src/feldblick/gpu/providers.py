"""Schnittstelle der GPU-Anbieter mit den Umsetzungen `none` und `simulator`.

`gce` und `scaleway` stehen in eigenen Modulen. Jeder Anbieter kennt genau eine
Instanz, die er starten, stoppen und abfragen kann.
"""

from __future__ import annotations

import enum
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import ClassVar, Protocol

import httpx

from feldblick.config import Settings, utcnow


class InstanceState(enum.StrEnum):
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    UNKNOWN = "unknown"


Clock = Callable[[], datetime]


class GpuProvider(Protocol):
    name: str
    instance: str

    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    async def state(self) -> InstanceState: ...


class NoProvider:
    """Ständig laufender Worker, etwa auf einem eigenen GPU-Server. Nichts wird gesteuert."""

    name = "none"
    instance = "dauerbetrieb"

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None

    async def state(self) -> InstanceState:
        return InstanceState.RUNNING


class SimulatorProvider:
    """Simulierte Instanz mit einstellbarer Startzeit für Tests und Demo.

    Der Zustand liegt im Prozess. Zählt `starts`, damit Tests Doppelstarts erkennen."""

    name = "simulator"
    _instances: ClassVar[dict[str, dict[str, datetime | None]]] = {}
    starts: ClassVar[dict[str, int]] = {}

    def __init__(
        self, start_seconds: float, *, instance: str = "sim-gpu", clock: Clock = utcnow
    ) -> None:
        self.instance = instance
        self.start_seconds = start_seconds
        self.clock = clock

    @classmethod
    def reset(cls) -> None:
        cls._instances.clear()
        cls.starts.clear()

    async def start(self) -> None:
        self._instances[self.instance] = {"started": self.clock(), "stopped": None}
        self.starts[self.instance] = self.starts.get(self.instance, 0) + 1

    async def stop(self) -> None:
        record = self._instances.get(self.instance)
        if record is not None:
            record["stopped"] = self.clock()

    def shutdown_from_inside(self) -> None:
        """Der Worker auf der Instanz fährt sie nach Leerlauf selbst herunter."""
        record = self._instances.get(self.instance)
        if record is not None:
            record["stopped"] = self.clock()

    async def state(self) -> InstanceState:
        record = self._instances.get(self.instance)
        if record is None or record["stopped"] is not None:
            return InstanceState.STOPPED
        started = record["started"]
        assert started is not None
        if self.clock() - started < timedelta(seconds=self.start_seconds):
            return InstanceState.STARTING
        return InstanceState.RUNNING


def provider_for(
    settings: Settings, *, http: httpx.AsyncClient | None = None, clock: Clock = utcnow
) -> GpuProvider:
    """Anbieter nach `GPU_PROVIDER`."""
    if settings.gpu_provider == "simulator":
        return SimulatorProvider(settings.gpu_simulator_start_seconds, clock=clock)
    if settings.gpu_provider == "gce":
        from feldblick.gpu.gce import GceProvider

        return GceProvider.from_settings(settings, http=http, clock=clock)
    if settings.gpu_provider == "scaleway":
        from feldblick.gpu.scaleway import ScalewayProvider

        return ScalewayProvider.from_settings(settings, http=http)
    return NoProvider()
