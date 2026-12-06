"""Misst das Lesen der Landbedeckung aus den echten WorldCover-Dateien.

Aufruf: `uv run --package feldblick python tools/messungen/landbedeckung.py`

Legt eine Wegwerf-Datenbank an (`MESS_ADMIN_URL`, Standard ist die lokale Entwicklungs-
datenbank), liest die Landbedeckung an zwei Orten zweimal, zuerst vom Dienst und dann
aus dem Zwischenspeicher, und gibt je Abruf Zeit, Zahl der Anfragen, angefragte Bytes,
Klasse am Ort und Anteile im Umkreis von 250 m als JSON-Zeile aus.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import tempfile
import time

import asyncpg
import httpx

from feldblick import external
from feldblick.config import parse_settings
from feldblick.db import migrate
from feldblick.db import session as db_session
from feldblick.geo import worldcover

ADMIN = os.environ.get("MESS_ADMIN_URL", "postgresql://feldblick:feldblick@localhost:5432/postgres")
ORTE = {
    "Ackerflur westlich von Halle (Saale)": (51.5700, 12.0100),
    "Leipzig, Innenstadt": (51.3397, 12.3731),
}


class Zaehler(httpx.AsyncHTTPTransport):
    def __init__(self) -> None:
        super().__init__()
        self.bereiche: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.bereiche.append(request.headers.get("range", ""))
        return await super().handle_async_request(request)


def _bytes(bereich: str) -> int:
    start, ende = bereich.removeprefix("bytes=").split("-")
    return int(ende) - int(start) + 1


async def main() -> None:
    name = "fb_messung_" + secrets.token_hex(3)
    basis = ADMIN.rsplit("/", 1)[0]
    conn = await asyncpg.connect(ADMIN)
    await conn.execute(f'CREATE DATABASE "{name}"')
    await conn.close()
    url = f"{basis}/{name}"
    try:
        await asyncio.to_thread(
            migrate.upgrade, url.replace("postgresql://", "postgresql+asyncpg://")
        )
        with tempfile.TemporaryDirectory() as ordner:
            settings = parse_settings(
                {
                    "APP_URL": "https://messung.invalid",
                    "DATABASE_URL": url,
                    "SESSION_SECRET": secrets.token_hex(32),
                    "DATA_DIR": ordner,
                    "LLM_BASE_URL": "http://127.0.0.1:9/v1",
                    "LLM_MODEL": "messung",
                    "LLM_CONTEXT_TOKENS": "8192",
                },
                resolver=lambda _host: [],
            )
            db_session.configure(settings.database_url.get_secret_value(), pool_size=2)
            zaehler = Zaehler()
            external.TRANSPORT = zaehler
            for titel, (lat, lon) in ORTE.items():
                for durchlauf in ("vom Dienst", "aus dem Zwischenspeicher"):
                    zaehler.bereiche.clear()
                    start = time.perf_counter()
                    async with db_session.session_scope() as db, external.client() as http:
                        lc = await worldcover.read_landcover(db, settings, http, lat, lon)
                    zeile = {
                        "ort": titel,
                        "abruf": durchlauf,
                        "sekunden": round(time.perf_counter() - start, 2),
                        "anfragen": len(zaehler.bereiche),
                        "bytes": sum(_bytes(b) for b in zaehler.bereiche if b),
                        "klasse": lc.point_class,
                        "anteile": {k: round(v, 3) for k, v in sorted(lc.shares.items())},
                        "flaeche_m2": round(sum(lc.areas_m2.values())),
                        "kachel": lc.tile,
                    }
                    print(json.dumps(zeile, ensure_ascii=False))
            await db_session.dispose()
    finally:
        conn = await asyncpg.connect(ADMIN)
        await conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
