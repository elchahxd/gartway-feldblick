"""Strukturanalyse mit dichten Bildmerkmalen über die Bibliothek vividRGB.

Feldblick ruft nur die öffentliche Schnittstelle von vividRGB auf (`calibrate`,
`extract_features`, `varimax`, `cluster_kmeans`, `cluster_gmm`, `pca_rgb`) und
verändert die Bibliothek nicht. Eigene Ergänzungen stehen in diesem Modul:

- `PatchAligned` bringt jede Eingabe auf ein Vielfaches der Ausschnittgröße des
  Encoders. vividRGB verkleinert Ausschnitte für die Kalibrierung fest auf 384 Pixel,
  DINOv2 arbeitet mit Ausschnitten von 14 Pixeln.
- Arbeitsgröße: Das Bild wird vorab auf höchstens `FULL_MAX_SIDE` Pixel verkleinert,
  in der Vorschauqualität auf `PREVIEW_MAX_SIDE`.
- Die Projektion wird mit Varimax-Drehung und Farbgrenzen als JSON abgelegt, damit
  weitere Bilder einer Erhebung dieselben Farben erhalten.
- Clusternummern folgen dem Flächenanteil, die Farben `CLUSTER_PALETTE`.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np
import vividRGB
from PIL import Image

from feldblick_analyse.images import load_image
from feldblick_analyse.kinds import Context, Files, register
from feldblick_protokoll import StructurePayload
from feldblick_protokoll.loop import AnalysisError
from feldblick_protokoll.payloads import CLUSTER_PALETTE, ClusterShare

FULL_MAX_SIDE = 2048
PREVIEW_MAX_SIDE = 768
N_COMPONENTS = 16
VARIMAX_PERCENTILES = (2.0, 98.0)
LIBRARY = f"vividRGB {vividRGB.__version__}"
ENCODERS = ("dinov3-vitb16", "dinov2-base")


@dataclass(frozen=True)
class StructureSettings:
    """Parameter eines Laufs. Die Vorschau ist verkleinert und ohne Spiegelungen."""

    quality: Literal["voll", "vorschau"]
    patch_fraction: float
    flips: bool
    method: Literal["kmeans", "gmm"]
    clusters: int | Literal["auto"]
    max_side: int
    crop_size: int
    overlap: float
    calibration: dict[str, Any] = field(default_factory=dict)
    shared_clusters: bool = False

    @classmethod
    def from_params(cls, params: dict[str, Any], gpu: bool) -> StructureSettings:
        # Die Qualität folgt dem Gerät des Workers, nicht der Warteschlange. Ohne GPU nimmt der
        # Worker auf der CPU auch Aufträge der Warteschlange GPU an und rechnet sie als Vorschau.
        quality = params.get("quality") or ("voll" if gpu else "vorschau")
        if quality not in ("voll", "vorschau"):
            raise AnalysisError("Unbekannte Qualität", "eingabe", retryable=False)
        method = params.get("method", "kmeans")
        if method not in ("kmeans", "gmm"):
            raise AnalysisError("Unbekanntes Clusterverfahren", "eingabe", retryable=False)
        clusters_raw = params.get("clusters", "auto")
        clusters: int | Literal["auto"] = "auto"
        if clusters_raw not in (None, "auto"):
            clusters = int(clusters_raw)
            if not 2 <= clusters <= len(CLUSTER_PALETTE):
                raise AnalysisError("Clusterzahl außerhalb 2 bis 12", "eingabe", retryable=False)
        patch_fraction = float(params.get("patch_fraction", 0.10))
        if not 0.02 <= patch_fraction <= 0.5:
            raise AnalysisError(
                "Ausschnittgröße außerhalb 2 bis 50 Prozent", "eingabe", retryable=False
            )
        shared = bool(params.get("shared_clusters", False))
        if quality == "vorschau":
            return cls(
                shared_clusters=shared,
                quality="vorschau",
                patch_fraction=patch_fraction,
                flips=False,
                method=method,
                clusters=clusters,
                max_side=PREVIEW_MAX_SIDE,
                crop_size=224,
                overlap=0.5,
                calibration={
                    "focuses": (patch_fraction,),
                    "crops_per_focus": 6,
                    "tokens_per_treatment": 1024,
                },
            )
        return cls(
            shared_clusters=shared,
            quality="voll",
            patch_fraction=patch_fraction,
            flips=bool(params.get("flips", True)),
            method=method,
            clusters=clusters,
            max_side=FULL_MAX_SIDE,
            crop_size=384,
            overlap=0.75,
        )


class PatchAligned:
    """Hüllt einen Encoder und passt Bildgrößen an ein Vielfaches seiner Ausschnitte an.

    Die Merkmalsgitter bleiben in Ausschnitt-Koordinaten. vividRGB interpoliert sie
    ohnehin auf die Größe des Ausschnitts zurück."""

    def __init__(self, encoder: Any) -> None:
        self.encoder = encoder
        self.patch_size = int(getattr(encoder, "patch_size", 16))
        self.interpolation_backend = getattr(encoder, "interpolation_backend", "numpy")
        self.metadata = dict(getattr(encoder, "metadata", {"type": type(encoder).__name__}))

    def synchronize(self) -> None:
        sync = getattr(self.encoder, "synchronize", None)
        if sync is not None:
            sync()

    def aligned(self, length: int) -> int:
        return max(self.patch_size, round(length / self.patch_size) * self.patch_size)

    def encode(self, images: Sequence[Image.Image]) -> np.ndarray:
        width, height = images[0].size
        target = (self.aligned(width), self.aligned(height))
        if target != (width, height):
            images = [im.resize(target, Image.Resampling.BICUBIC) for im in images]
        return np.asarray(self.encoder.encode(images))


@dataclass
class Projection:
    """PCA-Projektion von vividRGB mit Varimax-Drehung und Farbgrenzen."""

    pca: vividRGB.PCAProjection
    rotation: np.ndarray
    varimax_limits: tuple[np.ndarray, np.ndarray] | None
    encoder: str
    revision: str
    diagnostics: dict[str, Any] = field(default_factory=dict)
    # Mittelpunkte der Cluster im Merkmalsraum, in der Reihenfolge der Clusternummern.
    centers: np.ndarray | None = None

    def to_json(self) -> dict[str, Any]:
        def rounded(array: np.ndarray | None) -> Any:
            return None if array is None else np.round(np.asarray(array, float), 7).tolist()

        return {
            "format": "feldblick-projektion-1",
            "bibliothek": LIBRARY,
            "encoder": self.encoder,
            "revision": self.revision,
            "mean": rounded(self.pca.mean),
            "basis": rounded(self.pca.basis),
            "low": rounded(self.pca.low),
            "high": rounded(self.pca.high),
            "explained_variance_ratio": rounded(self.pca.explained_variance_ratio),
            "rotation": rounded(self.rotation),
            "varimax_low": rounded(self.varimax_limits[0]) if self.varimax_limits else None,
            "varimax_high": rounded(self.varimax_limits[1]) if self.varimax_limits else None,
            "cluster_zentren": rounded(self.centers),
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Projection:
        def array(key: str) -> np.ndarray | None:
            value = data.get(key)
            return None if value is None else np.asarray(value, np.float32)

        if data.get("format") != "feldblick-projektion-1":
            raise AnalysisError("Unbekanntes Format der Projektion", "eingabe", retryable=False)
        pca = vividRGB.PCAProjection(
            basis=array("basis"),
            mean=array("mean"),
            low=array("low"),
            high=array("high"),
            explained_variance_ratio=array("explained_variance_ratio"),
        )
        low, high = array("varimax_low"), array("varimax_high")
        rotation = array("rotation")
        if rotation is None:
            raise AnalysisError("Projektion ohne Drehung", "eingabe", retryable=False)
        return cls(
            pca=pca,
            rotation=rotation,
            varimax_limits=(low, high) if low is not None and high is not None else None,
            encoder=str(data.get("encoder")),
            revision=str(data.get("revision")),
            centers=array("cluster_zentren"),
        )


def plain(value: Any) -> Any:
    """Wandelt numpy-Werte für JSON um."""
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [plain(v) for v in value]
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    return value


def calibrate(
    image: Image.Image, encoder: PatchAligned, settings: StructureSettings, seed: int
) -> vividRGB.PCAProjection:
    return vividRGB.calibrate(
        image, encoder, n_components=N_COMPONENTS, seed=seed, **settings.calibration
    )


def build_projection(
    image: Image.Image,
    encoder: PatchAligned,
    settings: StructureSettings,
    seed: int,
    name: str,
    revision: str,
) -> Projection:
    pca = calibrate(image, encoder, settings, seed)
    rotated = vividRGB.varimax(pca.basis, seed=seed)
    diagnostics = {k: rotated[k] for k in ("objective", "iterations", "converged", "start")}
    return Projection(pca, np.asarray(rotated["rotation"]), None, name, revision, diagnostics)


def ordered_labels(labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Clusternummern nach Flächenanteil absteigend, mit den Anteilen."""
    values, inverse = np.unique(labels, return_inverse=True)
    counts = np.bincount(inverse.ravel(), minlength=len(values))
    order = np.argsort(-counts, kind="stable")
    relabel = np.empty(len(values), np.int64)
    relabel[order] = np.arange(len(values))
    ordered = relabel[inverse].reshape(labels.shape)
    shares = counts[order] / counts.sum()
    return ordered, shares


