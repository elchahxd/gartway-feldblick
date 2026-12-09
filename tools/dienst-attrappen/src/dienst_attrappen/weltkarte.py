"""Attrappe einer weltweiten Grundkarte aus Rasterkacheln.

Der Entwicklungsbetrieb und die End-to-End-Tests brauchen eine zweite Grundkarte, die der
Browser wie einen fremden Kacheldienst unter eigener Adresse anfragt, ohne dass eine Anfrage
den Rechner verlässt. Jede Kachel ist eine helle Fläche mit feinem Gitter, benachbarte Kacheln
wechseln leicht im Ton. So ist auf einen Blick zu sehen, wo die zweite Grundkarte liegt.

    GET /{z}/{x}/{y}.png
"""

from __future__ import annotations

import re
import struct
import zlib
from collections.abc import Awaitable, Callable
from typing import Any

GROESSE = 256
PFAD = re.compile(r"^/(\d{1,2})/(\d{1,8})/(\d{1,8})\.png$")
HOECHSTE_STUFE = 22
TOENE = ((234, 239, 231), (228, 234, 225))
GITTER = (208, 216, 205)
RAND = (188, 198, 186)

Empfang = Callable[[], Awaitable[dict[str, Any]]]
Senden = Callable[[dict[str, Any]], Awaitable[None]]


def _png(zeilen: list[bytes]) -> bytes:
    def block(art: bytes, daten: bytes) -> bytes:
        pruefsumme = zlib.crc32(art + daten) & 0xFFFFFFFF
        return struct.pack(">I", len(daten)) + art + daten + struct.pack(">I", pruefsumme)

    kopf = struct.pack(">IIBBBBB", GROESSE, len(zeilen), 8, 2, 0, 0, 0)
    roh = b"".join(b"\x00" + zeile for zeile in zeilen)
    return (
        b"\x89PNG\r\n\x1a\n"
        + block(b"IHDR", kopf)
        + block(b"IDAT", zlib.compress(roh, 9))
        + block(b"IEND", b"")
    )


def _bild(ton: tuple[int, int, int]) -> bytes:
    zeilen = []
    for y in range(GROESSE):
        zeile = bytearray()
        for x in range(GROESSE):
            if x == 0 or y == 0:
                farbe = RAND
            elif x % 64 == 0 or y % 64 == 0:
                farbe = GITTER
            else:
                farbe = ton
            zeile.extend(farbe)
        zeilen.append(bytes(zeile))
    return _png(zeilen)


BILDER = tuple(_bild(ton) for ton in TOENE)


def kachel(z: int, x: int, y: int) -> bytes | None:
    """PNG der Kachel, None außerhalb des Kachelschemas."""
    if not 0 <= z <= HOECHSTE_STUFE or not 0 <= x < 2**z or not 0 <= y < 2**z:
        return None
    return BILDER[(x + y) % 2]


async def app(scope: dict[str, Any], receive: Empfang, send: Senden) -> None:
    if scope["type"] == "lifespan":
        while True:
            nachricht = await receive()
            if nachricht["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif nachricht["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return
    if scope["type"] != "http":
        return
    treffer = PFAD.match(scope["path"])
    lesend = scope["method"] in {"GET", "HEAD"}
    bild = kachel(*(int(teil) for teil in treffer.groups())) if treffer and lesend else None
    # Kacheldienste erlauben den Abruf von jeder Herkunft, sonst könnte MapLibre sie nicht lesen.
    kopf = [(b"access-control-allow-origin", b"*"), (b"cache-control", b"no-store")]
    if bild is None:
        await send({"type": "http.response.start", "status": 404, "headers": kopf})
        await send({"type": "http.response.body", "body": b""})
        return
    kopf += [(b"content-type", b"image/png"), (b"content-length", str(len(bild)).encode())]
    await send({"type": "http.response.start", "status": 200, "headers": kopf})
    await send({"type": "http.response.body", "body": b"" if scope["method"] == "HEAD" else bild})
