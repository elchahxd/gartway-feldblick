"""Tabelle der bekannten Beispielfotos für den Analyse-Simulator.

    uv run python tools/testdaten/simulator_beispiele.py

Das Werkzeug liest die Fotos der Bildschirmfotos aus `web/bildschirmfotos/fotos` und, soweit
vorhanden, die Fotos der Demonstration aus `~/feldblick-daten/demo-fotos`. Je Foto schreibt es
den Abdruck, die Art und bei Draufsichten aus dem Eindhoven Wildflower Dataset die Rahmen der
einzelnen Blüten mit ihrer Art nach `analyse_simulator/beispiele.json`. Die Rahmen stammen aus
den Annotationen des Prüfsatzes blueten-ewd (`feldblick pruefsaetze holen --satz blueten-ewd`),
die Arten der Nahaufnahmen aus dem Prüfsatz pflanzen-de-2026 oder aus `quellen.json`.

Einige Namen im Datensatz sind Sammelbegriffe oder weichen vom GBIF Backbone ab. `NAMEN` ordnet
sie einer Art der Kandidatenliste zu. Für den Simulator genügt eine plausible Art.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from analyse_simulator.analyses import load_image
from analyse_simulator.beispiele import DATEI, abdruck

WURZEL = Path(__file__).resolve().parents[2]
BILDSCHIRMFOTOS = WURZEL / "web" / "bildschirmfotos" / "fotos"
DEMO = WURZEL / "daten" / "demo" / "manifest.json"
DEMO_FOTOS = Path.home() / "feldblick-daten" / "demo-fotos"
PRUEFSAETZE = Path.home() / "feldblick-daten" / "pruefsaetze"
PFLANZEN = WURZEL / "daten" / "pruefsaetze" / "pflanzen-de-2026" / "manifest.json"
KANDIDATEN = WURZEL / "daten" / "kandidaten" / "gefaesspflanzen-de" / "liste.json"
EWD = "Eindhoven Wildflower Dataset, doi:10.34894/U4VQJ6, CC BY 4.0"
NAMEN = {
    "Taraxacam officinale": "Taraxacum officinale",
    "Buttercup * (aggregate)": "Ranunculus acris",
    "Chamomile * (aggregate)": "Matricaria chamomilla",
    "Persicaria bistorta": "Bistorta officinalis",
    "Anthemis tinctoria": "Cota tinctoria",
    "Dactylorhiza praetermissa": "Dactylorhiza majalis",
    "Rhinanthus angustifolius": "Rhinanthus serotinus",
}


def _art(name: str, bekannte: set[str]) -> str | None:
    art = NAMEN.get(name, name)
    return art if art in bekannte else None


def ewd_rahmen(original: str, bekannte: set[str]) -> tuple[str | None, list[list[Any]]]:
    """Häufigste Art und Blütenrahmen in Anteilen von Breite und Höhe aus der Annotation."""
    datei = PRUEFSAETZE / "blueten-ewd" / "bilder" / Path(original).with_suffix(".xml").name
    wurzel = ET.parse(datei).getroot()  # noqa: S314 - Annotation aus dem Prüfsatz, Prüfsumme im Manifest
    breite = float(wurzel.findtext("size/width") or 1)
    hoehe = float(wurzel.findtext("size/height") or 1)
    rahmen: list[list[Any]] = []
    for objekt in wurzel.iter("object"):
        art = _art(objekt.findtext("name") or "", bekannte)
        box = objekt.find("bndbox")
        if art is None or box is None:
            continue
        werte = [float(box.findtext(k) or 0) for k in ("xmin", "ymin", "xmax", "ymax")]
        rahmen.append(
            [
                round(werte[0] / breite, 4),
                round(werte[1] / hoehe, 4),
                round(werte[2] / breite, 4),
                round(werte[3] / hoehe, 4),
                art,
            ]
        )
    arten = [r[4] for r in rahmen]
    haeufigste = max(sorted(set(arten)), key=arten.count) if arten else None
    return haeufigste, rahmen


def eintrag(bild: Path, art: str | None, rahmen: list[list[Any]], quelle: str) -> dict[str, Any]:
    return {
        "datei": bild.name,
        "abdruck": f"{abdruck(load_image(bild)):016x}",
        "art": art,
        "quelle": quelle,
        "blueten": rahmen,
    }


def main() -> None:
    taxa = json.loads(KANDIDATEN.read_text(encoding="utf-8"))["taxa"]
    bekannte = {str(t["canonical_name"]) for t in taxa}
    fotos: list[dict[str, Any]] = []
    for angabe in json.loads((BILDSCHIRMFOTOS / "quellen.json").read_text(encoding="utf-8")):
        bild = BILDSCHIRMFOTOS / angabe["datei"]
        if angabe["quelle"].startswith("Eindhoven"):
            art, rahmen = ewd_rahmen(angabe["original"], bekannte)
            fotos.append(eintrag(bild, art, rahmen, EWD))
        else:
            treffer = re.search(r"Foto \d+, (.+)$", angabe["quelle"])
            art = _art(treffer[1], bekannte) if treffer else None
            fotos.append(eintrag(bild, art, [], f"{angabe['quelle']}, {angabe['lizenz']}"))
    pflanzen = {
        e["external_id"]: e["labels"]["name"]
        for e in json.loads(PFLANZEN.read_text(encoding="utf-8"))["entries"]
    }
    for foto in json.loads(DEMO.read_text(encoding="utf-8"))["fotos"]:
        bild = DEMO_FOTOS / foto["datei"]
        if not bild.exists() or foto["erhebung"] == "kronen":
            continue
        if foto["datensatz"].startswith("Eindhoven"):
            art, rahmen = ewd_rahmen(foto["datei"], bekannte)
            fotos.append(eintrag(bild, art, rahmen, EWD))
        else:
            art = _art(pflanzen.get(bild.stem, ""), bekannte)
            quelle = f"{foto['datensatz']}, {foto['lizenz']}"
            fotos.append(eintrag(bild, art, [], quelle))
    fotos = [f for f in fotos if f["art"]]
    daten = {
        "beschreibung": "Bekannte Beispielfotos für den Analyse-Simulator, siehe beispiele.py.",
        "fotos": sorted(fotos, key=lambda f: (f["datei"], f["abdruck"])),
    }
    DATEI.write_text(json.dumps(daten, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(fotos)} Fotos nach {DATEI}")


if __name__ == "__main__":
    main()
