"""Allgemeine Begrenzung der Anfragen je Adresse, getrennt nach Menschen und Workern."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from feldblick.server.limits import BodySizeMiddleware, RequestLimitMiddleware


def _client(per_minute: int) -> httpx.AsyncClient:
    async def ok(_request: object) -> PlainTextResponse:
        return PlainTextResponse("ok")

    app = Starlette(
        routes=[
            Route("/api/v1/etwas", ok),
            Route("/api/intern/v1/worker/claim", ok, methods=["GET", "POST"]),
            Route("/statisch", ok),
        ]
    )
    limited = RequestLimitMiddleware(app, per_minute=per_minute)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=limited), base_url="http://test")


async def test_grenze_greift_mit_retry_after() -> None:
    async with _client(3) as client:
        codes = [(await client.get("/api/v1/etwas")).status_code for _ in range(4)]
        assert codes == [200, 200, 200, 429]
        abgewiesen = await client.get("/api/v1/etwas")
        assert abgewiesen.json()["error"]["code"] == "anfragegrenze"
        assert int(abgewiesen.headers["retry-after"]) >= 1
        assert (await client.get("/statisch")).status_code == 200


async def test_worker_haben_einen_eigenen_topf() -> None:
    async with _client(3) as client:
        for _ in range(3):
            assert (await client.post("/api/intern/v1/worker/claim")).status_code == 200
        assert (await client.post("/api/intern/v1/worker/claim")).status_code == 429
        assert (await client.get("/api/v1/etwas")).status_code == 200


async def test_null_schaltet_die_grenze_ab() -> None:
    async with _client(0) as client:
        for _ in range(20):
            assert (await client.get("/api/v1/etwas")).status_code == 200


def _gross(max_bytes: int) -> httpx.AsyncClient:
    async def lesen(request: object) -> PlainTextResponse:
        from starlette.requests import Request

        assert isinstance(request, Request)
        return PlainTextResponse(str(len(await request.body())))

    app = Starlette(routes=[Route("/api/v1/hochladen", lesen, methods=["POST"])])
    begrenzt = BodySizeMiddleware(app, max_bytes=max_bytes)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=begrenzt), base_url="http://test")


async def test_groesse_je_anfrage_vor_dem_zwischenspeichern() -> None:
    async with _gross(100) as client:
        passt = await client.post("/api/v1/hochladen", content=b"x" * 100)
        assert (passt.status_code, passt.text) == (200, "100")
        zu_gross = await client.post("/api/v1/hochladen", content=b"x" * 101)
        assert zu_gross.status_code == 413
        assert zu_gross.json()["error"]["code"] == "anfrage_zu_gross"

        # Ohne Content-Length zählt die Middleware beim Lesen mit.
        async def stuecke() -> AsyncIterator[bytes]:
            for _ in range(5):
                yield b"x" * 30

        gestueckelt = await client.post("/api/v1/hochladen", content=stuecke())
        assert gestueckelt.status_code == 413
        assert gestueckelt.json()["error"]["code"] == "anfrage_zu_gross"
