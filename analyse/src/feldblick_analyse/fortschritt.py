"""Protokollzeilen für lange Schritte, damit der Betrieb ein Hängen von langsamer Arbeit
unterscheiden kann."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

log = logging.getLogger("feldblick.analyse")


class Fortschritt:
    """Meldet höchstens alle `takt` Sekunden, wie weit ein Schritt ist.

    Kurze Schritte bleiben stumm. Hat ein Schritt einmal gemeldet, meldet er auch sein Ende.
    """

    def __init__(
        self,
        schritt: str,
        modell: str,
        gesamt: int,
        takt: float = 30.0,
        uhr: Callable[[], float] = time.monotonic,
    ) -> None:
        self.schritt = schritt
        self.modell = modell
        self.gesamt = gesamt
        self.takt = takt
        self.uhr = uhr
        self.beginn = uhr()
        self.letzte = self.beginn
        self.gemeldet = False

    def weiter(self, fertig: int) -> None:
        jetzt = self.uhr()
        fertig = min(fertig, self.gesamt)
        ende = fertig >= self.gesamt
        if jetzt - self.letzte < self.takt and not (ende and self.gemeldet):
            return
        self.letzte = jetzt
        self.gemeldet = True
        log.info(
            "%s modell=%s fertig=%d von=%d sekunden=%.0f",
            self.schritt,
            self.modell,
            fertig,
            self.gesamt,
            jetzt - self.beginn,
        )
