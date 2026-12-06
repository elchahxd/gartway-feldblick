"""Verwaltung: Konten mit Rollen und alle API-Schlüssel der Instanz."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from feldblick import audit
from feldblick.accounts import create_account, highest_role, roles_of, set_role
from feldblick.auth.passwords import MIN_LENGTH, hash_password
from feldblick.config import utcnow
from feldblick.db.models import Account, ApiKey, Role, Session
from feldblick.errors import AccountExistsError, NotFoundError, OwnAccountError
from feldblick.server.deps import Access, CurrentPrincipal, DbSession, access

router = APIRouter(prefix="/api/v1/admin", tags=["Verwaltung"])


class AccountRow(BaseModel):
    id: str
    email: str
    display_name: str
    role: str | None
    active: bool
    language: str
    created_at: datetime
    last_login_at: datetime | None
    api_keys: int
    sessions: int


class NewAccount(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    display_name: str = Field(min_length=1, max_length=120)
    role: Role
    password: str = Field(min_length=MIN_LENGTH, max_length=200)
    language: str = Field(default="de", pattern="^(de|en)$")


class AccountChange(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: Role | None = None
    active: bool | None = None
    password: str | None = Field(default=None, min_length=MIN_LENGTH, max_length=200)
    language: str | None = Field(default=None, pattern="^(de|en)$")


class KeyRow(BaseModel):
    id: str
    name: str
    prefix: str
    account_email: str
    scopes: list[str]
    project_ids: list[str]
    per_minute: int
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime


async def _row(db: DbSession, account: Account) -> AccountRow:
    now = utcnow()
    keys = await db.scalar(
        select(func.count())
        .select_from(ApiKey)
        .where(ApiKey.account_id == account.id, ApiKey.revoked_at.is_(None))
    )
    sessions = await db.scalar(
        select(func.count())
        .select_from(Session)
        .where(Session.account_id == account.id, Session.expires_at > now)
    )
    role = highest_role(await roles_of(db, account.id))
    return AccountRow(
        id=str(account.id),
        email=account.email,
        display_name=account.display_name,
        role=role.value if role else None,
        active=account.active,
        language=account.language,
        created_at=account.created_at,
        last_login_at=account.last_login_at,
        api_keys=int(keys or 0),
        sessions=int(sessions or 0),
    )


@router.get("/accounts", dependencies=[access(Access.ADMIN)])
async def list_accounts(db: DbSession) -> list[AccountRow]:
    """Alle Konten mit höchster Rolle, Zustand, letzter Anmeldung und Zahl der Schlüssel."""
    accounts = (await db.scalars(select(Account).order_by(Account.email))).all()
    return [await _row(db, a) for a in accounts]


@router.post("/accounts", status_code=201, dependencies=[access(Access.ADMIN)])
async def add_account(
    payload: NewAccount, principal: CurrentPrincipal, db: DbSession
) -> AccountRow:
    """Legt ein Konto mit Startpasswort an. Das Passwort erscheint nirgends."""
    try:
        account = await create_account(
            db, payload.email, payload.display_name, payload.password, payload.role
        )
    except ValueError:
        raise AccountExistsError() from None
    account.language = payload.language
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action=audit.ACCOUNT_CREATE,
        object_type="account",
        object_id=account.id,
        after={"email": account.email, "rolle": payload.role.value},
    )
    return await _row(db, account)


@router.patch("/accounts/{account_id}", dependencies=[access(Access.ADMIN)])
async def change_account(
    account_id: uuid.UUID, payload: AccountChange, principal: CurrentPrincipal, db: DbSession
) -> AccountRow:
    """Ändert Name, Rolle, Sprache, Zustand oder Passwort. Sperren beendet alle Sitzungen."""
    account = await db.get(Account, account_id, with_for_update=True)
    if account is None:
        raise NotFoundError()
    own = account.id == principal.account_id
    if own and (payload.active is False or (payload.role and payload.role != Role.ADMIN)):
        raise OwnAccountError()
    before_role = highest_role(await roles_of(db, account.id))
    before = {"name": account.display_name, "aktiv": account.active, "sprache": account.language}
    if payload.display_name is not None:
        account.display_name = payload.display_name.strip()
    if payload.language is not None:
        account.language = payload.language
    if payload.password is not None:
        account.password_hash = hash_password(payload.password)
        await db.execute(delete(Session).where(Session.account_id == account.id))
    if payload.active is not None and payload.active != account.active:
        account.active = payload.active
        if not payload.active:
            await db.execute(delete(Session).where(Session.account_id == account.id))
            await audit.record(
                db,
                actor=principal.account_id,
                action=audit.ACCOUNT_LOCK,
                object_type="account",
                object_id=account.id,
                before={"aktiv": True},
                after={"aktiv": False},
            )
    if payload.role is not None and payload.role != before_role:
        await set_role(db, account, payload.role)
        await audit.record(
            db,
            actor=principal.account_id,
            action=audit.ROLE_CHANGE,
            object_type="account",
            object_id=account.id,
            before={"rolle": before_role.value if before_role else None},
            after={"rolle": payload.role.value},
        )
    await db.flush()
    after = {"name": account.display_name, "aktiv": account.active, "sprache": account.language}
    changed = {k: v for k, v in after.items() if before[k] != v}
    if changed or payload.password is not None:
        await audit.record(
            db,
            actor=principal.account_id,
            action=audit.ACCOUNT_UPDATE,
            object_type="account",
            object_id=account.id,
            before={k: before[k] for k in changed},
            after={**changed, **({"passwort": "neu gesetzt"} if payload.password else {})},
        )
    return await _row(db, account)


@router.get("/api-keys", dependencies=[access(Access.ADMIN)])
async def list_all_keys(db: DbSession) -> list[KeyRow]:
    """Alle API-Schlüssel mit Präfix, Inhaber, Rechten und letzter Nutzung, nie im Klartext."""
    rows = (
        await db.execute(
            select(ApiKey, Account.email)
            .join(Account, Account.id == ApiKey.account_id)
            .order_by(ApiKey.created_at.desc())
        )
    ).all()
    return [
        KeyRow(
            id=str(k.id),
            name=k.name,
            prefix=k.prefix,
            account_email=email,
            scopes=list(k.scopes),
            project_ids=[str(p) for p in k.project_ids],
            per_minute=k.rate_limit_per_minute,
            expires_at=k.expires_at,
            revoked_at=k.revoked_at,
            last_used_at=k.last_used_at,
            created_at=k.created_at,
        )
        for k, email in rows
    ]


@router.delete("/api-keys/{key_id}", status_code=204, dependencies=[access(Access.ADMIN)])
async def revoke_any_key(key_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> Response:
    """Widerruft einen Schlüssel eines beliebigen Kontos."""
    key = await db.get(ApiKey, key_id)
    if key is None:
        raise NotFoundError()
    if key.revoked_at is None:
        key.revoked_at = utcnow()
        await audit.record(
            db,
            actor=principal.account_id,
            action=audit.API_KEY_REVOKE,
            object_type="api_key",
            object_id=key.id,
            after={"durch": "verwaltung"},
        )
    return Response(status_code=204)
