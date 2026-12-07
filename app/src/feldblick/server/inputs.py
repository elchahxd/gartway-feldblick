"""Zahlen in JSON-Eingaben der Schnittstelle müssen endlich sein.

Gültiges JSON wie `1e309` wird beim Lesen zu Unendlich, Python liest auch `NaN` und `Infinity`.
Solche Werte passen in keine Fläche, keine Hochrechnung und keine JSONB-Spalte. Die Middleware
lehnt eine Anfrage an `/api/v1/` mit einer solchen Zahl mit 422 ab und nennt das Feld wie die
übrige Prüfung der Eingaben. Alle anderen Anfragen reicht sie unverändert weiter.
"""

from __future__ import annotations

import contextlib
import json
import math
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from feldblick.errors import ValidationFailedError
from feldblick.logs import get_logger
from feldblick.server.errors import error_response

log = get_logger("feldblick.errors")
PREFIX = "/api/v1/"
# Obergrenzen für Ganzzahlen der Eingaben. Kennungen reichen bis zur größten Ganzzahl, die JSON
# in jedem Programm genau darstellt, weit unter BIGINT. Nummern in INTEGER-Spalten bis 2^31 - 1.
# Größere Werte lehnt die Prüfung der Felder mit 422 und dem Feldnamen ab.
MAX_ID = 2**53 - 1
MAX_INT = 2**31 - 1


def non_finite_fields(value: Any) -> list[str]:
    """Pfade aller nicht endlichen Zahlen in einem gelesenen JSON-Wert, ohne Rekursion."""
    found: list[str] = []
    stack: list[tuple[str, Any]] = [("", value)]
    while stack:
        path, item = stack.pop()
        if isinstance(item, float) and not math.isfinite(item):
            found.append(path)
        elif isinstance(item, dict):
            stack += [(f"{path}.{key}" if path else str(key), v) for key, v in item.items()]
        elif isinstance(item, list):
            stack += [
                (f"{path}.{index}" if path else str(index), v) for index, v in enumerate(item)
            ]
    return sorted(found)


def _json(headers: list[tuple[bytes, bytes]]) -> bool:
    """Wie die Schnittstelle selbst: JSON bei passendem Inhaltstyp oder ohne Inhaltstyp."""
    for name, value in headers:
        if name.lower() == b"content-type":
            kind = value.split(b";", 1)[0].strip().lower()
            return kind == b"application/json" or (
                kind.startswith(b"application/") and kind.endswith(b"+json")
            )
    return True


class FiniteNumbersMiddleware:
    """Antwortet mit 422, wenn ein JSON-Inhalt eine unendliche oder undefinierte Zahl enthält."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method") not in {"POST", "PUT", "PATCH", "DELETE"}
            or not scope.get("path", "").startswith(PREFIX)
            or not _json(scope.get("headers", []))
        ):
            await self.app(scope, receive, send)
            return
        messages: list[Message] = []
        while True:
            message = await receive()
            messages.append(message)
            if message["type"] != "http.request" or not message.get("more_body", False):
                break
        # Die Teile werden einmal zusammengesetzt, die Zeit wächst so linear mit der Größe.
        body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.request")
        fields: list[str] = []
        # Ungültiges JSON beantwortet die Prüfung der Eingaben selbst.
        with contextlib.suppress(ValueError, RecursionError):
            fields = non_finite_fields(json.loads(body)) if body else []
        if fields:
            log.info("validation_error", extra={"fields": fields})
            await error_response(ValidationFailedError(fields=fields))(scope, receive, send)
            return

        pending = iter(messages)

        async def replay() -> Message:
            return next(pending, None) or await receive()

        await self.app(scope, replay, send)
