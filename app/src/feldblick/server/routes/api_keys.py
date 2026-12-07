"""Eigene API-Schlüssel anlegen, ansehen und widerrufen."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from feldblick import apikeys, audit
from feldblick.config import utcnow
from feldblick.db.models import ApiKey
from feldblick.errors import NotFoundError, PermissionDeniedError, ValidationFailedError
from feldblick.server.deps import (
    Access,
    CurrentPrincipal,
    DbSession,
    access,
    can_access_project,
    one_time_secret,
)

router = APIRouter(prefix="/api/v1/api-keys", tags=["Schlüssel"])


class KeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    project_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    scopes: list[str] = Field(min_length=1)
    days: int | None = Field(default=365, ge=1, le=3650)
    per_minute: int = Field(default=60, ge=1, le=6000)


class KeyInfo(BaseModel):
    id: str
    name: str
    prefix: str
    project_ids: list[str]
    scopes: list[str]
    per_minute: int
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime


class NewKeyInfo(KeyInfo):
    secret: str


def _info(key: ApiKey) -> KeyInfo:
    return KeyInfo(
        id=str(key.id),
        name=key.name,
        prefix=key.prefix,
        project_ids=list(key.project_ids),
        scopes=list(key.scopes),
        per_minute=key.rate_limit_per_minute,
        expires_at=key.expires_at,
        revoked_at=key.revoked_at,
        last_used_at=key.last_used_at,
        created_at=key.created_at or utcnow(),
    )


@router.get("", dependencies=[access(Access.CONTRIBUTOR)])
async def list_keys(principal: CurrentPrincipal, db: DbSession) -> list[KeyInfo]:
    """Eigene API-Schlüssel ohne Geheimnis, auch widerrufene."""
    rows = await db.scalars(
        select(ApiKey).where(ApiKey.account_id == principal.account_id).order_by(ApiKey.created_at)
    )
    return [_info(k) for k in rows]


@router.post("", status_code=201, dependencies=[access(Access.CONTRIBUTOR)])
async def create_key(payload: KeyRequest, principal: CurrentPrincipal, db: DbSession) -> NewKeyInfo:
    """Legt einen Schlüssel an. Der Klartext erscheint nur in dieser Antwort."""
    for project_id in payload.project_ids:
        if not await can_access_project(db, principal, project_id):
            raise PermissionDeniedError("projekt")
    try:
        new = apikeys.create(
            payload.name,
            principal.account_id,
            payload.project_ids,
            payload.scopes,
            apikeys.default_expiry(payload.days) if payload.days else None,
            payload.per_minute,
        )
    except ValueError:
        raise ValidationFailedError(fields=["scopes"]) from None
    db.add(new.key)
    await db.flush()
    await db.refresh(new.key)
    await audit.record(
        db,
        actor=principal.account_id,
        action=audit.API_KEY_CREATE,
        object_type="api_key",
        object_id=new.key.id,
        after={"name": new.key.name, "projekte": new.key.project_ids, "rechte": new.key.scopes},
    )
    info = _info(new.key)
    one_time_secret(info)
    return NewKeyInfo(**info.model_dump(), secret=new.secret)


@router.delete("/{key_id}", status_code=204, dependencies=[access(Access.CONTRIBUTOR)])
async def revoke_key(key_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> Response:
    """Widerruft einen eigenen Schlüssel. Er gilt sofort nicht mehr."""
    key = await db.get(ApiKey, key_id)
    if key is None or key.account_id != principal.account_id:
        raise NotFoundError()
    if key.revoked_at is None:
        key.revoked_at = utcnow()
        await audit.record(
            db,
            actor=principal.account_id,
            action=audit.API_KEY_REVOKE,
            object_type="api_key",
            object_id=key.id,
        )
    return Response(status_code=204)
