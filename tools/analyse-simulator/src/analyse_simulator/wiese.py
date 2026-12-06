"""Plausible Arten für Fotos von Wiesen und Blühstreifen.

Der Simulator zieht die richtige Art sonst gleichverteilt aus der ganzen Kandidatenliste.
Für Beispielbilder ergäbe das Fichten auf Wiesenfotos. Stehen die Arten unten in der Liste,
wählt er stattdessen eine Wiesenart passend zur vorherrschenden Blütenfarbe des Fotos und
hebt die übrigen Wiesenarten leicht an. Die Werte bleiben simuliert.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

BLUETEN = {
    "weiss": (
        "Achillea millefolium",
        "Leucanthemum vulgare",
        "Daucus carota",
        "Galium album",
        "Tripleurospermum inodorum",
        "Heracleum sphondylium",
        "Silene latifolia",
    ),
    "gelb": (
        "Ranunculus acris",
        "Lotus corniculatus",
        "Hypericum perforatum",
        "Tanacetum vulgare",
        "Taraxacum officinale",
        "Leontodon hispidus",
        "Crepis biennis",
        "Galium verum",
    ),
    "violett": (
        "Centaurea jacea",
        "Knautia arvensis",
        "Salvia pratensis",
        "Vicia cracca",
        "Campanula patula",
        "Trifolium pratense",
        "Cichorium intybus",
        "Echium vulgare",
    ),
}
GRAESER = ("Dactylis glomerata", "Arrhenatherum elatius")
BEGLEITER = ("Plantago lanceolata", *GRAESER, "Medicago lupulina")


def bluetenfarbe(image: Image.Image) -> str:
    """Vorherrschende Blütenfarbe nach dem Anteil weißer, gelber und violetter Bildpunkte."""
    small = np.asarray(image.convert("RGB").resize((128, 128)), dtype=np.float32)
    r, g, b = small[..., 0], small[..., 1], small[..., 2]
    shares = {
        "weiss": float(np.mean((r > 200) & (g > 200) & (b > 200))),
        "gelb": float(np.mean((r > 180) & (g > 150) & (b < 110))),
        "violett": float(np.mean((b > g * 1.1) & (r > g * 1.05))),
    }
    return max(shares, key=lambda k: (shares[k], k))


def indizes(taxa: list[dict[str, object]]) -> dict[str, list[int]]:
    """Positionen der Wiesenarten in der Kandidatenliste je Blütenfarbe und insgesamt."""
    position = {str(t.get("canonical_name")): i for i, t in enumerate(taxa)}
    gruppen = {
        farbe: [position[n] for n in namen if n in position] for farbe, namen in BLUETEN.items()
    }
    alle = [i for liste in gruppen.values() for i in liste]
    alle += [position[n] for n in BEGLEITER if n in position]
    return {**gruppen, "alle": alle} if alle else {}
