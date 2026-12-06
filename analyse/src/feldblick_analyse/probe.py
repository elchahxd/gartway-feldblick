"""Probelauf: jedes gewählte Modell einmal laden und auf einem erzeugten Bild ausführen."""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np
from PIL import Image

from feldblick_analyse.registry import ModelStore


@dataclass(frozen=True)
class ProbeResult:
    model: str
    load_seconds: float
    run_seconds: float
    summary: str


def probe_image(width: int = 640, height: int = 448) -> Image.Image:
    rng = np.random.default_rng(0)
    pixels = np.clip(rng.normal([70, 140, 60], 35, (height, width, 3)), 0, 255)
    return Image.fromarray(pixels.astype(np.uint8), "RGB")


def run_probe(store: ModelStore, name: str) -> ProbeResult:
    image = probe_image()
    started = time.perf_counter()
    model = store.get(name)
    loaded = time.perf_counter()
    if name.startswith("bioclip"):
        texts = model.text_features(["a photo of Bellis perennis", "a photo of Poa pratensis"])
        images = model.image_features([image])
        summary = f"Merkmale {images.shape[1]}, Texte {texts.shape[0]}"
    elif name.startswith("siglip"):
        scores = model.classify(image, {"Wiese": ["a photo of a meadow"], "Wald": ["a forest"]})
        summary = f"Klassen {len(scores)}"
    elif name.startswith("dino"):
        side = model.patch_size * 28
        features = model.encode([image.resize((side, side))])
        summary = f"Raster {features.shape[1]}x{features.shape[2]}, Kanäle {features.shape[3]}"
    elif name.startswith(("owlv2", "grounding")):
        found = model.detect(image, ["a flower", "an insect"], 0.3)
        summary = f"Erkennungen {len(found)}"
    else:
        crowns = model.detect(image.resize((400, 400)))
        summary = f"Kronen {len(crowns)}"
    finished = time.perf_counter()
    return ProbeResult(name, round(loaded - started, 2), round(finished - loaded, 2), summary)
