"""Stellt das Manifest der Demo aus den Prüfsätzen zusammen und schreibt daten/demo/manifest.json.

Die Demo umfasst drei Erhebungen mit Fotos aus offenen Quellen:

- Nahaufnahmen von Pflanzen aus Satz `pflanzen-de-2026` im Raum Leipzig, als größere Fassung
  derselben Fotos von iNaturalist
- Draufsichten von Blühflächen aus Satz `blueten-ewd`
- Luftbilder mit Baumkronen aus Satz `baumkronen-neon` von einem Standort

Die Auswahl ist fest und hängt nur von den Manifesten ab. Für die größere Fassung der Fotos lädt
das Werkzeug jede Datei einmal, um Prüfsumme und Größe zu kennen. Aufruf aus dem
Wurzelverzeichnis:

    uv run python tools/demo/manifest_bauen.py
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any

import httpx

from feldblick.external import USER_AGENT
from feldblick.photos import geotiff
from feldblick.validation import fetch

WURZEL = Path(__file__).resolve().parents[2]
SAETZE = WURZEL / "daten" / "pruefsaetze"
BILDER = Path.home() / "feldblick-daten" / "pruefsaetze"
ZIEL = WURZEL / "daten" / "demo" / "manifest.json"

# Arten der Säume und Wiesen, die im Sommer blühen. Je Art ein Foto aus dem Raum Leipzig.
ARTEN = [
    "Achillea millefolium",
    "Centaurea jacea",
    "Cichorium intybus",
    "Daucus carota",
    "Knautia arvensis",
    "Galium verum",
    "Hypericum perforatum",
    "Lotus corniculatus",
    "Origanum vulgare",
    "Prunella vulgaris",
    "Silene flos-cuculi",
    "Tanacetum vulgare",
    "Trifolium pratense",
    "Vicia cracca",
]
ZELLEN = {(51.25, 12.35), (51.35, 12.35), (51.25, 12.45), (51.35, 12.45)}
# Halbe Diagonale einer Zelle von 0,1 Grad in dieser Breite, gerundet.
ZELLE_GENAUIGKEIT_M = 6000
# Die Quelle nennt keine Orte je Foto, nur den Raum Eindhoven. Mitte der Zelle von 0,1 Grad.
EINDHOVEN = {"lat": 51.45, "lon": 5.45, "genauigkeit_m": 10000}
BLUETEN = 8
KRONEN_STANDORT = "SJER"
KRONEN = 8


def _manifest(slug: str) -> dict[str, Any]:
    daten: dict[str, Any] = json.loads((SAETZE / slug / "manifest.json").read_text("utf-8"))
    return daten


def _sha256(pfad: Path) -> str:
    return hashlib.sha256(pfad.read_bytes()).hexdigest()


def nahaufnahmen(http: httpx.Client) -> list[dict[str, Any]]:
    eintraege = [
        e
        for e in _manifest("pflanzen-de-2026")["entries"]
        if (e["labels"]["zelle"]["lat"], e["labels"]["zelle"]["lon"]) in ZELLEN
    ]
    fotos = []
    for art in ARTEN:
        eintrag = min((e for e in eintraege if e["labels"]["name"] == art), key=lambda e: e["id"])
        url = eintrag["media_url"].replace("/medium.", "/large.")
        antwort = http.get(url)
        antwort.raise_for_status()
        inhalt = antwort.content
        zelle = eintrag["labels"]["zelle"]
        fotos.append(
            {
                "datei": f"nah/{eintrag['external_id']}.jpg",
                "erhebung": "saum",
                "url": url,
                "sha256": hashlib.sha256(inhalt).hexdigest(),
                "bytes": len(inhalt),
                "lizenz": eintrag["license"],
                "urheber": eintrag["creator"],
                "quelle": eintrag["labels"]["foto"],
                "datensatz": eintrag["source_dataset"],
                "ort": {
                    "lat": zelle["lat"],
                    "lon": zelle["lon"],
                    "genauigkeit_m": ZELLE_GENAUIGKEIT_M,
                },
            }
        )
    return fotos


def draufsichten() -> list[dict[str, Any]]:
    eintraege = sorted(
        (e for e in _manifest("blueten-ewd")["entries"] if 10 <= e["labels"]["anzahl"] <= 90),
        key=lambda e: e["id"],
    )
    schritt = max(1, len(eintraege) // BLUETEN)
    return [
        {
            "datei": f"drauf/{Path(e['file']).name}",
            "erhebung": "bluehflaeche",
            "url": e["media_url"],
            "sha256": e["sha256"],
            "bytes": (BILDER / "blueten-ewd" / e["file"]).stat().st_size,
            "lizenz": e["license"],
            "urheber": e["creator"],
            "quelle": e["media_url"],
            "datensatz": e["source_dataset"],
            "ort": EINDHOVEN,
        }
        for e in eintraege[::schritt][:BLUETEN]
    ]


def luftbilder(http: httpx.Client) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    eintraege = sorted(
        (
            e
            for e in _manifest("baumkronen-neon")["entries"]
            if e["labels"]["standort"] == KRONEN_STANDORT
        ),
        key=lambda e: (-e["labels"]["anzahl"], e["id"]),
    )[:KRONEN]
    archiv = zipfile.ZipFile(fetch.RemoteZip(eintraege[0]["media_url"], http))
    mitglieder = {Path(n).name: n for n in archiv.namelist() if "/RGB/" in n}
    fotos, flaechen = [], []
    for nummer, e in enumerate(sorted(eintraege, key=lambda e: e["id"]), start=1):
        pfad = BILDER / "baumkronen-neon" / e["file"]
        info = geotiff.read_geoinfo(pfad)
        if info is None:
            raise SystemExit(f"Ohne Georeferenz: {pfad}")
        fotos.append(
            {
                "datei": f"luft/{pfad.name}",
                "erhebung": "kronen",
                "url": e["media_url"],
                "zip_eintrag": mitglieder[pfad.name],
                "sha256": _sha256(pfad),
                "bytes": pfad.stat().st_size,
                "lizenz": e["license"],
                "urheber": e["creator"],
                "quelle": "https://doi.org/10.5281/zenodo.5914554",
                "datensatz": e["source_dataset"],
                "ort": None,
            }
        )
        ecken = [[round(lon, 7), round(lat, 7)] for lon, lat in info.footprint()]
        flaechen.append({"code": f"K{nummer}", "ring": ecken})
    return fotos, flaechen


def _umfang(punkte: list[list[float]], rand: float) -> list[list[float]]:
    lons = [p[0] for p in punkte]
    lats = [p[1] for p in punkte]
    w, s, e, n = min(lons) - rand, min(lats) - rand, max(lons) + rand, max(lats) + rand
    return [[w, s], [e, s], [e, n], [w, n], [w, s]]


def main() -> None:
    with httpx.Client(
        headers={"user-agent": USER_AGENT}, timeout=120, follow_redirects=True
    ) as http:
        nah = nahaufnahmen(http)
        luft, flaechen = luftbilder(http)
    drauf = draufsichten()
    zellen = [[lon + d, lat + d] for lat, lon in ZELLEN for d in (-0.05, 0.05)]
    ecken = [p for f in flaechen for p in f["ring"]]
    manifest = {
        "version": 1,
        "projekt": {
            "name": "Demonstration",
            "beschreibung": (
                "Demonstration mit Fotos aus offenen Quellen. Jede Erhebung liegt am Ort ihrer "
                "Quelle. Wo die Quelle nur ein Gebiet nennt, steht der Ort verallgemeinert auf "
                "eine Rasterzelle."
            ),
        },
        "erhebungen": [
            {
                "schluessel": "saum",
                "name": "Säume bei Leipzig",
                "beschreibung": (
                    "Nahaufnahmen blühender Pflanzen aus iNaturalist. Die Orte stehen auf der "
                    "Mitte einer Rasterzelle von 0,1 Grad, wie die Quelle sie für die Prüfsätze "
                    "liefert."
                ),
                "methode": "FREE",
                "gebiet": _umfang(zellen, 0.0),
                "probeflaechen": [],
            },
            {
                "schluessel": "bluehflaeche",
                "name": "Blühflächen im Raum Eindhoven",
                "beschreibung": (
                    "Draufsichten aus dem Eindhoven Wildflower Dataset. Jedes Foto deckt etwa "
                    "einen Quadratmeter ab. Die Quelle nennt keine Orte je Foto, der Ort steht "
                    "verallgemeinert auf den Raum Eindhoven."
                ),
                "methode": "QUADRAT",
                "flaeche_je_probe_m2": 1.0,
                "gebiet": None,
                "probeflaechen": [],
            },
            {
                "schluessel": "kronen",
                "name": "Baumkronen am Standort San Joaquin",
                "beschreibung": (
                    "Luftbilder mit 10 cm Bodenauflösung aus dem NeonTreeEvaluation Benchmark, "
                    "Standort San Joaquin Experimental Range in Kalifornien. Jede Kachel ist "
                    "eine Probefläche."
                ),
                "methode": "QUADRAT",
                "gebiet": _umfang(ecken, 0.002),
                "probeflaechen": flaechen,
            },
        ],
        "fotos": [*nah, *drauf, *luft],
    }
    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    ZIEL.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(manifest['fotos'])} Fotos in {ZIEL.relative_to(WURZEL)}")


if __name__ == "__main__":
    main()
