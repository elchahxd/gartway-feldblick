"""Auslieferung der gebauten Oberfläche und Sicherheitskopfzeilen."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit

from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

DEFAULT_DIST = Path(__file__).resolve().parents[4] / "web" / "dist"


def basemap_origin(basemap_url: str) -> str | None:
    """Herkunft der Grundkarte als einzige fremde Quelle, eine lokale Datei hat keine."""
    parts = urlsplit(basemap_url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


# OpenSeadragon legt beim Start genau dieses Stylesheet an (Fokusrahmen auf Touchgeräten).
# Der Hash erlaubt nur diesen Inhalt, sonst bleibt jedes Inline-Stylesheet gesperrt.
OPENSEADRAGON_STYLE = (
    "@media (hover: none) {    .openseadragon-canvas:focus {        outline: none !important;    }}"
)
OPENSEADRAGON_STYLE_HASH = "sha256-9xTiqzfwFaL2SGb1rmr8gysEwVVjIvqWAgmZgqFqpEE="


REFERENCE_PATH = "/api/v1/docs"
# Service Worker und Manifest des Feldmodus fragt der Browser bei jedem Start neu an (E-266).
NO_CACHE = frozenset({"feld-sw.js", "feld.webmanifest"})
CSP = b"content-security-policy"


def content_security_policy(basemap: str | None, *, reference: bool = False) -> str:
    """Strenge Richtlinie ohne unsafe-inline. MapLibre braucht Worker aus blob:.

    Nur die Referenz der Schnittstelle erlaubt Stilangaben im Dokument, weil RapiDoc seine
    Darstellung so setzt. Skripte bleiben auch dort auf die eigene Herkunft beschränkt."""
    extra = f" {basemap}" if basemap else ""
    style = "'unsafe-inline'" if reference else f"'{OPENSEADRAGON_STYLE_HASH}'"
    return (
        "default-src 'self'; "
        "script-src 'self'; "
        f"style-src 'self' {style}; "
        f"img-src 'self' data: blob:{extra}; "
        "font-src 'self'; "
        f"connect-src 'self'{extra}; "
        "worker-src 'self' blob:; "
        "child-src 'self' blob:; "
        "object-src 'none'; "
        "base-uri 'none'; "
        "form-action 'self'; "
        "frame-ancestors 'none'; "
        "manifest-src 'self'"
    )


def security_headers(basemap: str | None, *, reference: bool = False) -> list[tuple[bytes, bytes]]:
    return [
        (
            b"content-security-policy",
            content_security_policy(basemap, reference=reference).encode(),
        ),
        (b"x-content-type-options", b"nosniff"),
        (b"referrer-policy", b"no-referrer"),
        (b"x-frame-options", b"DENY"),
        (b"cross-origin-opener-policy", b"same-origin"),
        (b"permissions-policy", b"camera=(self), microphone=(), geolocation=(self)"),
        (b"strict-transport-security", b"max-age=31536000; includeSubDomains"),
        (b"x-robots-tag", b"noindex, nofollow"),
    ]


def web_dist() -> Path:
    return Path(os.environ.get("WEB_DIST") or DEFAULT_DIST)


class SecurityHeadersMiddleware:
    """Setzt CSP, HSTS und weitere Kopfzeilen für jede Antwort."""

    def __init__(self, app: ASGIApp, basemap: str | None = None) -> None:
        self.app = app
        self.headers = security_headers(basemap)
        self.reference_headers = security_headers(basemap, reference=True)
        self.names = {name for name, _ in self.headers}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                own = message.get("headers", [])
                # Eine Route darf eine eigene, strengere Richtlinie setzen, etwa für SVG-Grafiken.
                keep = {CSP} if any(name == CSP for name, _ in own) else set()
                headers = [h for h in own if h[0] not in self.names or h[0] in keep]
                reference = scope.get("path") == REFERENCE_PATH
                defaults = self.reference_headers if reference else self.headers
                headers.extend(h for h in defaults if h[0] not in keep)
                if scope.get("path", "").startswith("/api/"):
                    headers.append((b"cache-control", b"no-store"))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, wrapped)


class SpaFiles(StaticFiles):
    """Liefert Dateien aus web/dist und für unbekannte Pfade die index.html der Oberfläche."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        if path.startswith(("api/", "health/")):
            return Response(status_code=404)
        try:
            response = await super().get_response(path, scope)
        except Exception:
            response = Response(status_code=404)
        if response.status_code == 404:
            index = Path(str(self.directory)) / "index.html"
            return FileResponse(index, headers={"cache-control": "no-store"})
        if path.startswith("assets/"):
            response.headers["cache-control"] = "public, max-age=31536000, immutable"
        elif path in NO_CACHE:
            response.headers["cache-control"] = "no-cache"
        return response
