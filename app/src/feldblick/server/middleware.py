"""ASGI-Middleware für Anfrage-ID und Betriebsprotokoll."""

from __future__ import annotations

import re
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from feldblick.logs import get_logger, redact_text, request_id_var

log = get_logger("feldblick.http")
_VALID_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


def logged_path(scope: Scope) -> str:
    """Pfad für das Protokoll: die Vorlage der Route, ohne Route der Pfad ohne Zugänge.

    Die Oberfläche und Fehler ohne Route haben keine Vorlage. Für sie ersetzt die Schwärzung
    Zugänge von Freigaben durch die Vorlage, etwa `/oeffentlich/{zugang}`."""
    template = getattr(scope.get("route"), "path", None)
    return str(template) if template else redact_text(str(scope.get("path")))


class RequestContextMiddleware:
    """Vergibt eine Anfrage-ID und protokolliert Methode, Pfadvorlage, Status und Dauer."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if _VALID_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode()))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            log.info(
                "http_request",
                extra={
                    "method": scope.get("method"),
                    "path": logged_path(scope),
                    "status": status,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            request_id_var.reset(token)
