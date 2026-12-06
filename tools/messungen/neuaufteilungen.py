"""Abdeckung der Vorhersagemengen über neue Aufteilungen in Kalibrier- und Prüfteil.

Aufruf im Wurzelverzeichnis mit erreichbarer Datenbank (`DATABASE_URL`):
`uv run python tools/messungen/neuaufteilungen.py LAUF [LAUF ...]`

Für jeden Lauf der Artbestimmung liest das Skript die Rohwerte aller Einträge, passt die
Temperatur auf dem Kalibrierteil an und rechnet die Konformitätswerte nach LAC ohne Vorwissen.
Dann teilt es den Prüfsatz 1000 Mal neu, je Art geschichtet mit 40 Prozent Kalibrierteil wie die
feste Aufteilung, und bestimmt je Aufteilung die Schwelle und die Abdeckung auf dem Rest. Es
gibt je Niveau die Abdeckung der festen Aufteilung bei erlaubten leeren Mengen und bei der
Mindestmenge von einer Art aus, dazu Mittel und 5- bis 95-%-Bereich über die neuen
Aufteilungen. Der Startwert ist fest, zwei Aufrufe ergeben dieselben Zahlen.
Die Ergebnisse stehen in `docs/validierung/vorhersagemengen.md`.
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from collections import defaultdict
from collections.abc import Sequence
from typing import Any

import numpy as np

from feldblick.analysis import uncertainty

NIVEAUS = (0.8, 0.9, 0.95)
AUFTEILUNGEN = 1000
ANTEIL_KALIBRIERUNG = 0.4
STARTWERT = 3


def auswerten(zeilen: Sequence[dict[str, Any]]) -> dict[float, dict[str, float]]:
    """Kennzahlen je Niveau aus Zeilen mit `split`, `keys`, `werte` und `truth`."""
    z = [np.asarray(r["werte"], float) for r in zeilen]
    y = [r["keys"].index(r["truth"]) if r["truth"] in r["keys"] else -1 for r in zeilen]
    kal = [i for i, r in enumerate(zeilen) if r["split"] == "kalibrierung"]
    pruef = [i for i, r in enumerate(zeilen) if r["split"] != "kalibrierung"]
    temperatur = uncertainty.fit_temperature([z[i] for i in kal], [y[i] for i in kal])
    p = [uncertainty.softmax(v, temperatur) for v in z]
    s = np.array([uncertainty.conformity_score(pp, yy) for pp, yy in zip(p, y, strict=True)])
    top = np.array([yy >= 0 and int(np.argmax(pp)) == yy for pp, yy in zip(p, y, strict=True)])
    je_art: dict[Any, list[int]] = defaultdict(list)
    for i, r in enumerate(zeilen):
        je_art[r["truth"]].append(i)
    rng = np.random.default_rng(STARTWERT)
    ergebnis: dict[float, dict[str, float]] = {}
    for niveau in NIVEAUS:
        q0 = uncertainty.conformal_threshold(list(s[kal]), niveau)
        leer: list[float] = []
        for _ in range(AUFTEILUNGEN):
            c: list[int] = []
            t: list[int] = []
            for ids in je_art.values():
                perm = rng.permutation(ids)
                n = round(len(ids) * ANTEIL_KALIBRIERUNG)
                c += list(perm[:n])
                t += list(perm[n:])
            q = uncertainty.conformal_threshold(list(s[c]), niveau)
            leer.append(float(np.mean(s[t] <= q)))
        werte = np.array(leer)
        ergebnis[niveau] = {
            "mindestmenge": float(np.mean((s[pruef] <= q0) | top[pruef])),
            "leer_erlaubt": float(np.mean(s[pruef] <= q0)),
            "mittel": float(werte.mean()),
            "p05": float(np.percentile(werte, 5)),
            "p95": float(np.percentile(werte, 95)),
        }
    return ergebnis


async def _laden(lauf: str) -> list[dict[str, Any]]:
    from feldblick.config import get_settings
    from feldblick.db import session as db_session
    from feldblick.db.models import ValidationRun
    from feldblick.validation import run as vr

    einstellungen = get_settings()
    db_session.configure(einstellungen.database_url.get_secret_value(), pool_size=2)
    try:
        async with db_session.session_scope() as db:
            eintrag = await db.get(ValidationRun, uuid.UUID(lauf))
            if eintrag is None:
                raise SystemExit(f"Lauf {lauf} nicht gefunden")
            return [
                {
                    "split": r.split,
                    "keys": r.predicted["keys"],
                    "werte": r.predicted["werte"],
                    "truth": int(r.expected["taxon_key"]),
                }
                for r in await vr.rows_of(db, eintrag)
            ]
    finally:
        await db_session.dispose()


def main(laeufe: Sequence[str]) -> None:
    if not laeufe:
        raise SystemExit(__doc__)
    for lauf in laeufe:
        for niveau, k in auswerten(asyncio.run(_laden(lauf))).items():
            print(
                f"{lauf} {niveau:.2f} Mindestmenge {k['mindestmenge']:.3f} "
                f"leer erlaubt {k['leer_erlaubt']:.3f} Mittel {k['mittel']:.3f} "
                f"Bereich {k['p05']:.3f} bis {k['p95']:.3f}"
            )


if __name__ == "__main__":
    main(sys.argv[1:])
