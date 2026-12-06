"""Misst den lokalen Sprachmodell-Server mit einem Belegpaket.

Aufruf, nachdem `deploy/sprachmodell/compose.yml` läuft:
`uv run --package feldblick python tools/messungen/sprachmodell.py [ADRESSE] [MODELL]`

Standard ist `http://127.0.0.1:8088/v1` mit `qwen3-4b-instruct-2507`. Gemessen werden
eine strukturierte Antwort nach JSON-Schema (Zeit, Tokens, Versuche, ob jede Belegmarke
existiert) und eine Antwort im Stream (Zeit bis zum ersten Teil, Tokens je Sekunde).
"""

from __future__ import annotations

import asyncio
import json
import secrets
import sys
import tempfile
import time

from pydantic import BaseModel, Field

from feldblick.config import parse_settings
from feldblick.llm import belegpaket
from feldblick.llm.client import LlmClient

ADRESSE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8088/v1"
MODELL = sys.argv[2] if len(sys.argv) > 2 else "qwen3-4b-instruct-2507"
BELEGE = [
    "Auf 5 Probeflächen wurden 23 Pflanzenarten bestimmt, davon 14 von Fachleuten bestätigt.",
    "Bellis perennis wurde auf 4 von 5 Probeflächen bestimmt.",
    "Die mittlere Blütendichte beträgt 41 je Quadratmeter, 95-Prozent-Intervall 29 bis 55.",
    "Laut BfN liegt die Erhebungsfläche im FFH-Gebiet Auenwald.",
    "Die Landbedeckung im Umkreis von 250 m ist laut ESA WorldCover zu 81 Prozent Grünland.",
]
SYSTEM = (
    "Du schreibst kurze, sachliche Sätze auf Deutsch für eine ökologische Beschreibung. "
    "Jeder Satz stützt sich nur auf die Belege im Block <belege> und nennt ihre Marken. "
    "Erfinde keine Arten, Zahlen oder Bewertungen."
)
AUFTRAG = (
    "Schreibe drei bis fünf Sätze über die Erhebung. Antworte als JSON-Objekt mit dem Feld "
    '"saetze", einer Liste von Objekten mit "text" (ein Satz) und "belege" (Marken wie "B1").'
)


class Satz(BaseModel):
    text: str = Field(min_length=1)
    belege: list[str] = Field(min_length=1)


class Antwort(BaseModel):
    saetze: list[Satz] = Field(min_length=1, max_length=6)


async def main() -> None:
    with tempfile.TemporaryDirectory() as ordner:
        settings = parse_settings(
            {
                "APP_URL": "https://messung.invalid",
                "DATABASE_URL": "postgresql://messung@localhost/messung",
                "SESSION_SECRET": secrets.token_hex(32),
                "DATA_DIR": ordner,
                "LLM_BASE_URL": ADRESSE,
                "LLM_MODEL": MODELL,
                "LLM_CONTEXT_TOKENS": "8192",
                "LLM_TIMEOUT_SECONDS": "900",
            },
            resolver=lambda _host: ["127.0.0.1"],
        )
    block, eintraege = belegpaket.render(BELEGE)
    nachrichten = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"{block}\n{AUFTRAG}"},
    ]
    marken = {e.marker for e in eintraege}
    async with LlmClient(settings) as llm:
        start = time.perf_counter()
        ergebnis = await llm.structured(nachrichten, Antwort, name="beschreibung", max_tokens=600)
        dauer = time.perf_counter() - start
        nutzung = [r.usage for r in ergebnis.results]
        print(
            json.dumps(
                {
                    "messung": "strukturiert",
                    "modell": ergebnis.results[-1].model,
                    "sekunden": round(dauer, 1),
                    "versuche": ergebnis.attempts,
                    "eingabe_tokens": sum(u.prompt_tokens for u in nutzung),
                    "ausgabe_tokens": sum(u.completion_tokens for u in nutzung),
                    "saetze": len(ergebnis.value.saetze),
                    "marken_gueltig": all(set(s.belege) <= marken for s in ergebnis.value.saetze),
                    "text": [f"{s.text} {s.belege}" for s in ergebnis.value.saetze],
                },
                ensure_ascii=False,
            )
        )
        start = time.perf_counter()
        erster: float | None = None
        teile = []
        async for teil in llm.stream(nachrichten, max_tokens=300):
            erster = erster or time.perf_counter() - start
            teile.append(teil)
        gesamt = time.perf_counter() - start
        zeichen = len("".join(teile))
        print(
            json.dumps(
                {
                    "messung": "stream",
                    "sekunden_bis_erster_teil": round(erster or 0.0, 2),
                    "sekunden": round(gesamt, 1),
                    "teile": len(teile),
                    "zeichen": zeichen,
                    "text": "".join(teile),
                    "teile_je_sekunde": round(len(teile) / max(gesamt - (erster or 0.0), 1e-6), 1),
                },
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    asyncio.run(main())
