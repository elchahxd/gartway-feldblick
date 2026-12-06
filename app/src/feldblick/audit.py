"""Audit-Dienst für Begutachtung, Freigaben, Exporte, Rollen, Einstellungen und Betrieb.

Jeder Eintrag nennt Person, Zeitpunkt, Gegenstand, Vorher und Nachher. Für ein
Konto steht nur die Kennung im Eintrag, nie Name oder E-Mail-Adresse. Geheimnisse
werden vor dem Speichern geschwärzt.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import Account, AuditEvent
from feldblick.logs import redact, request_id_var

# Aktionen
ACCOUNT_CREATE = "konto.anlegen"
ACCOUNT_UPDATE = "konto.aendern"
ACCOUNT_LOCK = "konto.sperren"
ROLE_CHANGE = "konto.rollen"
API_KEY_CREATE = "schluessel.anlegen"
API_KEY_REVOKE = "schluessel.widerrufen"
PROJECT_CREATE = "projekt.anlegen"
PROJECT_UPDATE = "projekt.aendern"
MEMBER_ADD = "projekt.mitglied_hinzu"
MEMBER_REMOVE = "projekt.mitglied_entfernt"
SURVEY_CREATE = "erhebung.anlegen"
SURVEY_UPDATE = "erhebung.aendern"
SURVEY_CLOSE = "erhebung.abschliessen"
REVIEW = "begutachtung"
REVIEW_SECOND = "begutachtung.zweitpruefung"
SUMMARY_EDIT = "beschreibung.bearbeiten"
SUMMARY_RELEASE = "beschreibung.freigeben"
EXPORT = "export"
EXPORT_REQUEST = "export.anfordern"
EXPORT_DOWNLOAD = "export.herunterladen"
SETTINGS_UPDATE = "einstellungen.aendern"
MODEL_SWITCH = "modell.wechseln"
MODEL_CONFIG = "modell.konfiguration"
GPU_START = "gpu.start"
GPU_STOP = "gpu.stopp"
SERVICE_TOGGLE = "dienst.schalten"
JOB_CANCEL = "auftrag.abbrechen"
JOB_RETRY = "auftrag.wiederholen"
DELETE = "loeschung"
RETENTION = "aufbewahrung.loeschen"
VALIDATION_START = "validierung.starten"
PUBLIC_RELEASE = "erhebung.oeffentlich"
REPORT_UPLOAD = "bericht.hochladen"
REPORT_PROCESS = "bericht.verarbeiten"
REPORT_DELETE = "bericht.loeschen"

_DROP = {"password_hash", "logo_svg", "key_hash", "csrf_hash", "id_hash"}


def _clean(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if data is None:
        return None
    filtered = {k: v for k, v in data.items() if k not in _DROP}
    result = redact(filtered)
    return result if isinstance(result, dict) else None


async def record(
    session: AsyncSession,
    *,
    actor: Account | uuid.UUID | None,
    action: str,
    object_type: str,
    object_id: str | uuid.UUID | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    actor_label: str | None = None,
) -> AuditEvent:
    """Legt einen unveränderlichen Eintrag im Protokoll an."""
    actor_id = actor.id if isinstance(actor, Account) else actor
    event = AuditEvent(
        actor_id=actor_id,
        actor_label=str(actor_id) if actor_id else actor_label or "System",
        action=action,
        object_type=object_type,
        object_id=str(object_id) if object_id is not None else None,
        before=_clean(before),
        after=_clean(after),
        request_id=request_id_var.get(),
    )
    session.add(event)
    await session.flush()
    return event
