"""Baumkronen in gekachelten Luftbildern mit einem Ersatzmodell ohne Gewichte."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw

from feldblick_analyse.analyses.crowns import working_scale
from feldblick_analyse.analyses.detection import Found, merge, tile_boxes, touches_inner_edge
from feldblick_analyse.interfaces import Detection
from feldblick_analyse.kinds import Context, execute
from feldblick_protokoll import CrownPayload
from feldblick_protokoll.loop import AnalysisError, JobControl
from feldblick_protokoll.messages import ClaimedJob

from .test_analysearten import Ablage

# Kronen mit Radius 25 Pixel, einige genau auf Kachelgrenzen (Schrittweite 300).
KRONEN = [(80, 90), (300, 150), (420, 400), (600, 610), (700, 300), (905, 640), (950, 80)]
RADIUS = 25


class Kronenfinder:
    """Findet dunkle Flecken als Kronen. Abgeschnittene Kronen an Kachelrändern
    liefert er wie ein echtes Modell als eigene, kleinere Rahmen."""

    def __init__(self) -> None:
        self.groessen: list[tuple[int, int]] = []

    def detect(self, image: Image.Image) -> list[Detection]:
        self.groessen.append(image.size)
        werte = np.asarray(image, dtype=np.int16)
        maske = (werte[..., 1] < 140) & (werte[..., 0] < 110)
        besucht = np.zeros_like(maske)
        gefunden: list[Detection] = []
        for y, x in zip(*np.nonzero(maske), strict=True):
            if besucht[y, x]:
                continue
            stapel = [(int(y), int(x))]
            ys: list[int] = []
            xs: list[int] = []
            while stapel:
                py, px = stapel.pop()
                if not (0 <= py < maske.shape[0] and 0 <= px < maske.shape[1]):
                    continue
                if besucht[py, px] or not maske[py, px]:
                    continue
                besucht[py, px] = True
                ys.append(py)
                xs.append(px)
                stapel.extend([(py + 1, px), (py - 1, px), (py, px + 1), (py, px - 1)])
            if len(xs) < 20:
                continue
            box = (float(min(xs)), float(min(ys)), float(max(xs) + 1), float(max(ys) + 1))
            vollstaendig = len(xs) / (np.pi * (box[2] - box[0]) * (box[3] - box[1]) / 4)
            gefunden.append(Detection("Krone", round(min(0.9, 0.4 + vollstaendig / 2), 3), box))
        return gefunden


def luftbild(pfad: Path, breite: int = 1000, hoehe: int = 700, faktor: float = 1.0) -> Path:
    bild = Image.new("RGB", (breite, hoehe), (205, 190, 150))
    zeichnen = ImageDraw.Draw(bild)
    r = RADIUS * faktor
    for cx, cy in KRONEN:
        x, y = cx * faktor, cy * faktor
        zeichnen.ellipse((x - r, y - r, x + r, y + r), fill=(30, 95, 40))
    bild.save(pfad)
    return pfad


def auftrag(params: dict[str, Any] | None = None, geo: dict[str, Any] | None = None) -> ClaimedJob:
    return ClaimedJob(
        job_id="00000000-0000-0000-0000-000000000015",
        kind="crowns",
        queue="GPU",
        params=params or {},
        seed=0,
        attempt=1,
        lease_seconds=120,
        heartbeat_seconds=30,
        inputs=[],
        context={"geo": geo or {}},
    )


def ausfuehren(job: ClaimedJob, pfad: Path, modell: Kronenfinder) -> CrownPayload:
    ablage: Any = Ablage({"deepforest-tree": modell})
    kontext = Context(job, {"bild": pfad}, JobControl(), ablage, "deepforest-tree", pfad.parent)
    umschlag, _ = asyncio.run(execute(kontext, "w-kronen"))
    assert isinstance(umschlag.payload, CrownPayload)
    assert umschlag.model.name == "deepforest-tree"
    return umschlag.payload


def _treffer(ergebnis: CrownPayload, cx: float, cy: float) -> list[Any]:
    return [k for k in ergebnis.crowns if k.box.x0 <= cx <= k.box.x1 and k.box.y0 <= cy <= k.box.y1]


def test_arbeitsfaktor() -> None:
    assert working_scale(None, 1000, 800, 16_384) == 1.0
    assert working_scale(0.1, 1000, 800, 16_384) == 1.0
    assert working_scale(0.12, 1000, 800, 16_384) == 1.0
    assert working_scale(0.2, 1000, 800, 16_384) == pytest.approx(2.0)
    assert working_scale(0.02, 1000, 800, 16_384) == pytest.approx(0.2)
    begrenzt = working_scale(0.5, 30_000, 20_000, 16_384)
    assert 30_000 * begrenzt == pytest.approx(16_384)
    assert working_scale(None, 40_000, 10_000, 16_384) == pytest.approx(16_384 / 40_000)


def test_kachelung_ohne_doppelzaehlung(tmp_path: Path) -> None:
    modell = Kronenfinder()
    ergebnis = ausfuehren(
        auftrag(geo={"bodenaufloesung_m": 0.1}), luftbild(tmp_path / "wald.png"), modell
    )
    kacheln = tile_boxes(1000, 700, 400, 0.25)
    assert ergebnis.tiles == len(kacheln) == len(modell.groessen)
    assert set(modell.groessen) == {(400, 400)}
    assert len(ergebnis.crowns) == len(KRONEN)
    assert ergebnis.merged > 0
    assert ergebnis.image_size == (1000, 700)
    assert ergebnis.ground_resolution_m == 0.1
    assert ergebnis.working_scale == 1.0
    for cx, cy in KRONEN:
        (krone,) = _treffer(ergebnis, cx, cy)
        assert krone.box.x1 - krone.box.x0 == pytest.approx(2 * RADIUS, abs=3)
        assert krone.box.y1 - krone.box.y0 == pytest.approx(2 * RADIUS, abs=3)


def test_groebere_aufloesung_wird_vergroessert_und_zurueckgerechnet(tmp_path: Path) -> None:
    """Ein Bild mit 20 cm je Pixel geht doppelt so groß an das Modell. Die Rahmen
    kommen in Pixeln des Originals zurück."""
    modell = Kronenfinder()
    pfad = luftbild(tmp_path / "grob.png", 500, 350, faktor=0.5)
    ergebnis = ausfuehren(auftrag(geo={"bodenaufloesung_m": 0.2}), pfad, modell)
    assert ergebnis.working_scale == pytest.approx(2.0)
    assert ergebnis.tiles == len(tile_boxes(1000, 700, 400, 0.25))
    assert ergebnis.image_size == (500, 350)
    assert len(ergebnis.crowns) == len(KRONEN)
    for cx, cy in KRONEN:
        (krone,) = _treffer(ergebnis, cx / 2, cy / 2)
        assert (krone.box.x0 + krone.box.x1) / 2 == pytest.approx(cx / 2, abs=2)
        assert (krone.box.y0 + krone.box.y1) / 2 == pytest.approx(cy / 2, abs=2)
        assert krone.box.x1 - krone.box.x0 == pytest.approx(RADIUS, abs=3)


def test_angabe_im_auftrag_geht_der_georeferenz_vor(tmp_path: Path) -> None:
    modell = Kronenfinder()
    pfad = luftbild(tmp_path / "angabe.png")
    ergebnis = ausfuehren(
        auftrag({"ground_resolution_m": 0.1}, {"bodenaufloesung_m": 0.4}), pfad, modell
    )
    assert ergebnis.ground_resolution_m == 0.1
    assert ergebnis.working_scale == 1.0


def test_ohne_aufloesung_in_originalgroesse(tmp_path: Path) -> None:
    modell = Kronenfinder()
    ergebnis = ausfuehren(auftrag(), luftbild(tmp_path / "ohne.png"), modell)
    assert ergebnis.ground_resolution_m is None
    assert ergebnis.working_scale == 1.0
    assert len(ergebnis.crowns) == len(KRONEN)


def test_schwache_rahmen_entfallen(tmp_path: Path) -> None:
    modell = Kronenfinder()
    ergebnis = ausfuehren(auftrag({"min_score": 0.95}), luftbild(tmp_path / "streng.png"), modell)
    assert ergebnis.crowns == []


def test_ohne_bild_kein_lauf(tmp_path: Path) -> None:
    ablage: Any = Ablage({"deepforest-tree": Kronenfinder()})
    kontext = Context(auftrag(), {}, JobControl(), ablage, "deepforest-tree", tmp_path)
    with pytest.raises(AnalysisError):
        asyncio.run(execute(kontext, "w-kronen"))


def test_abgeschnittene_rahmen_kommen_zuletzt() -> None:
    kachel = (300, 0, 700, 400)
    assert touches_inner_edge((0.0, 10.0, 25.0, 60.0), kachel, 1000, 700)
    assert not touches_inner_edge((5.0, 10.0, 25.0, 60.0), kachel, 1000, 700)
    assert touches_inner_edge((300.0, 360.0, 330.0, 400.0), kachel, 1000, 700)
    assert not touches_inner_edge((0.0, 0.0, 30.0, 30.0), (0, 0, 400, 400), 1000, 700)
    voll = Found("Krone", "krone", 0.9, (275.0, 125.0, 325.0, 175.0))
    teil = Found("Krone", "krone", 0.9, (300.0, 125.0, 325.0, 175.0), cut=True)
    behalten, entfallen = merge([teil, voll], 0.15)
    assert behalten == [voll]
    assert entfallen == 1
