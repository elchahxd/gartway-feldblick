"""Schnittstellen je Analyseart. Umsetzungen sind austauschbar und tragen Name und Revision."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from PIL import Image


@dataclass(frozen=True)
class Detection:
    """Erkennung in Pixeln des übergebenen Bildes, Rahmen als (x0, y0, x1, y1)."""

    label: str
    score: float
    box: tuple[float, float, float, float]


class Model(Protocol):
    name: str
    revision: str


class ZeroShotClassifier(Model, Protocol):
    """Bildzuordnung über Textbeschreibungen je Klasse (etwa SigLIP 2)."""

    def classify(self, image: Image.Image, prompts: dict[str, list[str]]) -> dict[str, float]:
        """Wahrscheinlichkeit je Klasse. Mehrere Beschreibungen einer Klasse werden gemittelt."""
        ...


class TaxonScorer(Model, Protocol):
    """Artbestimmung über Text- und Bildmerkmale (etwa BioCLIP 2)."""

    logit_scale: float

    def text_features(self, texts: Sequence[str]) -> np.ndarray:
        """Normierte Textmerkmale (N, D)."""
        ...

    def image_features(self, images: Sequence[Image.Image]) -> np.ndarray:
        """Normierte Bildmerkmale (B, D)."""
        ...


class DenseEncoder(Model, Protocol):
    """Dichte Merkmale je Bildausschnitt, verträglich mit der Schnittstelle von vividRGB."""

    patch_size: int
    interpolation_backend: str

    def encode(self, images: Sequence[Image.Image]) -> np.ndarray:
        """Merkmale (N, H / patch, W / patch, C). Bildgrößen sind Vielfache von `patch_size`."""
        ...


class ObjectDetector(Model, Protocol):
    """Erkennung mit offenem Vokabular (etwa OWLv2 oder Grounding DINO)."""

    def detect(
        self, image: Image.Image, queries: Sequence[str], threshold: float
    ) -> list[Detection]: ...


class ExampleDetector(Model, Protocol):
    """Erkennung nach Beispielrahmen statt nach Text (etwa OWLv2 mit Bildabfrage)."""

    def embed_examples(
        self, image: Image.Image, boxes: Sequence[tuple[float, float, float, float]]
    ) -> np.ndarray:
        """Ein Abfragevektor je Rahmen (K, D), Rahmen in Pixeln des Bildes."""
        ...

    def detect_examples(
        self, image: Image.Image, queries: np.ndarray, threshold: float
    ) -> list[Detection]:
        """Rahmen ähnlicher Objekte. Der Wert ist der höchste über alle Abfragevektoren."""
        ...


class CrownDetector(Model, Protocol):
    """Baumkronen in Luftbildausschnitten (etwa DeepForest)."""

    def detect(self, image: Image.Image) -> list[Detection]: ...
