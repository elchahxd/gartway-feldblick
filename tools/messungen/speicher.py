"""Misst Speicherbedarf und Laufzeit eines Modells der Artbestimmung auf der CPU.

Aufruf im Wurzelverzeichnis, je Modell in einem eigenen Prozess:
`uv run --package feldblick-analyse python tools/messungen/speicher.py MODELL BILDER...`

Lädt das Modell aus der Modellsperre, berechnet die Textmerkmale der ersten `--arten`
Namen der Kandidatenliste und danach die Bildmerkmale der genannten Bilder einzeln. Gibt als
JSON-Zeile aus: Modell, Revision, Threads, Ladezeit, Zeit für die Texte, Median und
90. Perzentil je Bild und den höchsten belegten Arbeitsspeicher des Prozesses (VmHWM) nach
dem Laden und am Ende. Das Modellverzeichnis nennt `MODELLE_VERZEICHNIS`.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from feldblick_analyse import lock
from feldblick_analyse.__main__ import DEFAULT_LOCK
from feldblick_analyse.registry import ModelStore
from feldblick_analyse.runtime import Runtime

LISTE = Path("daten/kandidaten/gefaesspflanzen-de/liste.json")


def hoechster_speicher_mb() -> float:
    """Höchster belegter Arbeitsspeicher des Prozesses in MB, gelesen aus /proc."""
    for zeile in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
        if zeile.startswith("VmHWM:"):
            return round(int(zeile.split()[1]) / 1024, 1)
    raise RuntimeError("VmHWM fehlt in /proc/self/status")


def artnamen(anzahl: int) -> list[str]:
    daten = json.loads(LISTE.read_text(encoding="utf-8"))
    eintraege = daten["taxa"] if isinstance(daten, dict) else daten
    return [f"a photo of {e['canonical_name']}" for e in eintraege[:anzahl]]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modell")
    parser.add_argument("bilder", nargs="+", type=Path)
    parser.add_argument("--arten", type=int, default=512)
    args = parser.parse_args()

    runtime = Runtime.from_env({**os.environ, "ANALYSE_GERAET": "cpu"})
    torch.set_num_threads(runtime.threads or torch.get_num_threads())
    wurzel = Path(
        os.environ.get("MODELLE_VERZEICHNIS", str(Path.home() / "feldblick-daten" / "modelle"))
    )
    store = ModelStore(wurzel, lock.read_lock(DEFAULT_LOCK), runtime)
    store.verify([args.modell])

    beginn = time.perf_counter()
    modell = store.get(args.modell)
    geladen = time.perf_counter()
    speicher_geladen = hoechster_speicher_mb()

    texte = artnamen(args.arten)
    for start in range(0, len(texte), 256):
        modell.text_features(texte[start : start + 256])
    texte_fertig = time.perf_counter()

    zeiten = []
    for pfad in args.bilder:
        with Image.open(pfad) as bild:
            rgb = bild.convert("RGB")
        t0 = time.perf_counter()
        modell.image_features([rgb])
        zeiten.append((time.perf_counter() - t0) * 1000)

    print(
        json.dumps(
            {
                "modell": args.modell,
                "revision": store.revision(args.modell),
                "geraet": platform.processor() or platform.machine(),
                "threads": torch.get_num_threads(),
                "torch": torch.__version__,
                "laden_s": round(geladen - beginn, 2),
                "arten": len(texte),
                "texte_s": round(texte_fertig - geladen, 2),
                "bilder": len(zeiten),
                "median_ms": round(statistics.median(zeiten), 1),
                "p90_ms": round(float(np.percentile(zeiten, 90)), 1),
                "speicher_nach_laden_mb": speicher_geladen,
                "speicher_hoechstens_mb": hoechster_speicher_mb(),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
