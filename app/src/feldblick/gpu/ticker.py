"""Takt der GPU-Steuerung im App-Worker.

Der App-Worker ruft seine Takte etwa jede Sekunde auf. Die Steuerung fragt den
Anbieter höchstens alle `INTERVAL_SECONDS` ab, damit die Cloud-Schnittstellen nicht
unnötig belastet werden.
"""

from __future__ import annotations

import time

import httpx

from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.gpu import controller
from feldblick.gpu.providers import GpuProvider, provider_for
from feldblick.logs import get_logger

log = get_logger("feldblick.gpu")

INTERVAL_SECONDS = 20.0


class GpuTicker:
    def __init__(self) -> None:
        self._provider: GpuProvider | None = None
        self._http: httpx.AsyncClient | None = None
        self._last = float("-inf")
        self._last_decision: str | None = None

    def provider(self, settings: Settings) -> GpuProvider:
        if self._provider is None or self._provider.name != settings.gpu_provider:
            if settings.gpu_provider in ("gce", "scaleway") and self._http is None:
                self._http = httpx.AsyncClient(timeout=30)
            self._provider = provider_for(settings, http=self._http)
        return self._provider

    async def __call__(self, settings: Settings) -> None:
        if settings.gpu_provider == "none":
            return
        if time.monotonic() - self._last < INTERVAL_SECONDS:
            return
        self._last = time.monotonic()
        provider = self.provider(settings)
        async with db_session.session_scope() as db:
            decision = await controller.tick(db, settings, provider)
        if decision != self._last_decision:
            log.info("gpu_steuerung", extra={"entscheidung": decision})
            self._last_decision = decision


ticker = GpuTicker()
