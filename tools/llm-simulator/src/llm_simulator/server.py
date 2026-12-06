"""ASGI-Anwendung des Simulators für Compose und Demo.

Start: `uvicorn llm_simulator.server:app --port 8081`. Das Szenario kommt aus
`LLM_SIM_SZENARIO` (Standard `normal`).
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from llm_simulator.simulator import Simulator

SIMULATOR = Simulator(os.environ.get("LLM_SIM_SZENARIO", "normal"))

Empfang = Callable[[], Awaitable[dict[str, Any]]]
Senden = Callable[[dict[str, Any]], Awaitable[None]]


async def app(scope: dict[str, Any], receive: Empfang, send: Senden) -> None:
    if scope["type"] != "http":
        return
    koerper = b""
    while True:
        nachricht = await receive()
        koerper += nachricht.get("body", b"")
        if not nachricht.get("more_body"):
            break
    anfrage = httpx.Request(scope["method"], f"http://simulator{scope['path']}", content=koerper)
    antwort = await SIMULATOR.antwort(anfrage)
    inhalt = await antwort.aread()
    await send(
        {
            "type": "http.response.start",
            "status": antwort.status_code,
            "headers": [(k.encode(), v.encode()) for k, v in antwort.headers.items()],
        }
    )
    await send({"type": "http.response.body", "body": inhalt})
