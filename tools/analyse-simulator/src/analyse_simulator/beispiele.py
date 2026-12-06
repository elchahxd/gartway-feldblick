"""Bekannte Beispielfotos mit Art und Blütenrahmen aus den Angaben ihrer Quelle.

Für die Fotos der Bildschirmfotos und der Demonstration liegen die Art und bei den Draufsichten
aus dem Eindhoven Wildflower Dataset auch die Rahmen der einzelnen Blüten vor. Der Simulator
erkennt diese Fotos an einem Abdruck aus Helligkeitsunterschieden, der Verkleinern und neues
Speichern übersteht. Für sie richtet er Artbestimmung und Blütenerkennung an diesen Angaben aus
und streut die Werte wie sonst auch. Die Ergebnisse bleiben simuliert, sie passen nur zum Foto.

Die Tabelle `beispiele.json` erzeugt `tools/testdaten/simulator_beispiele.py`.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

DATEI = Path(__file__).with_name("beispiele.json")
# Höchster Abstand zweier Abdrücke in Bits, bis zu dem zwei Fotos als dasselbe gelten
ABSTAND = 6


def abdruck(image: Image.Image) -> int:
    """64 Bit aus dem Vergleich benachbarter Bildpunkte eines Graustufenbilds von 9 mal 8."""
    grey = np.asarray(image.convert("L").resize((9, 8), Image.Resampling.BOX), dtype=np.int16)
    bits = (grey[:, 1:] > grey[:, :-1]).ravel()
    return int("".join("1" if bit else "0" for bit in bits), 2)


@functools.cache
def _eintraege() -> tuple[dict[str, Any], ...]:
    if not DATEI.exists():
        return ()
    daten = json.loads(DATEI.read_text(encoding="utf-8"))
    return tuple(daten["fotos"])


def finde(image: Image.Image) -> dict[str, Any] | None:
    """Angaben zum Foto, wenn es ein bekanntes Beispielfoto ist."""
    eintraege = _eintraege()
    if not eintraege:
        return None
    wert = abdruck(image)
    abstand, eintrag = min(
        ((int(e["abdruck"], 16) ^ wert).bit_count(), i) for i, e in enumerate(eintraege)
    )
    return eintraege[eintrag] if abstand <= ABSTAND else None


def art_im_ausschnitt(eintrag: dict[str, Any], region: dict[str, float] | None) -> str | None:
    """Häufigste Art unter den Blüten im Ausschnitt, ohne Ausschnitt die Art des Fotos.

    Liegt in einem Ausschnitt einer Draufsicht keine Blüte, liefert die Funktion None. Die
    Rahmen und der Ausschnitt sind in Anteilen der Bildbreite und Bildhöhe angegeben."""
    if region is None or not eintrag.get("blueten"):
        return str(eintrag["art"])
    zaehlung: dict[str, float] = {}
    for x0, y0, x1, y1, art in eintrag["blueten"]:
        breite = min(x1, region["x1"]) - max(x0, region["x0"])
        hoehe = min(y1, region["y1"]) - max(y0, region["y0"])
        if breite > 0 and hoehe > 0:
            zaehlung[art] = zaehlung.get(art, 0.0) + breite * hoehe
    if not zaehlung:
        return None
    return max(sorted(zaehlung), key=lambda art: zaehlung[art])
