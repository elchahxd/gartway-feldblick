"""Abhängigkeiten der Routen: Datenbanksitzung, angemeldete Person, Zugriffsklasse.

Jede Route trägt genau eine Zugriffsklasse. Sie legt fest, welche Rolle eine
Sitzung braucht und ob und mit welchem Recht ein API-Schlüssel die Route nutzen
darf. Der Zugang zu einem Projekt hängt zusätzlich an der Mitgliedschaft.
"""

from __future__ import annotations

import enum
import uuid
from collections.abc import AsyncIterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.auth.sessions import COOKIE_NAME, CSRF_HEADER, Principal, csrf_valid
from feldblick.auth.sessions import resolve_session as _resolve
from feldblick.config import Settings, utcnow
from feldblick.db import session as db_session
from feldblick.db.models import ProjectMember, Role
from feldblick.errors import (
    AuthenticationError,
    CsrfError,
    PermissionDeniedError,
    RequestLimitError,
    WorkerAuthError,
)

MUTATING = {"POST", "PUT", "PATCH", "DELETE"}
API_KEY_HEADER = "x-api-key"


@dataclass
class Attempt:
    """Was eine Anfrage mit Idempotenzschlüssel für spätere Wiederholungen festhält.

    `projects` sind die Projekte, deren Zugang die Anfrage geprüft hat. Vor einer Wiederholung
    prüft die Anwendung sie erneut. `confirmation` ersetzt eine Antwort mit einmaligem Geheimnis
    im Wiederholungsspeicher."""

    projects: set[uuid.UUID] = field(default_factory=set)
    confirmation: dict[str, Any] | None = None


attempt_var: ContextVar[Attempt | None] = ContextVar("idempotency_attempt", default=None)


def one_time_secret(confirmation: BaseModel) -> None:
    """Die Antwort enthält ein Geheimnis, das nur einmal erscheint.

    Der Wiederholungsspeicher bewahrt statt der Antwort nur diese Bestätigung ohne Geheimnis."""
    attempt = attempt_var.get()
    if attempt is not None:
        attempt.confirmation = confirmation.model_dump(mode="json")


class Access(enum.StrEnum):
    PUBLIC = "public"  # ohne Anmeldung
    CONTRIBUTOR = "contributor"  # Erfassung
    REVIEWER = "reviewer"  # Begutachtung
    MANAGER = "manager"  # Projektleitung
    ADMIN = "admin"  # Administration
    WORKER = "worker"  # Analyse-Worker mit Worker-Token
    SIGNED = "signed"  # kurzlebige signierte Adresse


class ApiScope(enum.StrEnum):
    READ = "lesen"
    JOBS = "auftraege"


REQUIRED_ROLE: dict[Access, Role] = {
    Access.CONTRIBUTOR: Role.CONTRIBUTOR,
    Access.REVIEWER: Role.REVIEWER,
    Access.MANAGER: Role.MANAGER,
    Access.ADMIN: Role.ADMIN,
}


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


async def get_db() -> AsyncIterator[AsyncSession]:
    """Sitzung je Anfrage. Der Commit läuft vor dem Senden der Antwort (scope "function")."""
    async with db_session.factory()() as session:
        try:
            yield session
            await session.commit()
        except BaseException:
            await session.rollback()
            raise


DbSession = Annotated[AsyncSession, Depends(get_db, scope="function")]
AppSettings = Annotated[Settings, Depends(get_settings)]


def _origin_ok(request: Request, settings: Settings) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return True
    expected = urlsplit(settings.app_url)
    actual = urlsplit(origin)
    same_app = (actual.scheme, actual.netloc) == (expected.scheme, expected.netloc)
    same_host = actual.netloc == request.headers.get("host")
    return same_app or same_host


def _raw_api_key(request: Request) -> str | None:
    raw = request.headers.get(API_KEY_HEADER)
    authorization = request.headers.get("authorization", "")
    if not raw and authorization.lower().startswith("bearer fbk_"):
        raw = authorization[7:].strip()
    return raw or None


