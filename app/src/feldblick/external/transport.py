"""Transport für externe Dienste mit Begrenzung je Host und Wiederholung.

Je Host gelten eine Höchstzahl gleichzeitiger Anfragen und ein Mindestabstand
zwischen dem Beginn zweier Anfragen. Antworten mit 429, 502, 503 und 504 sowie
Verbindungsfehler und Zeitüberschreitungen werden bis zu `MAX_ATTEMPTS` Mal mit
wachsender Pause wiederholt. Eine Angabe `Retry-After` in Sekunden wird beachtet,
höchstens bis `MAX_PAUSE_SECONDS`.
"""

from __future__ import annotations

import asyncio
import time
import weakref
from dataclasses import dataclass, field

import httpx

from feldblick.logs import get_logger

log = get_logger("feldblick.external")

MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 0.5
MAX_PAUSE_SECONDS = 10.0
RETRY_STATUS = frozenset({429, 502, 503, 504})


@dataclass(frozen=True)
class HostLimit:
    concurrent: int
    interval_seconds: float


DEFAULT_LIMIT = HostLimit(concurrent=2, interval_seconds=0.2)
# Höflich unter den veröffentlichten Grenzen der Dienste.
HOST_LIMITS: dict[str, HostLimit] = {
    "api.gbif.org": HostLimit(concurrent=4, interval_seconds=0.05),
    "api.globalbioticinteractions.org": HostLimit(concurrent=2, interval_seconds=0.5),
    "eol.org": HostLimit(concurrent=2, interval_seconds=0.5),
}


@dataclass
class _HostState:
    limit: HostLimit
    semaphore: asyncio.Semaphore
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_start: float = 0.0


# Je Ereignisschleife eigene Zustände, weil Semaphoren an ihre Schleife gebunden sind.
# Der Schlüssel enthält die Grenze, damit eine geänderte Grenze sofort gilt.
_STATES: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[tuple[str, HostLimit], _HostState]
] = weakref.WeakKeyDictionary()


def limit_for(host: str) -> HostLimit:
    return HOST_LIMITS.get(host, DEFAULT_LIMIT)


def _state(host: str) -> _HostState:
    states = _STATES.setdefault(asyncio.get_running_loop(), {})
    limit = limit_for(host)
    state = states.get((host, limit))
    if state is None:
        state = _HostState(limit, asyncio.Semaphore(limit.concurrent))
        states[(host, limit)] = state
    return state


def _pause(attempt: int, response: httpx.Response | None) -> float:
    pause = float(BACKOFF_SECONDS * 2 ** (attempt - 1))
    if response is not None:
        header = response.headers.get("retry-after", "")
        if header.isdigit():
            pause = max(pause, float(header))
    return min(pause, MAX_PAUSE_SECONDS)


class ControlledTransport(httpx.AsyncBaseTransport):
    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self.inner = inner

    async def _send(self, request: httpx.Request) -> httpx.Response:
        state = _state(request.url.host)
        async with state.semaphore:
            async with state.lock:
                wait = state.last_start + state.limit.interval_seconds - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                state.last_start = time.monotonic()
            response = await self.inner.handle_async_request(request)
            if response.status_code in RETRY_STATUS:
                await response.aread()
            return response

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        attempt = 1
        while True:
            status: int | None = None
            try:
                response = await self._send(request)
            except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError):
                if attempt >= MAX_ATTEMPTS:
                    raise
                pause = _pause(attempt, None)
            else:
                if response.status_code not in RETRY_STATUS or attempt >= MAX_ATTEMPTS:
                    return response
                status = response.status_code
                pause = _pause(attempt, response)
                await response.aclose()
            log.info(
                "dienst_wiederholung",
                extra={"host": request.url.host, "versuch": attempt, "status": status},
            )
            await asyncio.sleep(pause)
            attempt += 1

    async def aclose(self) -> None:
        await self.inner.aclose()
