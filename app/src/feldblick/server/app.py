"""Anwendungsfabrik der HTTP-Schnittstelle."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from sqlalchemy.exc import SQLAlchemyError
from starlette.types import Receive, Scope, Send

from feldblick import __version__, instance_store
from feldblick.analysis import objects, pathways
from feldblick.analysis import species as species_analysis
from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.geo import basemap
from feldblick.server import openapi
from feldblick.server.conditional import ConditionalMiddleware
from feldblick.server.errors import install_error_handlers
from feldblick.server.idempotency import IdempotencyMiddleware
from feldblick.server.inputs import FiniteNumbersMiddleware
from feldblick.server.limits import BodySizeMiddleware, RequestLimitMiddleware
from feldblick.server.middleware import RequestContextMiddleware
from feldblick.server.routes import (
    admin_accounts,
    admin_audit,
    admin_settings,
    api_keys,
    auth,
    composition,
    context,
    counts,
    crowns,
    density,
    evaluation,
    evidence,
    exports,
    health,
    interface,
    jobs,
    learning,
    maps,
    monitoring,
    operations,
    operations_jobs,
    operations_models,
    operations_system,
    photos,
    projects,
    quality,
    reference,
    reports,
    review,
    sensitive_taxa,
    shares,
    species,
    structure,
    summaries,
    surveys,
    taxa,
    templates,
    webhooks,
    worker,
)
from feldblick.server.static import SecurityHeadersMiddleware, SpaFiles, web_dist

log = logging.getLogger("feldblick.server")

# Alle Router der Anwendung. Der Rechtetest prüft genau diese Liste.
ROUTERS: list[APIRouter] = [
    health.router,
    interface.router,
    maps.router,
    auth.router,
    api_keys.router,
    projects.router,
    photos.router,
    jobs.router,
    operations.router,
    admin_settings.router,
    species.router,
    review.router,
    structure.router,
    composition.router,
    context.router,
    counts.router,
    crowns.router,
    density.router,
    evidence.router,
    summaries.router,
    reports.router,
    evaluation.router,
    operations_jobs.router,
    operations_models.router,
    operations_system.router,
    monitoring.router,
    admin_accounts.router,
    admin_audit.router,
    exports.router,
    learning.router,
    quality.router,
    surveys.router,
    taxa.router,
    templates.router,
    shares.router,
    sensitive_taxa.router,
    webhooks.router,
    reference.router,
    worker.router,
]


def api_routes() -> list[APIRoute]:
    """Alle Routen der Anwendung mit Pfad und Methoden."""
    return [route for router in ROUTERS for route in router.routes if isinstance(route, APIRoute)]


async def _seed_settings(settings: Settings) -> None:
    """Legt die fachlichen Einstellungen beim ersten Start an.

    Ohne migrierte Datenbank startet der Server trotzdem, die Bereitschaftsprüfung meldet
    den Fehler."""
    try:
        async with db_session.session_scope() as db:
            if await instance_store.seed(db, settings.instance_config_file):
                log.info("einstellungen_angelegt")
            # Gegen den Simulator gilt keine Kalibrierung echter Modelle (E-290).
            if settings.gpu_provider != "simulator":
                for model in await species_analysis.seed_calibrations(db):
                    log.info("kalibrierung_eingespielt", extra={"modell": model})
    except SQLAlchemyError:
        log.warning("einstellungen_nicht_angelegt")


def create_app(settings: Settings, *, manage_database: bool = True) -> FastAPI:
    """Baut die Anwendung. Ohne manage_database richtet der Aufrufer die Datenbank ein."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if manage_database:
            db_session.configure(settings.database_url.get_secret_value())
            await _seed_settings(settings)
        try:
            yield
        finally:
            if manage_database:
                await db_session.dispose()

    app = FastAPI(
        title="Feldblick",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/v1/openapi.json",
    )
    app.state.settings = settings
    objects.configure(settings, pathways.configure(settings))
    install_error_handlers(app)
    openapi.install(app, api_routes)
    app.add_middleware(FiniteNumbersMiddleware)
    app.add_middleware(ConditionalMiddleware)
    app.add_middleware(IdempotencyMiddleware)
    app.add_middleware(RequestLimitMiddleware, per_minute=settings.request_limit_per_minute)
    # Eine Anfrage darf so groß sein wie eine Datei und der Rest des Formulars.
    app.add_middleware(BodySizeMiddleware, max_bytes=settings.upload_max_bytes + 1024 * 1024)
    app.add_middleware(
        SecurityHeadersMiddleware, basemap=" ".join(basemap.origins(settings)) or None
    )
    app.add_middleware(RequestContextMiddleware)
    for router in ROUTERS:
        app.include_router(router)
    dist = web_dist()
    if dist.exists() and (dist / "index.html").exists():
        install_spa(app, SpaFiles(directory=dist, html=True))
    return app


def install_spa(app: FastAPI, spa: SpaFiles) -> None:
    """Liefert die Oberfläche nur für Pfade, zu denen keine Route passt.

    Die Oberfläche hängt als Rückfall am Router und nicht als Sammelpfad. So behalten auch
    später eingehängte Routen Vorrang, und unbekannte Pfade unter /api/ antworten weiter mit
    der Fehlerstruktur der Schnittstelle.
    """
    original = app.router.default

    async def fallback(scope: Scope, receive: Receive, send: Send) -> None:
        path = str(scope.get("path", ""))
        reserved = path in ("/api", "/health") or path.startswith(("/api/", "/health/"))
        if scope["type"] == "http" and scope.get("method") in ("GET", "HEAD") and not reserved:
            await spa(scope, receive, send)
            return
        await original(scope, receive, send)

    app.router.default = fallback
