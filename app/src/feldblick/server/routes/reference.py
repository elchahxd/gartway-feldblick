"""Referenz der Schnittstelle als eigene Seite unter `/api/v1/docs`.

Die Seite kommt aus dem Bau der Oberfläche (`web/referenz.html`) und zeigt die OpenAPI-
Beschreibung mit RapiDoc. Sie lädt nichts von fremden Hosts.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from feldblick.errors import NotFoundError
from feldblick.server.deps import Access, access
from feldblick.server.static import REFERENCE_PATH, web_dist

router = APIRouter(tags=["Referenz"])


@router.get(REFERENCE_PATH, include_in_schema=False, dependencies=[access(Access.PUBLIC)])
async def reference_page() -> FileResponse:
    page = web_dist() / "referenz.html"
    if not page.is_file():
        raise NotFoundError("referenz_fehlt")
    return FileResponse(page, media_type="text/html; charset=utf-8")
