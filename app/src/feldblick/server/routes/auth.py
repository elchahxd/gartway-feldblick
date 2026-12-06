"""Anmeldung, Abmeldung und eigenes Konto."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from feldblick.accounts import ROLE_ORDER, roles_of
from feldblick.auth import ratelimit
from feldblick.auth.passwords import hash_password, needs_rehash, verify_password
from feldblick.auth.sessions import (
    COOKIE_NAME,
    Principal,
    create_session,
    csrf_token,
    end_session,
)
from feldblick.config import Settings
from feldblick.db.models import Account
from feldblick.errors import LoginFailedError, RateLimitedError
from feldblick.server.deps import (
    Access,
    ApiScope,
    AppSettings,
    CurrentPrincipal,
    DbSession,
    access,
)

router = APIRouter(prefix="/api/v1", tags=["Anmeldung"])


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


class AccountInfo(BaseModel):
    id: str
    email: str
    display_name: str
    language: str
    roles: list[str]
    via: str
    csrf_token: str | None


def _client_address(request: Request) -> str:
    return request.client.host if request.client else "unbekannt"


def _set_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=max_age,
        httponly=True,
        secure=True,
        samesite="strict",
        path="/",
    )


@router.post("/auth/login", dependencies=[access(Access.PUBLIC)])
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
) -> AccountInfo:
    """Meldet mit E-Mail-Adresse und Passwort an und vergibt eine neue Sitzungskennung."""
    email = payload.email.strip().lower()
    address = _client_address(request)
    if await ratelimit.is_blocked(db, email, address):
        raise RateLimitedError()
    account = await db.scalar(select(Account).where(Account.email == email))
    valid = verify_password(account.password_hash if account else None, payload.password)
    if account is None or not valid or not account.active:
        await ratelimit.record_attempt(db, email, address, success=False)
        await db.commit()
        raise LoginFailedError()
    await ratelimit.record_attempt(db, email, address, success=True)
    if needs_rehash(account.password_hash):
        account.password_hash = hash_password(payload.password)
    token = await create_session(db, settings, account, request.cookies.get(COOKIE_NAME))
    _set_cookie(response, token, settings.session_max_hours * 3600)
    roles = await roles_of(db, account.id)
    return AccountInfo(
        id=str(account.id),
        email=account.email,
        display_name=account.display_name,
        language=account.language,
        roles=[r.value for r in ROLE_ORDER if r in roles],
        via="session",
        csrf_token=csrf_token(settings, token),
    )


@router.post("/auth/logout", status_code=204, dependencies=[access(Access.CONTRIBUTOR)])
async def logout(principal: CurrentPrincipal, response: Response, db: DbSession) -> Response:
    """Beendet die Sitzung."""
    if principal.session_token:
        await end_session(db, principal.session_token)
    response.status_code = 204
    response.delete_cookie(COOKIE_NAME, path="/", secure=True, httponly=True, samesite="strict")
    return response


@router.get("/me", dependencies=[access(Access.CONTRIBUTOR, ApiScope.READ)])
async def me(principal: CurrentPrincipal, settings: AppSettings) -> AccountInfo:
    """Angemeldetes Konto mit Rollen und, bei einer Sitzung, CSRF-Token."""
    return account_info(principal, settings)


def account_info(principal: Principal, settings: Settings) -> AccountInfo:
    return AccountInfo(
        id=str(principal.account_id),
        email=principal.email,
        display_name=principal.display_name,
        language=principal.language,
        roles=[r.value for r in ROLE_ORDER if r in principal.roles],
        via=principal.via,
        csrf_token=csrf_token(settings, principal.session_token)
        if principal.session_token
        else None,
    )
