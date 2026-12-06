"""Echte Fotos mit offener Lizenz für die Bildschirmfotos in docs/bilder.

    uv run python tools/testdaten/bildschirmfotos.py

Die End-to-End-Tests laufen mit synthetischen Bildern. Für die Bildschirmfotos der
Dokumentation zeigt die Oberfläche dagegen echte Wiesen und Pflanzen: drei Draufsichten auf
Probeflächen aus dem Eindhoven Wildflower Dataset und zwei Nahaufnahmen aus iNaturalist. Die
Draufsichten stammen aus dem Prüfsatz blueten-ewd und müssen mit
`feldblick pruefsaetze holen --satz blueten-ewd` vorliegen, die Nahaufnahmen lädt das Werkzeug.

Die Fotos werden verkleinert, Ort und Aufnahmezeit setzt das Werkzeug für das erfundene Beispiel
am Blühstreifen, Urheber und Lizenz stehen im EXIF und in `quellen.json`. Die Orte sind die der
End-to-End-Fotos, um `VERSATZ` in offene Ackerlandschaft verschoben. Dieselbe Verschiebung gilt in
`web/bildschirmfotos/aufnahmen.spec.ts` für Gebiet und Probeflächen.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import httpx
from e2e_fotos import FOTOS, dms
from PIL import Image

WURZEL = Path(__file__).resolve().parents[2]
ZIEL = WURZEL / "web" / "bildschirmfotos" / "fotos"
PRUEFSAETZE = Path.home() / "feldblick-daten" / "pruefsaetze"
LANGE_SEITE = 1800
# Breite und Länge, um die das Beispiel gegenüber den End-to-End-Fotos verschoben ist
VERSATZ = (0.7009, -0.931)
EWD = {
    "Quelle": "Eindhoven Wildflower Dataset, doi:10.34894/U4VQJ6",
    "Urheber": "Gerard Schouten, Bas S. H. T. Michielsen, Barbara Gravendeel",
    "Lizenz": "CC-BY-4.0",
}
# Datei, Vorlage, Aufnahmezeit im Beispiel
AUSWAHL: list[tuple[str, dict[str, str], str]] = [
    ("fall-1.jpg", {"ewd": "20210414163442-Grassland.jpg"}, "2026:07:14 09:42:00"),
    ("fall-2.jpg", {"ewd": "20210512191040-Grassland.jpg"}, "2026:07:14 09:51:00"),
    ("fall-3.jpg", {"ewd": "20210510191606-Grassland.jpg"}, "2026:07:14 10:03:00"),
    (
        "wiese-1.jpg",
        {
            "url": "https://inaturalist-open-data.s3.amazonaws.com/photos/669682614/large.jpg",
            "Quelle": "iNaturalist, Foto 669682614, Knautia arvensis",
            "Urheber": "Llydia",
            "Lizenz": "CC0-1.0",
        },
        "2026:07:14 10:12:00",
    ),
    (
        "wiese-2.jpg",
        {
            "url": "https://inaturalist-open-data.s3.amazonaws.com/photos/691254261/large.jpg",
            "Quelle": "iNaturalist, Foto 691254261, Cichorium intybus",
            "Urheber": "Tobias Dietrich",
            "Lizenz": "CC0-1.0",
        },
        "2026:07:14 10:20:00",
    ),
]


def vorlage(eintrag: dict[str, str], http: httpx.Client) -> tuple[Image.Image, dict[str, str]]:
    if "ewd" in eintrag:
        pfad = PRUEFSAETZE / "blueten-ewd" / "bilder" / eintrag["ewd"]
        if not pfad.exists():
            raise SystemExit(f"{pfad} fehlt. Erst feldblick pruefsaetze holen --satz blueten-ewd.")
        return Image.open(pfad), {**EWD, "Original": eintrag["ewd"]}
    antwort = http.get(eintrag["url"]).raise_for_status()
    angaben = {k: v for k, v in eintrag.items() if k != "url"}
    return Image.open(io.BytesIO(antwort.content)), angaben | {"Original": eintrag["url"]}


def main() -> None:
    ZIEL.mkdir(parents=True, exist_ok=True)
    quellen = []
    with httpx.Client(timeout=60.0, follow_redirects=True) as http:
        for name, eintrag, zeit in AUSWAHL:
            bild, angaben = vorlage(eintrag, http)
            bild = bild.convert("RGB")
            bild.thumbnail((LANGE_SEITE, LANGE_SEITE), Image.Resampling.LANCZOS)
            vorlage_ort = FOTOS[name][0]
            assert vorlage_ort is not None
            ort = (vorlage_ort[0] + VERSATZ[0], vorlage_ort[1] + VERSATZ[1])
            exif = Image.Exif()
            exif[0x013B] = angaben["Urheber"]
            exif[0x8298] = f"{angaben['Urheber']}, {angaben['Lizenz']}"
            exif[0x8769] = {0x9003: zeit}
            exif[0x8825] = {1: "N", 2: dms(ort[0]), 3: "E", 4: dms(ort[1]), 5: b"\x00", 6: 120.0}
            bild.save(ZIEL / name, "JPEG", exif=exif.tobytes(), quality=80, optimize=True)
            quellen.append(
                {
                    "datei": name,
                    "quelle": angaben["Quelle"],
                    "original": angaben["Original"],
                    "urheber": angaben["Urheber"],
                    "lizenz": angaben["Lizenz"],
                    "aenderungen": (
                        "Verkleinert auf höchstens 1800 Pixel. Ort und Aufnahmezeit für das "
                        "erfundene Beispiel am Blühstreifen gesetzt."
                    ),
                }
            )
            print(f"{name} {bild.size[0]} x {bild.size[1]}")
    (ZIEL / "quellen.json").write_text(
        json.dumps(quellen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
