"""ETags und bedingte Abfragen für Antworten der Schnittstelle in JSON.

Jede erfolgreiche GET-Antwort unter `/api/v1/` mit JSON erhält ein ETag aus dem SHA-256 ihres
Inhalts. Schickt ein Programm denselben Wert in `If-None-Match`, antwortet der Server mit 304
und ohne Inhalt. So fragen Programme Status und Ergebnisse ab, ohne unveränderte Daten erneut
zu übertragen. Antworten, die selbst ein ETag setzen, etwa Exporte, bleiben unberührt.
"""

from __future__ import annotations

import hashlib

from starlette.types import ASGIApp, Message, Receive, Scope, Send

PREFIX = "/api/v1/"
MAX_BODY = 8_000_000


def etag_for(body: bytes) -> bytes:
    return b'"' + hashlib.sha256(body).hexdigest()[:32].encode() + b'"'


def matches(header: bytes, etag: bytes) -> bool:
    if header.strip() == b"*":
        return True
    candidates = {c.strip().removeprefix(b"W/") for c in header.split(b",")}
    return etag in candidates


class ConditionalMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method") != "GET"
            or not str(scope.get("path", "")).startswith(PREFIX)
        ):
            await self.app(scope, receive, send)
            return
        condition = dict(scope.get("headers") or []).get(b"if-none-match")
        start: Message | None = None
        chunks: list[bytes] = []
        size = 0
        passthrough = False

        async def buffering_send(message: Message) -> None:
            nonlocal start, size, passthrough
            if passthrough:
                await send(message)
                return
            if message["type"] == "http.response.start":
                given = dict(message.get("headers", []))
                json_body = given.get(b"content-type", b"").startswith(b"application/json")
                if message["status"] != 200 or not json_body or b"etag" in given:
                    passthrough = True
                    await send(message)
                    return
                start = message
                return
            if message["type"] != "http.response.body" or start is None:
                await send(message)
                return
            chunks.append(message.get("body", b""))
            size += len(chunks[-1])
            if size > MAX_BODY:
                passthrough = True
                await send(start)
                await send(
                    {"type": "http.response.body", "body": b"".join(chunks), "more_body": True}
                )
                if not message.get("more_body"):
                    await send({"type": "http.response.body", "body": b""})
                return
            if message.get("more_body"):
                return
            body = b"".join(chunks)
            tag = etag_for(body)
            headers = [
                (k, v) for k, v in start.get("headers", []) if k.lower() != b"content-length"
            ]
            headers.append((b"etag", tag))
            if condition is not None and matches(condition, tag):
                await send(
                    {
                        "type": "http.response.start",
                        "status": 304,
                        "headers": [(k, v) for k, v in headers if k.lower() != b"content-type"],
                    }
                )
                await send({"type": "http.response.body", "body": b""})
                return
            headers.append((b"content-length", str(len(body)).encode()))
            await send({**start, "headers": headers})
            await send({"type": "http.response.body", "body": body})

        await self.app(scope, receive, buffering_send)
