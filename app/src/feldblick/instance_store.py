"""Ablage der fachlichen Einstellungen in der Datenbank.

Beim ersten Start legt der Server den Datensatz mit den Startwerten aus
`INSTANCE_CONFIG_FILE` an. Danach gelten nur noch die Werte aus der Datenbank,
Änderungen kommen über die Verwaltung und stehen im Audit.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import audit
from feldblick.db.models import InstanceSettingsRow
from feldblick.instance import STORED, InstanceSettings, load_instance_defaults

# Werte, die nur mit eigener Prüfung geändert werden (bereinigtes Logo).
PROTECTED = frozenset({"logo_svg"})


async def current(db: AsyncSession) -> InstanceSettings:
    row = await db.get(InstanceSettingsRow, 1)
    if row is None:
        return InstanceSettings()
    return stored(row.values)


def stored(values: dict[str, Any]) -> InstanceSettings:
    """Liest gespeicherte Werte ohne die Prüfungen, die nur für neue Eingaben gelten."""
    return InstanceSettings.model_validate(values, context={STORED: True})


async def seed(db: AsyncSession, path: Path | None) -> bool:
    """Legt die Einstellungen mit den Startwerten an, falls es sie noch nicht gibt."""
    values = load_instance_defaults(path).model_dump(mode="json")
    statement = (
        insert(InstanceSettingsRow)
        .values(id=1, values=values)
        .on_conflict_do_nothing(index_elements=["id"])
    )
    result = await db.execute(statement)
    return bool(getattr(result, "rowcount", 0))


def merge(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """Überträgt Änderungen in verschachtelte Abschnitte, ohne Geschwister zu verlieren."""
    merged = dict(base)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def difference(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Nur die geänderten Werte, verschachtelt wie im Original."""
    changed: dict[str, Any] = {}
    for key, value in after.items():
        old = before.get(key)
        if isinstance(value, dict) and isinstance(old, dict):
            inner = difference(old, value)
            if inner:
                changed[key] = inner
        elif value != old:
            changed[key] = value
    return changed


def _pick(values: dict[str, Any], shape: dict[str, Any]) -> dict[str, Any]:
    """Die Werte aus `values` an den Stellen, die `shape` nennt."""
    return {
        key: _pick(values.get(key) or {}, inner) if isinstance(inner, dict) else values.get(key)
        for key, inner in shape.items()
    }


async def update(
    db: AsyncSession,
    actor: uuid.UUID | None,
    changes: dict[str, Any],
    *,
    action: str = audit.SETTINGS_UPDATE,
) -> InstanceSettings:
    """Prüft und speichert Änderungen. Ungültige Werte lösen einen Prüffehler aus.

    Nur geänderte Werte werden neu geprüft. Eine Akzentfarbe aus älteren Startwerten
    bleibt gültig, bis jemand sie ändert."""
    row = await db.get(InstanceSettingsRow, 1, with_for_update=True)
    before = (stored(row.values) if row is not None else InstanceSettings()).model_dump(mode="json")
    merged = merge(before, changes)
    unchanged_accent = merged.get("accent_color") == before.get("accent_color")
    updated = InstanceSettings.model_validate(merged, context={STORED: unchanged_accent})
    after = updated.model_dump(mode="json")
    if row is None:
        row = InstanceSettingsRow(id=1, values=after, updated_by=actor)
        db.add(row)
    else:
        row.values = after
        row.updated_by = actor
    await db.flush()
    changed = difference(before, after)
    if changed:
        await audit.record(
            db,
            actor=actor,
            action=action,
            object_type="instance_settings",
            object_id="1",
            before=_pick(before, changed),
            after=changed,
        )
    return updated