def cluster_centers(features: np.ndarray, labels: np.ndarray, count: int) -> np.ndarray:
    """Mittelwert der Merkmale je Clusternummer."""
    flat = features.reshape(-1, features.shape[-1]).astype(np.float64)
    ids = labels.reshape(-1)
    sums = np.zeros((count, flat.shape[1]))
    np.add.at(sums, ids, flat)
    sizes = np.bincount(ids, minlength=count)[:, None]
    return (sums / np.maximum(sizes, 1)).astype(np.float32)


def assign_to_centers(features: np.ndarray, centers: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Ordnet jeden Bildpunkt dem nächsten Zentrum zu. Anteile auch für leere Cluster."""
    flat = features.reshape(-1, features.shape[-1]).astype(np.float64)
    c = np.asarray(centers, np.float64)
    distances = (flat**2).sum(1, keepdims=True) - 2 * flat @ c.T + (c**2).sum(1)[None, :]
    labels = distances.argmin(axis=1)
    shares = np.bincount(labels, minlength=len(c)) / labels.size
    return labels.reshape(features.shape[:-1]), shares


def cluster_image(labels: np.ndarray) -> Image.Image:
    image = Image.fromarray(labels.astype(np.uint8), "P")
    palette: list[int] = []
    for color in CLUSTER_PALETTE:
        palette.extend(int(color[i : i + 2], 16) for i in (1, 3, 5))
    image.putpalette(palette + [0] * (768 - len(palette)))
    return image


def cluster_shares(shares: np.ndarray) -> list[ClusterShare]:
    rounded = [round(float(s), 6) for s in shares]
    rounded[0] = round(rounded[0] + 1.0 - sum(rounded), 6)
    return [
        ClusterShare(index=i, color=CLUSTER_PALETTE[i % len(CLUSTER_PALETTE)], area_fraction=s)
        for i, s in enumerate(rounded)
    ]


def analyse(
    image: Image.Image,
    encoder: PatchAligned,
    settings: StructureSettings,
    seed: int,
    projection: Projection | None,
    name: str,
    revision: str,
    target: Path,
) -> tuple[StructurePayload, dict[str, Path]]:
    """Ganze Strukturanalyse eines Bildes. Läuft synchron in einem eigenen Thread."""
    timings: dict[str, float] = {}
    started = time.perf_counter()
    source = "erhebung" if projection is not None else "bild"
    note = None
    if projection is not None and projection.encoder != name:
        # Eine Projektion gilt nur für Merkmale desselben Encoders. Sonst wird neu
        # kalibriert, und das Ergebnis nennt den Grund.
        source, note, projection = "bild", "encoder_abweichend", None
    if projection is None:
        projection = build_projection(image, encoder, settings, seed, name, revision)
    timings["kalibrierung_s"] = time.perf_counter() - started

    started = time.perf_counter()
    config = vividRGB.FocusConfig(
        focus=settings.patch_fraction,
        crop_size=settings.crop_size,
        overlap=settings.overlap,
        four_flips=settings.flips,
    )
    result = vividRGB.extract_features(image, encoder, projection.pca, config)
    features = result.features
    timings["merkmale_s"] = time.perf_counter() - started

    started = time.perf_counter()
    shared = (
        settings.shared_clusters
        and source == "erhebung"
        and projection.centers is not None
        and projection.centers.shape[-1] == features.shape[-1]
    )
    cluster_meta: dict[str, Any]
    if shared:
        assert projection.centers is not None
        labels, shares = assign_to_centers(features, projection.centers)
        cluster_meta = {"algorithm": "naechstes_zentrum", "k": len(projection.centers)}
    else:
        if settings.method == "gmm":
            candidates = range(1, len(CLUSTER_PALETTE) + 1)
            if settings.clusters != "auto":
                candidates = range(settings.clusters, settings.clusters + 1)
            clustered = vividRGB.cluster_gmm(features, seed=seed, candidate_k=candidates)
        else:
            clustered = vividRGB.cluster_kmeans(features, k=settings.clusters, seed=seed)
        labels, shares = ordered_labels(clustered.labels)
        cluster_meta = {k: v for k, v in clustered.metadata.items() if k != "model"}
        projection.centers = cluster_centers(features, labels, len(shares))
        if settings.shared_clusters:
            note = note or "keine_cluster_der_erhebung"
    timings["cluster_s"] = time.perf_counter() - started

    if projection.varimax_limits is None:
        rotated = features.reshape(-1, features.shape[-1]) @ projection.rotation
        low, high = np.percentile(rotated[:, :3], VARIMAX_PERCENTILES, axis=0)
        projection.varimax_limits = (low.astype(np.float32), high.astype(np.float32))
    pca_limits = None
    if projection.pca.low is not None and projection.pca.high is not None:
        pca_limits = (projection.pca.low, projection.pca.high)
    target.mkdir(parents=True, exist_ok=True)
    files = {
        "pca.png": target / "pca.png",
        "varimax.png": target / "varimax.png",
        "cluster.png": target / "cluster.png",
        "projektion.json": target / "projektion.json",
        "details.json": target / "details.json",
    }
    Image.fromarray(vividRGB.pca_rgb(features, limits=pca_limits), "RGB").save(
        files["pca.png"], optimize=True
    )
    Image.fromarray(
        vividRGB.pca_rgb(features, rotation=projection.rotation, limits=projection.varimax_limits),
        "RGB",
    ).save(files["varimax.png"], optimize=True)
    cluster_image(labels).save(files["cluster.png"], optimize=True)
    files["projektion.json"].write_text(json.dumps(projection.to_json()), encoding="utf-8")
    cluster_meta["geteilt"] = shared
    details = {
        "bibliothek": LIBRARY,
        "encoder": result.metadata.get("encoder"),
        "projektion": {"quelle": source, "hinweis": note, "varimax": projection.diagnostics},
        "merkmale": {k: v for k, v in result.metadata.items() if k != "encoder"},
        "cluster": cluster_meta,
        "arbeitsgroesse": list(image.size),
        "laufzeit": {k: round(v, 3) for k, v in timings.items()},
    }
    files["details.json"].write_text(
        json.dumps(plain(details), ensure_ascii=False, allow_nan=False, default=str),
        encoding="utf-8",
    )
    payload = StructurePayload(
        quality=settings.quality,
        method=settings.method,
        patch_fraction=settings.patch_fraction,
        flips=settings.flips,
        clusters=cluster_shares(shares),
        files={
            "pca": "pca.png",
            "varimax": "varimax.png",
            "clusters": "cluster.png",
            "projection": "projektion.json",
            "details": "details.json",
        },
        working_size=image.size,
        library=LIBRARY,
        shared_clusters=shared,
    )
    return payload, files


@register("structure", ENCODERS)
async def structure(context: Context) -> tuple[StructurePayload, Files]:
    job = context.job
    image_path = context.inputs.get("bild")
    if image_path is None:
        raise AnalysisError("Bild fehlt", "eingabe", retryable=False)
    settings = StructureSettings.from_params(dict(job.params), context.store.runtime.is_cuda)
    image = await asyncio.to_thread(load_image, image_path, settings.max_side)
    if min(image.size) < 64:
        raise AnalysisError("Bild zu klein für die Strukturanalyse", "eingabe", retryable=False)
    projection = None
    if "projektion" in context.inputs:
        raw = await asyncio.to_thread(context.inputs["projektion"].read_text, encoding="utf-8")
        projection = Projection.from_json(json.loads(raw))
    encoder = PatchAligned(context.store.get(context.model))
    revision = context.store.revision(context.model)
    context.control.raise_if_cancelled()
    payload, files = await asyncio.to_thread(
        analyse,
        image,
        encoder,
        settings,
        job.seed,
        projection,
        context.model,
        revision,
        context.workdir / "struktur",
    )
    context.control.report(1.0)
    return payload, dict(files)
