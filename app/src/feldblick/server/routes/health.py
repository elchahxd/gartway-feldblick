"""Lebens- und Bereitschaftsprüfung."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from feldblick.db import session as db_session
from feldblick.logs import get_logger
from feldblick.server.deps import Access, access

router = APIRouter(prefix="/health", tags=["Betrieb"])
log = get_logger("feldblick.health")


@router.get("/live", dependencies=[access(Access.PUBLIC)])
async def live() -> dict[str, str]:
    """Lebenszeichen des Servers ohne Prüfung der Datenbank."""
    return {"status": "ok"}


@router.get("/ready", dependencies=[access(Access.PUBLIC)])
async def ready() -> JSONResponse:
    """Bereitschaft mit Prüfung der Verbindung zur Datenbank."""
    if not await db_session.ping():
        log.warning("ready_check_failed")
        return JSONResponse({"status": "nicht bereit"}, status_code=503)
    return JSONResponse({"status": "ok"})
