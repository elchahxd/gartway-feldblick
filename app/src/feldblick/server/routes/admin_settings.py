"""Fachliche Einstellungen der Instanz für die Administration."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body
from pydantic import BaseModel, Field, ValidationError

from feldblick import audit, instance_store, svg
from feldblick.colors import check_accent
from feldblick.db.models import InstanceSettingsRow
from feldblick.errors import LogoRejectedError, ValidationFailedError
from feldblick.instance import InstanceSettings
from feldblick.server.deps import Access, CurrentPrincipal, DbSession, access

router = APIRouter(prefix="/api/v1/admin", tags=["Verwaltung"])


@router.get("/settings", dependencies=[access(Access.ADMIN)])
async def read_settings(db: DbSession) -> InstanceSettings:
    """Aktuelle fachliche Einstellungen."""
    return await instance_store.current(db)


@router.patch("/settings", dependencies=[access(Access.ADMIN)])
async def change_settings(
    principal: CurrentPrincipal,
    db: DbSession,
    changes: dict[str, Any] = Body(default_factory=dict),  # noqa: B008
) -> InstanceSettings:
    """Ändert einzelne Werte. Abschnitte wie `review` werden zusammengeführt."""
    blocked = sorted(instance_store.PROTECTED & changes.keys())
    if blocked:
        raise ValidationFailedError(fields=blocked)
    try:
        return await instance_store.update(db, principal.account_id, changes)
    except ValidationError as error:
        fields = sorted({".".join(str(p) for p in e["loc"]) for e in error.errors()})
        raise ValidationFailedError(fields=fields) from error


class LogoUpload(BaseModel):
    svg: str | None = Field(default=None, max_length=svg.MAX_BYTES)


class LogoResult(BaseModel):
    logo_svg: str | None
    removed_elements: list[str]
    removed_attributes: list[str]


@router.put("/settings/logo", dependencies=[access(Access.ADMIN)])
async def change_logo(
    payload: LogoUpload, principal: CurrentPrincipal, db: DbSession
) -> LogoResult:
    """Setzt das Logo als bereinigtes SVG oder entfernt es. Was entfernt wurde, steht in der
    Antwort und im Audit, das Logo selbst nicht."""
    if payload.svg is None or not payload.svg.strip():
        cleaned = None
        removed_elements: list[str] = []
        removed_attributes: list[str] = []
    else:
        try:
            result = svg.sanitize(payload.svg)
        except svg.SvgRejectedError as error:
            raise LogoRejectedError(fields=[error.reason]) from None
        cleaned = result.svg
        removed_elements, removed_attributes = result.removed_elements, result.removed_attributes
    row = await db.get(InstanceSettingsRow, 1, with_for_update=True)
    values = dict(row.values) if row is not None else InstanceSettings().model_dump(mode="json")
    had_logo = bool(values.get("logo_svg"))
    values["logo_svg"] = cleaned
    if row is None:
        db.add(InstanceSettingsRow(id=1, values=values, updated_by=principal.account_id))
    else:
        row.values = values
        row.updated_by = principal.account_id
    await db.flush()
    await audit.record(
        db,
        actor=principal.account_id,
        action=audit.SETTINGS_UPDATE,
        object_type="instance_settings",
        object_id="1",
        before={"logo": had_logo},
        after={
            "logo": cleaned is not None,
            "entfernte_elemente": removed_elements,
            "entfernte_attribute": removed_attributes,
        },
    )
    return LogoResult(
        logo_svg=cleaned,
        removed_elements=removed_elements,
        removed_attributes=removed_attributes,
    )


@router.get("/contrast", dependencies=[access(Access.ADMIN)])
async def contrast(color: str) -> dict[str, object]:
    """Kontrast einer Akzentfarbe zu den Flächen und zur Schrift auf dem Akzent."""
    try:
        return check_accent(color).as_json()
    except ValueError:
        raise ValidationFailedError(fields=["color"]) from None
