"""Idempotenzschlüssel für schreibende Anfragen an `/api/v1/`.

Trägt eine Anfrage mit POST, PUT, PATCH oder DELETE die Kopfzeile `Idempotency-Key`,
bearbeitet die Anwendung sie je Absender und Schlüssel genau einmal. Eine Wiederholung mit
gleichem Inhalt erhält die gespeicherte Antwort mit `Idempotent-Replayed: true`. Ein anderer
Inhalt, eine andere Methode oder ein anderer Pfad unter demselben Schlüssel ergibt 422, eine
noch laufende Bearbeitung 409.

Vor jeder Wiederholung gelten dieselben Prüfungen wie für die Route selbst: Anmeldung, Rolle,
Recht des Schlüssels, Herkunft und CSRF. Dazu kommt der Zugang zu jedem Projekt, das die erste
Anfrage geprüft hat. Eine Antwort mit einem Geheimnis, das nur einmal erscheint, legt die
Anwendung nie ab. Sie bewahrt dafür eine Bestätigung der Anlage ohne Geheimnis auf, und eine
Wiederholung erhält 409 mit dieser Bestätigung.

Bei `multipart/form-data` vergleicht der Server nur Methode und Pfad, weil Programme das
Trennzeichen zwischen den Teilen bei jedem Versand neu wählen. Dasselbe gilt für Routen, die
keinen Inhalt lesen.

Der Absender ist der Hash seines API-Schlüssels oder Sitzungscookies. Gespeichert werden Status,
einige Kopfzeilen und die Antwort bis 1 MB, nie die Anfrage selbst. Nicht gespeichert werden
Antworten mit Status ab 500, abgewiesene Anfragen mit 401, 403 oder 429 und Anfragen, deren
Inhalt nicht vollständig ankam. Sie lassen sich mit demselben Schlüssel erneut senden. Bleibt
eine Bearbeitung länger als `PENDING_LIMIT` offen, etwa weil der Prozess beendet wurde, übernimmt
die nächste Anfrage mit demselben Schlüssel den Eintrag. Der Löschjob entfernt Einträge nach
24 Stunden.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from feldblick.auth.sessions import COOKIE_NAME
from feldblick.db.models import IdempotencyRecord
from feldblick.errors import (
    AppError,
    AuthenticationError,
    ConflictError,
    PermissionDeniedError,
    ValidationFailedError,
)
from feldblick.logs import get_logger, request_id_var
from feldblick.server.deps import (
    Attempt,
    Guard,
    attempt_var,
    can_access_project,
    optional_principal,
    rule_of,
)

log = get_logger("feldblick.idempotency")

HEADER = b"idempotency-key"
REPLAY_HEADER = b"idempotent-replayed"
METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
PREFIX = "/api/v1/"
MAX_BODY = 1_000_000
KEPT_HEADERS = (b"content-type", b"location", b"etag")
LIFETIME = timedelta(hours=24)
PENDING_LIMIT = timedelta(minutes=15)
NOT_STORED = frozenset({401, 403, 429})
VALID_KEY = re.compile(r"^[\x21-\x7e]{1,200}$")
# Statt eines Hashs: nur Methode und Pfad vergleichen.
ANY_BODY = "beliebig"
RUNNING = "laeuft"
DONE = "fertig"


class IdempotencyConflictError(ValidationFailedError):
    code = "idempotenz_konflikt"
    message_de = "Dieser Idempotenzschlüssel gehört zu einer anderen Anfrage."
    message_en = "This idempotency key belongs to a different request."


class IdempotencyPendingError(ConflictError):
    code = "idempotenz_laeuft"
    message_de = "Eine Anfrage mit diesem Idempotenzschlüssel wird noch bearbeitet."
    message_en = "A request with this idempotency key is still being processed."


class IdempotencySecretError(ConflictError):
    """Wiederholung einer Anlage, deren Geheimnis nur in der ersten Antwort stand."""

    code = "idempotenz_geheimnis"
    message_de = (
        "Diese Anfrage wurde bereits ausgeführt. Ihr Geheimnis erscheint nur in der ersten Antwort."
    )
    message_en = (
        "This request was already carried out. Its secret appears only in the first response."
    )

    def payload(self, request_id: str | None) -> dict[str, Any]:
        body = super().payload(request_id)
        body["error"]["resource"] = self.context.get("resource") or {}
        return body


@dataclass(frozen=True)
class Stored:
    method: str
    path: str
    state: str
    body_sha256: str | None
    status_code: int | None
    headers: dict[str, Any]
    body: bytes | None
    project_ids: list[str]
    secret_withheld: bool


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
    if "retry_after" in exc.context:
        headers.append((b"retry-after", str(int(exc.context["retry_after"])).encode()))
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
    return ANY_BODY if multipart else digest.hexdigest()


def _route_rule(method: str, path: str) -> Any:
    """Zugriffsregel der Route, die die Anfrage bearbeiten würde."""
    from feldblick.server.app import api_routes

    for route in api_routes():
        if method in (route.methods or ()) and route.path_regex.match(path):
            return rule_of(route)
    return None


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
            claimed = await db.scalar(
                insert(IdempotencyRecord)
                .values(owner_hash=owner, key=key, method=method, path=path, state=RUNNING)
                .on_conflict_do_nothing()
                .returning(IdempotencyRecord.created_at)
            )
            if claimed is None:
                # Eine Bearbeitung, die nie abgeschlossen wurde, übernimmt die neue Anfrage.
                claimed = await db.scalar(
                    update(IdempotencyRecord)
                    .where(
                        IdempotencyRecord.owner_hash == owner,
                        IdempotencyRecord.key == key,
                        IdempotencyRecord.state == RUNNING,
                        IdempotencyRecord.created_at < func.now() - PENDING_LIMIT,
                    )
                    .values(method=method, path=path, created_at=func.now(), project_ids=[])
                    .returning(IdempotencyRecord.created_at)
                )
            if claimed is None:
                existing = await db.scalar(
                    select(IdempotencyRecord).where(
                        IdempotencyRecord.owner_hash == owner, IdempotencyRecord.key == key
                    )
                )
                if existing is not None:
                    stored = Stored(
                        existing.method,
                        existing.path,
                        existing.state,
                        existing.body_sha256,
                        existing.status_code,
                        dict(existing.headers),
                        existing.body,
                        list(existing.project_ids or []),
                        bool(existing.secret_withheld),
                    )
        if claimed is not None:
            await self._first(scope, receive, send, owner, key, claimed, multipart)
            return
        refusal = await self._authorize(scope, receive, stored.project_ids if stored else [])
        if refusal is not None:
            log.info("wiederholung_abgelehnt", extra={"code": refusal.code})
            await _error(send, refusal)
        elif stored is None:
            await _error(send, IdempotencyPendingError(), [(b"retry-after", b"1")])
        else:
            await self._replay(receive, send, method, path, multipart, stored)

    async def _authorize(
        self, scope: Scope, receive: Receive, project_ids: list[str]
    ) -> AppError | None:
        """Prüft Anmeldung und Rechte wie die Route selbst, bevor eine Wiederholung antwortet."""
        settings = getattr(getattr(scope.get("app"), "state", None), "settings", None)
        if settings is None:
            return PermissionDeniedError()
        rule = _route_rule(str(scope["method"]), str(scope["path"]))
        request = Request(scope, receive)
        from feldblick.db import session as db_session

        try:
            async with db_session.session_scope() as db:
                if rule is not None:
                    principal = await Guard(rule.access, rule.api)(request, settings, db)
                else:
                    principal = await optional_principal(request, db, settings)
                    if principal is None:
                        raise AuthenticationError()
                for value in project_ids:
                    if principal is None or not await can_access_project(
                        db, principal, uuid.UUID(value)
                    ):
                        raise PermissionDeniedError("projekt")
        except AppError as exc:
            return exc
        return None

    async def _replay(
        self,
        receive: Receive,
        send: Send,
        method: str,
        path: str,
        multipart: bool,
        stored: Stored,
    ) -> None:
        if (stored.method, stored.path) != (method, path):
            await _drain(receive, multipart)
            await _error(send, IdempotencyConflictError(fields=["Idempotency-Key"]))
            return
        if stored.state != DONE or stored.status_code is None:
            await _drain(receive, multipart)
            await _error(send, IdempotencyPendingError(), [(b"retry-after", b"1")])
            return
        received = await _drain(receive, multipart)
        if stored.body_sha256 != ANY_BODY and received != stored.body_sha256:
            await _error(send, IdempotencyConflictError(fields=["Idempotency-Key"]))
            return
        content = stored.body or b""
        if stored.secret_withheld:
            confirmation = json.loads(content) if content else {}
            await _error(
                send, IdempotencySecretError(resource=confirmation), [(REPLAY_HEADER, b"true")]
            )
            return
        headers = [(k.encode("latin-1"), v.encode("latin-1")) for k, v in stored.headers.items()]
        headers += [(b"content-length", str(len(content)).encode()), (REPLAY_HEADER, b"true")]
        await send(
            {"type": "http.response.start", "status": stored.status_code, "headers": headers}
        )
        await send({"type": "http.response.body", "body": content})

    async def _first(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        owner: str,
        key: str,
        claimed: datetime,
        multipart: bool,
    ) -> None:
        """Bearbeitet die Anfrage und hält das Ergebnis fest.

        `claimed` ist der Zeitpunkt, zu dem diese Bearbeitung den Eintrag übernommen hat. Hat
        eine spätere Anfrage ihn seitdem übernommen, bleibt ihr Eintrag unberührt."""
        digest = hashlib.sha256()
        status = 500
        kept: dict[str, str] = {}
        chunks: list[bytes] = []
        size = 0
        complete = aborted = False

        async def hashing_receive() -> Message:
            nonlocal complete, aborted
            message = await receive()
            if message["type"] == "http.request":
                digest.update(message.get("body", b""))
                if not message.get("more_body"):
                    complete = True
            elif message["type"] == "http.disconnect" and not complete:
                aborted = True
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

        attempt = Attempt()
        token = attempt_var.set(attempt)
        try:
            await self.app(scope, hashing_receive, capturing_send)
        except BaseException:
            async with db_session.session_scope() as db:
                await db.execute(_forget(owner, key, claimed))
            raise
        finally:
            attempt_var.reset(token)
        async with db_session.session_scope() as db:
            # Brach die Verbindung ab, bevor der Inhalt vollständig ankam, wurde die Anfrage
            # nicht bearbeitet. Der Schlüssel bleibt dann für einen neuen Versuch frei.
            if aborted or status >= 500 or status in NOT_STORED or size > MAX_BODY:
                await db.execute(_forget(owner, key, claimed))
                return
            record = await db.scalar(
                select(IdempotencyRecord)
                .where(
                    IdempotencyRecord.owner_hash == owner,
                    IdempotencyRecord.key == key,
                    IdempotencyRecord.created_at == claimed,
                    IdempotencyRecord.state == RUNNING,
                )
                .with_for_update()
            )
            if record is None:
                return
            record.state = DONE
            # Las die Route den Inhalt nicht, hängt ihre Antwort nicht von ihm ab.
            record.body_sha256 = ANY_BODY if multipart or not complete else digest.hexdigest()
            record.status_code = status
            record.project_ids = sorted(str(p) for p in attempt.projects)
            if attempt.confirmation is not None:
                record.secret_withheld = True
                record.headers = {"content-type": "application/json"}
                record.body = json.dumps(
                    attempt.confirmation, ensure_ascii=False, separators=(",", ":")
                ).encode()
            else:
                record.headers = kept
                record.body = b"".join(chunks)


def _forget(owner: str, key: str, claimed: datetime) -> Any:
    return delete(IdempotencyRecord).where(
        IdempotencyRecord.owner_hash == owner,
        IdempotencyRecord.key == key,
        IdempotencyRecord.created_at == claimed,
        IdempotencyRecord.state == RUNNING,
    )
