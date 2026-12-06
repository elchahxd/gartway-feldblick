"""Zuordnung der Modelle aus der Sperre zu ihren Umsetzungen und Laden nach Bedarf."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from feldblick_analyse import lock
from feldblick_analyse.runtime import Runtime

# Modell der Sperre: (Modul, Klasse mit from_dir)
IMPLEMENTATIONS: dict[str, tuple[str, str]] = {
    "bioclip-2": ("feldblick_analyse.models.bioclip", "OpenClipScorer"),
    "bioclip-2.5-vith14": ("feldblick_analyse.models.bioclip", "OpenClipScorer"),
    "siglip2-base-patch16-224": ("feldblick_analyse.models.siglip", "SiglipClassifier"),
    "dinov3-vitb16": ("feldblick_analyse.models.dino", "DinoEncoder"),
    "dinov2-base": ("feldblick_analyse.models.dino", "DinoEncoder"),
    "owlv2-base-ensemble": ("feldblick_analyse.models.owl", "Owlv2Detector"),
    "grounding-dino-tiny": ("feldblick_analyse.models.grounding", "GroundingDinoDetector"),
    "deepforest-tree": ("feldblick_analyse.models.deepforest", "RetinaNetCrownDetector"),
    "qwen3-vl-2b-instruct": ("feldblick_analyse.models.vlm", "VisionLanguageDescriber"),
}


def loader(name: str) -> Callable[[Path, Runtime, str, str], Any]:
    module, cls = IMPLEMENTATIONS[name]
    factory: Callable[[Path, Runtime, str, str], Any] = getattr(
        importlib.import_module(module), cls
    ).from_dir
    return factory


class ModelStore:
    """Geprüfte Modelle, die beim ersten Gebrauch geladen und dann gehalten werden."""

    def __init__(self, root: Path, entries: list[lock.LockedFile], runtime: Runtime) -> None:
        self.root = root
        self.runtime = runtime
        self.entries = lock.by_model(e for e in entries if e.model in IMPLEMENTATIONS)
        self._loaded: dict[str, Any] = {}

    def present(self) -> list[str]:
        """Modelle, deren Dateien alle vorhanden sind. Geprüft wird erst mit `verify`."""
        return sorted(
            name
            for name, files in self.entries.items()
            if all(lock.exists(self.root / f.folder / f.path) for f in files)
        )

    def verify(self, names: list[str]) -> None:
        """Verweigert den Start, wenn eine Datei der gewählten Modelle abweicht."""
        unknown = [n for n in names if n not in self.entries]
        if unknown:
            raise lock.ModelLockError([f"{n}: nicht in der Modellsperre" for n in unknown])
        lock.require(self.root, [f for n in names for f in self.entries[n]])

    def revision(self, name: str) -> str:
        return self.entries[name][0].revision

    def get(self, name: str) -> Any:
        if name not in self._loaded:
            files = self.entries[name]
            self._loaded[name] = loader(name)(
                lock.model_dir(self.root, files), self.runtime, name, files[0].revision
            )
        return self._loaded[name]