async def optional_principal(
    request: Request, db: DbSession, settings: AppSettings
) -> Principal | None:
    """Person aus API-Schlüssel oder Sitzungscookie. Ein Schlüssel geht vor."""
    if hasattr(request.state, "principal"):
        cached: Principal | None = request.state.principal
        return cached
    from feldblick import apikeys

    principal: Principal | None = None
    raw_key = _raw_api_key(request)
    if raw_key is not None:
        found = await apikeys.lookup(db, raw_key)
        if found is None:
            raise AuthenticationError("schluessel")
        key, principal = found
        wait = apikeys.LIMITER.allow(key.id, key.rate_limit_per_minute)
        if wait is not None:
            raise RequestLimitError("schluessel", retry_after=wait + 1)
        key.last_used_at = utcnow()
    else:
        token = request.cookies.get(COOKIE_NAME)
        principal = await _resolve(db, settings, token) if token else None
    request.state.principal = principal
    return principal


@dataclass(frozen=True)
class Rule:
    access: Access
    api: ApiScope | None


class Guard:
    """Prüft Anmeldung, Rolle, Recht des Schlüssels und bei Sitzungen Herkunft und CSRF."""

    def __init__(self, access: Access, api: ApiScope | None) -> None:
        self.rule = Rule(access, api)

    async def __call__(
        self,
        request: Request,
        settings: AppSettings,
        db: DbSession,
    ) -> Principal | None:
        level = self.rule.access
        if level is Access.WORKER:
            token = request.headers.get("authorization", "")
            if not token.lower().startswith("bearer ") or not settings.worker_token_valid(
                token[7:].strip()
            ):
                raise WorkerAuthError()
            return None
        if level in (Access.PUBLIC, Access.SIGNED):
            return None
        mutating = request.method in MUTATING
        principal = await optional_principal(request, db, settings)
        if principal is None:
            raise AuthenticationError()
        if principal.via == "api_key":
            if self.rule.api is None or self.rule.api.value not in principal.scopes:
                raise PermissionDeniedError("schluessel_recht")
        elif mutating:
            if not _origin_ok(request, settings):
                raise CsrfError("herkunft")
            sitzung = principal.session_token
            if sitzung is None or not csrf_valid(
                settings, sitzung, request.headers.get(CSRF_HEADER)
            ):
                raise CsrfError()
        if not principal.has(REQUIRED_ROLE[level]):
            raise PermissionDeniedError()
        return principal


def access(level: Access, api: ApiScope | None = None) -> Any:
    """Zugriffsklasse einer Route. Jede Route muss genau eine tragen."""
    return Depends(Guard(level, api))


def rule_of(route: Any) -> Rule | None:
    for dependency in getattr(route, "dependencies", []):
        guard = getattr(dependency, "dependency", None)
        if isinstance(guard, Guard):
            return guard.rule
    return None


async def current_principal(
    principal: Annotated[Principal | None, Depends(optional_principal)],
) -> Principal:
    if principal is None:
        raise AuthenticationError()
    return principal


CurrentPrincipal = Annotated[Principal, Depends(current_principal)]
OptionalPrincipal = Annotated[Principal | None, Depends(optional_principal)]


async def can_access_project(db: AsyncSession, principal: Principal, project_id: uuid.UUID) -> bool:
    """Administration sieht alle Projekte, sonst zählt die Mitgliedschaft.

    Ein API-Schlüssel ist zusätzlich auf seine Projekte beschränkt. Ein bejahter Zugang wird
    für eine spätere Wiederholung derselben Anfrage vermerkt."""
    if principal.key_projects is not None and project_id not in principal.key_projects:
        return False
    allowed = principal.is_admin or (
        await db.scalar(
            select(ProjectMember.project_id).where(
                ProjectMember.project_id == project_id,
                ProjectMember.account_id == principal.account_id,
            )
        )
        is not None
    )
    attempt = attempt_var.get()
    if allowed and attempt is not None:
        attempt.projects.add(project_id)
    return allowed


async def require_project(db: AsyncSession, principal: Principal, project_id: uuid.UUID) -> None:
    if not await can_access_project(db, principal, project_id):
        raise PermissionDeniedError("projekt")


async def visible_project_ids(db: AsyncSession, principal: Principal) -> set[uuid.UUID] | None:
    """Projekte, die eine Person sehen darf. None bedeutet alle."""
    if principal.is_admin and principal.key_projects is None:
        return None
    if principal.is_admin:
        return set(principal.key_projects or set())
    rows = await db.scalars(
        select(ProjectMember.project_id).where(ProjectMember.account_id == principal.account_id)
    )
    members = set(rows.all())
    if principal.key_projects is not None:
        members &= set(principal.key_projects)
    return members
