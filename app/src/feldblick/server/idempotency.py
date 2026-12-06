"""Idempotenzschlüssel für schreibende Anfragen an `/api/v1/`.

Trägt eine Anfrage mit POST, PUT, PATCH oder DELETE die Kopfzeile `Idempotency-Key`,
bearbeitet die Anwendung sie je Absender und Schlüssel genau einmal. Eine Wiederholung mit
gleichem Inhalt erhält die gespeicherte Antwort mit `Idempotent-Replayed: true`. Ein anderer
Inhalt, eine andere Methode oder ein anderer Pfad unter demselben Schlüssel ergibt 422, eine
noch laufende Bearbeitung 409.

Bei `multipart/form-data` vergleicht der Server nur Methode und Pfad, weil Programme das
Trennzeichen zwischen den Teilen bei jedem Versand neu wählen.

Der Absender ist der Hash seines API-Schlüssels oder Sitzungscookies. Gespeichert werden Status,
einige Kopfzeilen und die Antwort bis 1 MB, nie die Anfrage selbst. Antworten mit Status ab 500
und abgewiesene Anfragen mit 401, 403 oder 429 werden nicht gespeichert, die Anfrage lässt sich
dann erneut senden. Der Löschjob entfernt Einträge nach 24 Stunden.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from feldblick.auth.sessions import COOKIE_NAME
from feldblick.db.models import IdempotencyRecord
from feldblick.errors import AppError, ConflictError, ValidationFailedError
from feldblick.logs import request_id_var

HEADER = b"idempotency-key"
REPLAY_HEADER = b"idempotent-replayed"
METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
PREFIX = "/api/v1/"
MAX_BODY = 1_000_000
KEPT_HEADERS = (b"content-type", b"location", b"etag")
LIFETIME = timedelta(hours=24)
NOT_STORED = frozenset({401, 403, 429})
VALID_KEY = re.compile(r"^[\x21-\x7e]{1,200}$")
MULTIPART = "multipart"
Stored = tuple[str, str, str, str | None, int | None, dict[str, Any], bytes | None]


class IdempotencyConflictError(ValidationFailedError):
    code = "idempotenz_konflikt"
    message_de = "Dieser Idempotenzschlüssel gehört zu einer anderen Anfrage."
    message_en = "This idempotency key belongs to a different request."


class IdempotencyPendingError(ConflictError):
    code = "idempotenz_laeuft"
    message_de = "Eine Anfrage mit diesem Idempotenzschlüssel wird noch bearbeitet."
    message_en = "A request with this idempotency key is still being processed."


def _owner(headers: dict[bytes, bytes]) -> str | None:
    """Hash des API-Schlüssels oder Sitzungscookies, nie der Wert selbst."""
    credential = headers.get(b"x-api-key")
    authorization = headers.get(b"authorization", b"")
    if not credential and authorization.lower().startswith(b"bearer "):
        credential = authorization[7:].strip()
    if not credential:
        for part in headers.get(b"cookie", b"").split(b";"):
            name, _, value = part.strip().partition(b"=")
            if name.decode("latin-1") == COOKIE_NAME and value:
                credential = b"cookie:" + value
    if not credential:
        return None
    return hashlib.sha256(credential).hexdigest()


async def _error(send: Send, exc: AppError, extra: list[tuple[bytes, bytes]] | None = None) -> None:
    body = json.dumps(
        exc.payload(request_id_var.get()), ensure_ascii=False, separators=(",", ":")
    ).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    await send(
        {"type": "http.response.start", "status": exc.status, "headers": headers + (extra or [])}
    )
    await send({"type": "http.response.body", "body": body})


async def _drain(receive: Receive, multipart: bool) -> str:
    digest = hashlib.sha256()
    while True:
        message = await receive()
        if message["type"] != "http.request":
            break
        digest.update(message.get("body", b""))
        if not message.get("more_body"):
            break
    return MULTIPART if multipart else digest.hexdigest()


class IdempotencyMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method") not in METHODS
            or not str(scope.get("path", "")).startswith(PREFIX)
        ):
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        raw_key = headers.get(HEADER)
        if raw_key is None:
            await self.app(scope, receive, send)
            return
        key = raw_key.decode("latin-1").strip()
        owner = _owner(headers)
        if owner is None:
            await self.app(scope, receive, send)
            return
        if not VALID_KEY.match(key):
            await _error(send, ValidationFailedError(fields=["Idempotency-Key"]))
            return
        method, path = str(scope["method"]), str(scope["path"])
        multipart = headers.get(b"content-type", b"").lower().startswith(b"multipart/")
        from feldblick.db import session as db_session

        stored: Stored | None = None
        async with db_session.session_scope() as db:
            inserted = await db.scalar(
                insert(IdempotencyRecord)
                .values(owner_hash=owner, key=key, method=method, path=path, state="laeuft")
                .on_conflict_do_nothing()
                .returning(IdempotencyRecord.key)
            )
            if inserted is None:
                existing = await db.scalar(
                    select(IdempotencyRecord).where(
                        IdempotencyRecord.owner_hash == owner, IdempotencyRecord.key == key
                    )
                )
                if existing is not None:
                    stored = (
                        existing.method,
                        existing.path,
                        existing.state,
                        existing.body_sha256,
                        existing.status_code,
                        dict(existing.headers),
                        existing.body,
                    )
        if inserted is not None:
            await self._first(scope, receive, send, owner, key, multipart)
        elif stored is None:
            await _error(send, IdempotencyPendingError(), [(b"retry-after", b"1")])
        else:
            await self._replay(receive, send, method, path, multipart, stored)

    async def _replay(
        self,
        receive: Receive,
        send: Send,
        method: str,
        path: str,
        multipart: bool,
        stored: Stored,
    ) -> None:
        stored_method, stored_path, state, body_hash, status, kept, body = stored
        if (stored_method, stored_path) != (method, path):
            await _drain(receive, multipart)
            await _error(send, IdempotencyConflictError(fields=["Idempotency-Key"]))
            return
        if state != "fertig" or status is None:
            await _drain(receive, multipart)
            await _error(send, IdempotencyPendingError(), [(b"retry-after", b"1")])
            return
        if await _drain(receive, multipart) != body_hash:
            await _error(send, IdempotencyConflictError(fields=["Idempotency-Key"]))
            return
        content = body or b""
        headers = [(k.encode("latin-1"), v.encode("latin-1")) for k, v in kept.items()]
        headers += [(b"content-length", str(len(content)).encode()), (REPLAY_HEADER, b"true")]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": content})

    async def _first(
        self, scope: Scope, receive: Receive, send: Send, owner: str, key: str, multipart: bool
    ) -> None:
        digest = hashlib.sha256()
        status = 500
        kept: dict[str, str] = {}
        chunks: list[bytes] = []
        size = 0

        async def hashing_receive() -> Message:
            message = await receive()
            if message["type"] == "http.request":
                digest.update(message.get("body", b""))
            return message

        async def capturing_send(message: Message) -> None:
            nonlocal status, size
            if message["type"] == "http.response.start":
                status = int(message["status"])
                for name, value in message.get("headers", []):
                    if name.lower() in KEPT_HEADERS:
                        kept[name.decode("latin-1").lower()] = value.decode("latin-1")
            elif message["type"] == "http.response.body":
                part = message.get("body", b"")
                size += len(part)
                if size <= MAX_BODY:
                    chunks.append(part)
            await send(message)

        from feldblick.db import session as db_session

        try:
            await self.app(scope, hashing_receive, capturing_send)
        except BaseException:
            async with db_session.session_scope() as db:
                await db.execute(_forget(owner, key))
            raise
        async with db_session.session_scope() as db:
            if status >= 500 or status in NOT_STORED or size > MAX_BODY:
                await db.execute(_forget(owner, key))
                return
            record = await db.get(IdempotencyRecord, (owner, key))
            if record is None:
                return
            record.state = "fertig"
            record.body_sha256 = MULTIPART if multipart else digest.hexdigest()
            record.status_code = status
            record.headers = kept
            record.body = b"".join(chunks)


def _forget(owner: str, key: str) -> Any:
    return delete(IdempotencyRecord).where(
        IdempotencyRecord.owner_hash == owner, IdempotencyRecord.key == key
    )
