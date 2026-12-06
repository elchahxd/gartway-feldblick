"""Strukturanalyse über vividRGB mit einem winzigen Ersatz-Encoder ohne PyTorch."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from feldblick_analyse.analyses.structure import (
    LIBRARY,
    PREVIEW_MAX_SIDE,
    PatchAligned,
    Projection,
    StructureSettings,
    analyse,
)
from feldblick_analyse.kinds import Context, execute
from feldblick_protokoll import StructurePayload
from feldblick_protokoll.loop import AnalysisError, JobControl
from feldblick_protokoll.messages import ClaimedJob

from .test_analysearten import Ablage


class Winzig:
    """Mittelwert, Streuung und Grünanteil je Ausschnitt, fest zufällig projiziert."""

    interpolation_backend = "numpy"

    def __init__(self, patch_size: int = 16) -> None:
        self.patch_size = patch_size
        self.weights = np.random.default_rng(0).normal(size=(6, 24)).astype(np.float32)
        self.metadata = {"model": "winzig", "revision": "test", "patch_size": patch_size}
        self.sizes: list[tuple[int, int]] = []

    def encode(self, images: list[Image.Image]) -> np.ndarray:
        self.sizes.extend(im.size for im in images)
        arr = np.stack([np.asarray(im.convert("RGB"), np.float32) / 255 for im in images])
        b, h, w, _ = arr.shape
        p = self.patch_size
        if h % p or w % p:
            raise ValueError("Größe kein Vielfaches")
        blocks = arr.reshape(b, h // p, p, w // p, p, 3)
        mean = blocks.mean(axis=(2, 4))
        std = blocks.std(axis=(2, 4)).mean(axis=-1, keepdims=True)
        green = 2 * mean[..., 1:2] - mean[..., 0:1] - mean[..., 2:3]
        features = np.concatenate([mean, std, green, mean[..., :2].sum(-1, keepdims=True)], -1)
        return np.tanh(features @ self.weights)


def feld(breite: int = 320, hoehe: int = 240, saat: int = 0) -> Image.Image:
    """Drei Bereiche: Boden oben, Gras unten links, gelbe Blüten unten rechts."""
    rng = np.random.default_rng(saat)
    bild = np.zeros((hoehe, breite, 3), np.float32)
    oben = hoehe // 3
    bild[:oben] = (120, 85, 55)
    bild[oben:, : breite // 2] = (60, 130, 50)
    bild[oben:, breite // 2 :] = (90, 140, 60)
    punkte = rng.random((hoehe - oben, breite - breite // 2)) < 0.25
    rechts = bild[oben:, breite // 2 :]
    rechts[punkte] = (235, 210, 40)
    bild += rng.normal(0, 8, bild.shape)
    return Image.fromarray(np.clip(bild, 0, 255).astype(np.uint8), "RGB")


def vorschau(**werte: Any) -> StructureSettings:
    return StructureSettings.from_params({"quality": "vorschau", **werte}, gpu=True)


def lauf(
    ziel: Path, bild: Image.Image | None = None, saat: int = 3, **werte: Any
) -> tuple[StructurePayload, dict[str, Path]]:
    projektion = werte.pop("projektion", None)
    einstellung = werte.pop("einstellung", None) or vorschau(**werte)
    return analyse(
        bild or feld(),
        PatchAligned(Winzig()),
        einstellung,
        saat,
        projektion,
        "dinov2-base",
        "test",
        ziel,
    )


def test_gleicher_startwert_ergibt_dieselbe_clusterkarte(tmp_path: Path) -> None:
    erstes, dateien1 = lauf(tmp_path / "a", clusters=3)
    zweites, dateien2 = lauf(tmp_path / "b", clusters=3)
    assert erstes == zweites
    for name in ("cluster.png", "pca.png", "varimax.png", "projektion.json"):
        assert dateien1[name].read_bytes() == dateien2[name].read_bytes(), name


def test_bereiche_werden_getrennt_und_nach_flaeche_geordnet(tmp_path: Path) -> None:
    ergebnis, dateien = lauf(tmp_path, clusters=3)
    anteile = [c.area_fraction for c in ergebnis.clusters]
    assert sum(anteile) == pytest.approx(1.0, abs=1e-6)
    assert anteile == sorted(anteile, reverse=True)
    assert [c.color for c in ergebnis.clusters] == ["#0072b2", "#cc79a7", "#f0e442"]
    karte = np.asarray(Image.open(dateien["cluster.png"]))
    assert karte.shape == (240, 320)
    oben = karte[:70]
    links = karte[100:, 20:140]
    rechts = karte[100:, 180:300]
    for bereich in (oben, links, rechts):
        _, anzahl = np.unique(bereich, return_counts=True)
        assert anzahl.max() / anzahl.sum() > 0.8
    haupt = {int(np.bincount(b.ravel()).argmax()) for b in (oben, links, rechts)}
    assert len(haupt) == 3
    assert ergebnis.quality == "vorschau"
    assert ergebnis.flips is False
    assert ergebnis.library == LIBRARY == "vividRGB 0.1.0"
    details = json.loads(dateien["details.json"].read_text(encoding="utf-8"))
    assert details["merkmale"]["four_flips"] is False
    assert details["cluster"]["selected_k"] == 3
    assert details["projektion"]["quelle"] == "bild"
    assert set(details["laufzeit"]) == {"kalibrierung_s", "merkmale_s", "cluster_s"}


def test_automatische_clusterzahl_und_gmm(tmp_path: Path) -> None:
    automatisch, dateien = lauf(tmp_path / "k")
    details = json.loads(dateien["details.json"].read_text(encoding="utf-8"))
    assert details["cluster"]["algorithm"] == "kmeans"
    assert 3 <= details["cluster"]["selected_k"] <= 12
    assert len(automatisch.clusters) == details["cluster"]["occupied_k"]
    gmm, dateien = lauf(tmp_path / "g", method="gmm", clusters=3)
    assert gmm.method == "gmm"
    assert len(gmm.clusters) == 3


def test_volle_qualitaet_mit_spiegelungen(tmp_path: Path) -> None:
    einstellung = StructureSettings.from_params({"patch_fraction": 0.5, "clusters": 3}, gpu=True)
    assert einstellung.quality == "voll"
    assert einstellung.flips is True
    assert einstellung.crop_size == 384
    ergebnis, dateien = lauf(tmp_path, einstellung=einstellung)
    assert ergebnis.flips is True
    assert ergebnis.quality == "voll"
    details = json.loads(dateien["details.json"].read_text(encoding="utf-8"))
    assert details["merkmale"]["four_flips"] is True
    assert details["merkmale"]["crop_size"] == 384


def test_projektion_gilt_fuer_weitere_bilder(tmp_path: Path) -> None:
    _, dateien = lauf(tmp_path / "erstes", clusters=3)
    daten = json.loads(dateien["projektion.json"].read_text(encoding="utf-8"))
    assert daten["encoder"] == "dinov2-base"
    projektion = Projection.from_json(daten)
    zweites_bild = feld(saat=9)
    _, weitere = lauf(tmp_path / "zweites", zweites_bild, clusters=3, projektion=projektion)
    gleich = json.loads(weitere["projektion.json"].read_text(encoding="utf-8"))
    assert gleich["basis"] == daten["basis"]
    assert gleich["varimax_low"] == daten["varimax_low"]
    details = json.loads(weitere["details.json"].read_text(encoding="utf-8"))
    assert details["projektion"]["quelle"] == "erhebung"

    fremd = Projection.from_json(daten | {"encoder": "dinov3-vitb16"})
    _, eigene = lauf(tmp_path / "fremd", projektion=fremd)
    details = json.loads(eigene["details.json"].read_text(encoding="utf-8"))
    assert details["projektion"] == details["projektion"] | {
        "quelle": "bild",
        "hinweis": "encoder_abweichend",
    }
    with pytest.raises(AnalysisError):
        Projection.from_json(daten | {"format": "anders"})


def test_ausschnitte_werden_an_den_encoder_angepasst() -> None:
    encoder = Winzig(patch_size=14)
    huelle = PatchAligned(encoder)
    raster = huelle.encode([Image.new("RGB", (384, 100))])
    assert encoder.sizes[-1] == (378, 98)
    assert raster.shape == (1, 7, 27, 24)
    huelle.encode([Image.new("RGB", (5, 5))])
    assert encoder.sizes[-1] == (14, 14)


@pytest.mark.parametrize(
    "werte",
    [
        {"quality": "hoch"},
        {"method": "dbscan"},
        {"clusters": 1},
        {"clusters": 40},
        {"patch_fraction": 0.9},
    ],
)
def test_ungueltige_parameter(werte: dict[str, Any]) -> None:
    with pytest.raises(AnalysisError):
        StructureSettings.from_params(werte, gpu=True)


def test_vorschau_auf_der_cpu_ist_gekennzeichnet() -> None:
    einstellung = StructureSettings.from_params({"flips": True}, gpu=False)
    assert einstellung.quality == "vorschau"
    assert einstellung.flips is False
    assert einstellung.max_side == PREVIEW_MAX_SIDE


def test_qualitaet_folgt_dem_geraet_nicht_der_warteschlange() -> None:
    # Ohne GPU holt der Worker auf der CPU auch Aufträge der Warteschlange GPU.
    assert StructureSettings.from_params({}, gpu=False).quality == "vorschau"
    assert StructureSettings.from_params({}, gpu=True).quality == "voll"
    assert StructureSettings.from_params({"quality": "voll"}, gpu=False).quality == "voll"


def test_ausfuehrung_als_analyseart(tmp_path: Path) -> None:
    bildpfad = tmp_path / "bild.jpg"
    feld(900, 600).save(bildpfad, quality=92)
    auftrag = ClaimedJob(
        job_id="00000000-0000-0000-0000-000000000013",
        kind="structure",
        queue="CPU",
        params={"clusters": 3, "pathway": "structure_plot"},
        seed=11,
        attempt=1,
        lease_seconds=120,
        heartbeat_seconds=30,
        inputs=[],
        context={},
    )
    ablage: Any = Ablage({"dinov2-base": Winzig(patch_size=14)})
    kontext = Context(auftrag, {"bild": bildpfad}, JobControl(), ablage, "dinov2-base", tmp_path)
    ergebnis, dateien = asyncio.run(execute(kontext, "w-struktur"))
    assert ergebnis.payload.kind == "structure"
    assert isinstance(ergebnis.payload, StructurePayload)
    assert ergebnis.payload.quality == "vorschau"
    assert ergebnis.payload.working_size == (768, 512)
    assert sorted(ergebnis.files) == [
        "cluster.png",
        "details.json",
        "pca.png",
        "projektion.json",
        "varimax.png",
    ]
    assert ergebnis.model.name == "dinov2-base"
    assert ergebnis.seed == 11
    assert all(Path(p).exists() for p in dateien.values() if isinstance(p, Path))


def boden_und_blueten(breite: int = 320, hoehe: int = 240) -> Image.Image:
    """Blüten oben, Boden unten, kein Gras."""
    rng = np.random.default_rng(4)
    bild = np.zeros((hoehe, breite, 3), np.float32)
    bild[: hoehe // 2] = (90, 140, 60)
    punkte = rng.random((hoehe // 2, breite)) < 0.25
    bild[: hoehe // 2][punkte] = (235, 210, 40)
    bild[hoehe // 2 :] = (120, 85, 55)
    bild += rng.normal(0, 8, bild.shape)
    return Image.fromarray(np.clip(bild, 0, 255).astype(np.uint8), "RGB")


def _haupt(bereich: np.ndarray) -> int:
    return int(np.bincount(bereich.ravel()).argmax())


def test_gemeinsame_cluster_der_erhebung(tmp_path: Path) -> None:
    """Mit den Zentren der Erhebung trägt Boden in jedem Bild dieselbe Clusternummer."""
    _, dateien = lauf(tmp_path / "erstes", clusters=3)
    daten = json.loads(dateien["projektion.json"].read_text(encoding="utf-8"))
    projektion = Projection.from_json(daten)
    assert projektion.centers is not None
    assert projektion.centers.shape[0] == 3
    karte = np.asarray(Image.open(dateien["cluster.png"]))
    boden, gras, blueten = (
        _haupt(karte[:70]),
        _haupt(karte[100:, 20:140]),
        _haupt(karte[100:, 180:300]),
    )

    ergebnis, weitere = lauf(
        tmp_path / "zweites",
        boden_und_blueten(),
        clusters=3,
        projektion=projektion,
        shared_clusters=True,
    )
    assert ergebnis.shared_clusters is True
    zweite = np.asarray(Image.open(weitere["cluster.png"]))
    assert _haupt(zweite[140:]) == boden
    assert _haupt(zweite[:100]) == blueten
    anteile = {c.index: c.area_fraction for c in ergebnis.clusters}
    assert set(anteile) == {0, 1, 2}
    assert anteile[gras] < 0.1
    assert sum(anteile.values()) == pytest.approx(1.0, abs=1e-6)
    details = json.loads(weitere["details.json"].read_text(encoding="utf-8"))
    assert details["cluster"]["geteilt"] is True
    assert details["cluster"]["algorithm"] == "naechstes_zentrum"

    eigene, ohne = lauf(tmp_path / "ohne", clusters=3, shared_clusters=True)
    assert eigene.shared_clusters is False
    details = json.loads(ohne["details.json"].read_text(encoding="utf-8"))
    assert details["projektion"]["hinweis"] == "keine_cluster_der_erhebung"
