"""Zwischenspeicher für Antworten externer Dienste.

Jede Antwort liegt je Dienst und vollständiger Abfrageadresse in `external_cache`,
mit Abrufzeit, Prüfsumme und Ablaufdatum. Ist ein Dienst abgeschaltet oder die
Anwendung im Offline-Betrieb, kommen Antworten nur aus dem Zwischenspeicher, auch
abgelaufene. Fehlt eine Antwort dann, meldet `fetch_json` den Dienst als nicht
verfügbar.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.db.models import ExternalCache
from feldblick.errors import ExternalServiceError, ServiceDisabledError
from feldblick.external import USER_AGENT, switches
from feldblick.jobs import queue
from feldblick.logs import get_logger

log = get_logger("feldblick.external")

DEFAULT_TTL_DAYS = 180


@dataclass(frozen=True)
class CachedResponse:
    service: str
    url: str
    content: Any
    sha256: str
    retrieved_at: datetime
    from_cache: bool
    stale: bool


def full_url(base: str, params: dict[str, Any] | None) -> str:
    if not params:
        return base
    # Listen werden zu wiederholten Parametern, etwa `license=CC0_1_0&license=CC_BY_4_0`.
    ordered = sorted(
        (k, str(item))
        for k, v in params.items()
        for item in (v if isinstance(v, list | tuple) else [v])
    )
    return f"{base}?{urlencode(ordered, safe=',')}"


def cache_key(service: str, url: str) -> str:
    return hashlib.sha256(f"{service}\n{url}".encode()).hexdigest()


def _digest(content: Any) -> str:
    raw = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


async def fetch_json(
    db: AsyncSession,
    settings: Settings,
    http: httpx.AsyncClient,
    service: str,
    base_url: str,
    params: dict[str, Any] | None = None,
    *,
    ttl_days: int = DEFAULT_TTL_DAYS,
) -> CachedResponse:
    """JSON-Antwort aus dem Zwischenspeicher oder vom Dienst, mit Rückgriff bei Fehlern."""
    url = full_url(base_url, params)
    key = cache_key(service, url)
    now = await queue.db_now(db)
    cached = await db.get(ExternalCache, key)
    if cached is not None and cached.expires_at > now:
        return CachedResponse(
            service, url, cached.content, cached.sha256, cached.retrieved_at, True, False
        )
    if not await switches.service_enabled(db, settings, service):
        if cached is not None:
            return CachedResponse(
                service, url, cached.content, cached.sha256, cached.retrieved_at, True, True
            )
        raise ServiceDisabledError(service)
    try:
        response = await http.get(url, headers={"user-agent": USER_AGENT}, timeout=30)
        response.raise_for_status()
        # 204 ohne Inhalt ist eine gültige Antwort, etwa „keine Gefährdungskategorie“.
        content = response.json() if response.status_code != 204 and response.content else None
    except (httpx.HTTPError, ValueError):
        log.warning("dienst_fehler", extra={"dienst": service})
        if cached is not None:
            return CachedResponse(
                service, url, cached.content, cached.sha256, cached.retrieved_at, True, True
            )
        raise ExternalServiceError(service) from None
    digest = _digest(content)
    values = {
        "key": key,
        "service": service,
        "url": url[:1000],
        "status_code": response.status_code,
        "content": content,
        "sha256": digest,
        "retrieved_at": now,
        "expires_at": now + timedelta(days=ttl_days),
    }
    statement = insert(ExternalCache).values(**values)
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=["key"], set_={k: statement.excluded[k] for k in values if k != "key"}
        )
    )
    return CachedResponse(service, url, content, digest, now, False, False)


@dataclass(frozen=True)
class CachedBytes:
    service: str
    url: str
    content: bytes
    sha256: str
    retrieved_at: datetime
    from_cache: bool


def bytes_path(settings: Settings, service: str, key: str) -> Path:
    return settings.data_dir / "zwischenspeicher" / service / key[:2] / f"{key}.bin"


async def fetch_range(
    db: AsyncSession,
    settings: Settings,
    http: httpx.AsyncClient,
    service: str,
    url: str,
    start: int,
    length: int,
    *,
    ttl_days: int = DEFAULT_TTL_DAYS,
) -> CachedBytes:
    """Bytebereich einer Datei aus dem Zwischenspeicher oder per HTTP-Range-Anfrage.

    Die Bytes liegen als Datei unter `DATA_DIR/zwischenspeicher`, der Eintrag in
    `external_cache` hält Adresse, Bereich, Prüfsumme und Ablauf. Abgeschaltete Dienste
    und der Offline-Betrieb nutzen nur den Zwischenspeicher, auch abgelaufene Einträge."""
    ranged = f"{url}#bytes={start}-{start + length - 1}"
    key = cache_key(service, ranged)
    path = bytes_path(settings, service, key)
    now = await queue.db_now(db)
    cached = await db.get(ExternalCache, key)
    usable = cached is not None and await asyncio.to_thread(path.exists)
    if usable and cached is not None and cached.expires_at > now:
        data = await asyncio.to_thread(path.read_bytes)
        return CachedBytes(service, ranged, data, cached.sha256, cached.retrieved_at, True)
    if not await switches.service_enabled(db, settings, service):
        if usable and cached is not None:
            data = await asyncio.to_thread(path.read_bytes)
            return CachedBytes(service, ranged, data, cached.sha256, cached.retrieved_at, True)
        raise ServiceDisabledError(service)
    try:
        response = await http.get(
            url,
            headers={"user-agent": USER_AGENT, "range": f"bytes={start}-{start + length - 1}"},
            timeout=60,
        )
        response.raise_for_status()
        data = response.content
        if response.status_code != 206 and len(data) != length:
            data = data[start : start + length]
    except httpx.HTTPError:
        log.warning("dienst_fehler", extra={"dienst": service})
        if usable and cached is not None:
            data = await asyncio.to_thread(path.read_bytes)
            return CachedBytes(service, ranged, data, cached.sha256, cached.retrieved_at, True)
        raise ExternalServiceError(service) from None
    digest = hashlib.sha256(data).hexdigest()
    await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(path.write_bytes, data)
    values = {
        "key": key,
        "service": service,
        "url": ranged[:1000],
        "status_code": response.status_code,
        "content": {"datei": path.name, "groesse": len(data), "start": start},
        "sha256": digest,
        "retrieved_at": now,
        "expires_at": now + timedelta(days=ttl_days),
    }
    statement = insert(ExternalCache).values(**values)
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=["key"], set_={k: statement.excluded[k] for k in values if k != "key"}
        )
    )
    return CachedBytes(service, ranged, data, digest, now, False)
