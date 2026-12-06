"""Allgemeine Begrenzung der Anfragen je Absender an die Schnittstelle.

Ein gleitendes Fenster von einer Minute je Adresse des Absenders im Speicher des Prozesses.
Die Schnittstelle der Worker unter `/api/intern/` zählt in einem eigenen Topf je Adresse. Ihr
Aufkommen wächst mit der Warteschlange und darf Menschen an derselben Adresse nicht aussperren.
Die Anmeldung hat zusätzlich ihre eigene, strengere Begrenzung in der Datenbank.
"""

from __future__ import annotations

import json
import time
from collections import deque

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from feldblick.errors import RequestLimitError, RequestTooLargeError

WINDOW = 60.0
INTERNAL_PREFIX = "/api/intern/"
CLEANUP_EVERY = 1000


class RequestLimitMiddleware:
    """Antwortet mit 429 und Retry-After, wenn eine Adresse das Limit je Minute überschreitet."""

    def __init__(self, app: ASGIApp, per_minute: int) -> None:
        self.app = app
        self.per_minute = per_minute
        self.seen: dict[str, deque[float]] = {}
        self.calls = 0

    def _cleanup(self, now: float) -> None:
        for key in [k for k, v in self.seen.items() if not v or now - v[-1] > WINDOW]:
            del self.seen[key]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or not self.per_minute
            or not scope.get("path", "").startswith("/api/")
        ):
            await self.app(scope, receive, send)
            return
        now = time.monotonic()
        self.calls += 1
        if self.calls % CLEANUP_EVERY == 0:
            self._cleanup(now)
        client = scope.get("client")
        address = client[0] if client else "unbekannt"
        pot = "intern" if scope["path"].startswith(INTERNAL_PREFIX) else "api"
        key = f"{pot}:{address}"
        stamps = self.seen.setdefault(key, deque())
        while stamps and now - stamps[0] > WINDOW:
            stamps.popleft()
        if len(stamps) >= self.per_minute:
            wait = max(1, int(WINDOW - (now - stamps[0])) + 1)
            body = json.dumps(RequestLimitError().payload(None)).encode()
            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"retry-after", str(wait).encode()),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        stamps.append(now)
        await self.app(scope, receive, send)


class BodySizeMiddleware:
    """Begrenzt die Größe jeder Anfrage, bevor der Server sie zwischenspeichert.

    Mehrteilige Uploads puffert Starlette in /tmp, bevor die Grenze je Datei greift. Ohne
    Grenze je Anfrage könnten parallele Uploads den Speicher füllen, wenn kein Proxy davor
    steht. Eine Anfrage mit zu großer Content-Length wird sofort mit 413 abgewiesen. Ohne
    Content-Length zählt die Middleware mit und ersetzt die Antwort durch 413, sobald die
    Grenze überschritten ist."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def _reject(self, send: Send) -> None:
        body = json.dumps(RequestTooLargeError().payload(None)).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"connection", b"close"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = 0
                if declared > self.max_bytes:
                    await self._reject(send)
                    return
        state = {"read": 0, "exceeded": False, "replaced": False}

        async def counting_receive() -> Message:
            message = await receive()
            if message["type"] == "http.request":
                state["read"] += len(message.get("body", b""))
                if state["read"] > self.max_bytes:
                    state["exceeded"] = True
                    raise RequestTooLargeError()
            return message

        async def guarded_send(message: Message) -> None:
            if state["exceeded"]:
                if message["type"] == "http.response.start" and not state["replaced"]:
                    state["replaced"] = True
                    await self._reject(send)
                return
            await send(message)

        try:
            await self.app(scope, counting_receive, guarded_send)
        except RequestTooLargeError:
            if not state["replaced"]:
                await self._reject(send)
