"""Gekachelte Objekterkennung mit einem Ersatzmodell ohne Gewichte."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw

from feldblick_analyse.analyses.detection import Found, merge, tile_boxes
from feldblick_analyse.interfaces import Detection
from feldblick_analyse.kinds import Context, execute
from feldblick_protokoll import DetectionPayload
from feldblick_protokoll.loop import AnalysisError, JobControl
from feldblick_protokoll.messages import ClaimedJob

from .test_analysearten import Ablage

KREISE = [(150, 150), (500, 300), (1000, 520), (1023, 700), (1500, 200), (1740, 1100)]
RADIUS = 30


class Kreisfinder:
    """Findet gelbe Kreise. An Kachelgrenzen liefert er wie ein echtes Modell auch
    abgeschnittene Teile, die beim Zusammenführen entfallen müssen."""

    def __init__(self) -> None:
        self.aufrufe: list[tuple[int, int]] = []

    def detect(self, image: Image.Image, queries: list[str], threshold: float) -> list[Detection]:
        self.aufrufe.append(image.size)
        pixel = image.load()
        assert pixel is not None
        gefunden: list[Detection] = []
        besucht: set[tuple[int, int]] = set()
        for y in range(0, image.height, 4):
            for x in range(0, image.width, 4):
                if (x, y) in besucht or pixel[x, y] != (240, 200, 30):
                    continue
                xs, ys = [], []
                stapel = [(x, y)]
                while stapel:
                    px, py = stapel.pop()
                    if (px, py) in besucht or not (
                        0 <= px < image.width and 0 <= py < image.height
                    ):
                        continue
                    if pixel[px, py] != (240, 200, 30):
                        continue
                    besucht.add((px, py))
                    xs.append(px)
                    ys.append(py)
                    stapel.extend([(px + 4, py), (px - 4, py), (px, py + 4), (px, py - 4)])
                box = (float(min(xs)), float(min(ys)), float(max(xs) + 1), float(max(ys) + 1))
                anteil = len(xs) / (3.14 * (RADIUS / 4) ** 2)
                gefunden.append(Detection(queries[0], round(min(0.95, 0.5 + anteil / 2), 3), box))
                gefunden.append(Detection(queries[-1], 0.2, box))
        return [d for d in gefunden if d.score >= threshold]


def wiese(pfad: Path) -> Path:
    bild = Image.new("RGB", (1800, 1200), (60, 130, 50))
    zeichnen = ImageDraw.Draw(bild)
    for cx, cy in KREISE:
        zeichnen.ellipse((cx - RADIUS, cy - RADIUS, cx + RADIUS, cy + RADIUS), fill=(240, 200, 30))
    bild.save(pfad)
    return pfad


def auftrag(**werte: Any) -> ClaimedJob:
    params = {
        "object_set": "blueten",
        "prompt_set": "test-v1",
        "classes": {"gelb": ["a yellow flower"], "bluetenkopf": ["a flower head"]},
        "groups": {"gelb": "bluete", "bluetenkopf": "bluete"},
        "min_score": 0.1,
        "tile_size": 512,
        "tile_overlap": 0.25,
        "nms_iou": 0.5,
        "max_side": 4096,
    } | werte
    return ClaimedJob(
        job_id="00000000-0000-0000-0000-000000000014",
        kind="detection",
        queue="GPU",
        params=params,
        seed=0,
        attempt=1,
        lease_seconds=120,
        heartbeat_seconds=30,
        inputs=[],
        context={},
    )


def ausfuehren(tmp_path: Path, job: ClaimedJob, modell: Any) -> DetectionPayload:
    ablage: Any = Ablage({"owlv2-base-ensemble": modell})
    pfad = wiese(tmp_path / "wiese.png")
    kontext = Context(job, {"bild": pfad}, JobControl(), ablage, "owlv2-base-ensemble", tmp_path)
    umschlag, _ = asyncio.run(execute(kontext, "w-erkennung"))
    assert isinstance(umschlag.payload, DetectionPayload)
    return umschlag.payload


def test_kacheln_decken_das_bild_ab() -> None:
    kacheln = tile_boxes(1800, 1200, 512, 0.25)
    assert kacheln[0] == (0, 0, 512, 512)
    assert max(k[2] for k in kacheln) == 1800
    assert max(k[3] for k in kacheln) == 1200
    assert all(k[2] - k[0] == 512 and k[3] - k[1] == 512 for k in kacheln)
    assert tile_boxes(300, 200, 512, 0.25) == [(0, 0, 300, 200)]


def test_kachelung_ohne_doppelzaehlung(tmp_path: Path) -> None:
    modell = Kreisfinder()
    ergebnis = ausfuehren(tmp_path, auftrag(), modell)
    assert ergebnis.tiles == len(modell.aufrufe) == len(tile_boxes(1800, 1200, 512, 0.25))
    assert len(ergebnis.detections) == len(KREISE)
    assert ergebnis.merged > 0
    assert {d.label for d in ergebnis.detections} == {"gelb"}
    for cx, cy in KREISE:
        treffer = [
            d
            for d in ergebnis.detections
            if d.box.x0 <= cx <= d.box.x1 and d.box.y0 <= cy <= d.box.y1
        ]
        assert len(treffer) == 1
        box = treffer[0].box
        assert box.x1 - box.x0 == pytest.approx(2 * RADIUS, abs=6)
    assert ergebnis.image_size == (1800, 1200)
    assert ergebnis.object_set == "blueten"


def test_eine_kachel_fuer_kleine_bilder(tmp_path: Path) -> None:
    modell = Kreisfinder()
    ergebnis = ausfuehren(tmp_path, auftrag(tile_size=4096), modell)
    assert ergebnis.tiles == 1
    assert len(ergebnis.detections) == len(KREISE)


def test_rahmen_in_originalkoordinaten(tmp_path: Path) -> None:
    modell = Kreisfinder()
    ergebnis = ausfuehren(tmp_path, auftrag(max_side=900, tile_size=4096), modell)
    assert modell.aufrufe == [(900, 600)]
    assert ergebnis.image_size == (1800, 1200)
    mitten = sorted(
        ((d.box.x0 + d.box.x1) / 2, (d.box.y0 + d.box.y1) / 2) for d in ergebnis.detections
    )
    for (mx, my), (cx, cy) in zip(mitten, sorted(KREISE), strict=True):
        assert mx == pytest.approx(cx, abs=8)
        assert my == pytest.approx(cy, abs=8)


def test_zusammenfuehren_nur_innerhalb_einer_gruppe() -> None:
    a = Found("gelb", "bluete", 0.9, (0, 0, 10, 10))
    b = Found("bluetenkopf", "bluete", 0.6, (1, 1, 10, 10))
    c = Found("insekt", "insekt", 0.7, (0, 0, 10, 10))
    d = Found("gelb", "bluete", 0.5, (40, 40, 50, 50))
    behalten, entfallen = merge([b, c, d, a], 0.5)
    assert behalten == [a, c, d]
    assert entfallen == 1
    teil = Found("gelb", "bluete", 0.4, (0, 0, 10, 4))
    behalten, entfallen = merge([a, teil], 0.5)
    assert behalten == [a]
    assert entfallen == 1


def test_ohne_objektsatz_kein_lauf(tmp_path: Path) -> None:
    with pytest.raises(AnalysisError):
        ausfuehren(tmp_path, auftrag(classes={}), Kreisfinder())


BLAU = (40, 60, 200)


class Farbfinder:
    """Ersatz für die Bildabfrage. Der Abfragevektor ist die mittlere Farbe des Beispielrahmens,
    gefunden werden einfarbige Flecken, deren Farbe einem Abfragevektor nahe kommt."""

    def __init__(self) -> None:
        self.beispiele: list[tuple[tuple[int, int], tuple[float, float, float, float]]] = []

    def embed_examples(
        self, image: Image.Image, boxes: list[tuple[float, float, float, float]]
    ) -> np.ndarray:
        zeilen = []
        for box in boxes:
            self.beispiele.append((image.size, box))
            ausschnitt = np.asarray(image.crop(box), dtype=np.float32)
            zeilen.append(ausschnitt.reshape(-1, 3).mean(axis=0))
        return np.stack(zeilen)

    def detect_examples(
        self, image: Image.Image, queries: np.ndarray, threshold: float
    ) -> list[Detection]:
        farben = np.asarray(image, dtype=np.float32)
        abstaende = np.linalg.norm(farben[:, :, None, :] - queries[None, None], axis=3).min(axis=2)
        gefunden = []
        besucht: set[tuple[int, int]] = set()
        for y in range(0, image.height, 4):
            for x in range(0, image.width, 4):
                abstand = float(abstaende[y, x])
                if (x, y) in besucht or abstand > 60:
                    continue
                xs, ys, stapel = [], [], [(x, y)]
                while stapel:
                    px, py = stapel.pop()
                    if (px, py) in besucht or not (
                        0 <= px < image.width and 0 <= py < image.height
                    ):
                        continue
                    if abstaende[py, px] > 60:
                        continue
                    besucht.add((px, py))
                    xs.append(px)
                    ys.append(py)
                    stapel.extend([(px + 4, py), (px - 4, py), (px, py + 4), (px, py - 4)])
                box = (float(min(xs)), float(min(ys)), float(max(xs) + 1), float(max(ys) + 1))
                gefunden.append(Detection("beispiel", 0.9 - abstand / 200, box))
        return [d for d in gefunden if d.score >= threshold]


def bunte_wiese(pfad: Path) -> Path:
    wiese(pfad)
    bild = Image.open(pfad)
    zeichnen = ImageDraw.Draw(bild)
    for cx, cy in [(300, 900), (900, 150)]:
        zeichnen.ellipse((cx - RADIUS, cy - RADIUS, cx + RADIUS, cy + RADIUS), fill=BLAU)
    bild.save(pfad)
    return pfad


def test_erkennung_nach_beispielen(tmp_path: Path) -> None:
    modell = Farbfinder()
    vorlage = wiese(tmp_path / "vorlage.png")
    job = auftrag(
        classes=None,
        object_set="vorlage:1",
        prompt_set="beispiele",
        label="Hahnenfuß",
        beispiele=[{"eingabe": "beispiel-0", "box": [470, 270, 530, 330]}],
        max_side=900,
    )
    ablage: Any = Ablage({"owlv2-base-ensemble": modell})
    eingaben = {"bild": bunte_wiese(tmp_path / "wiese.png"), "beispiel-0": vorlage}
    kontext = Context(job, eingaben, JobControl(), ablage, "owlv2-base-ensemble", tmp_path)
    umschlag, _ = asyncio.run(execute(kontext, "w-erkennung"))
    ergebnis = umschlag.payload
    assert isinstance(ergebnis, DetectionPayload)
    # Das Beispiel wurde im selben Maßstab wie das Foto gesehen, also halb so groß.
    (groesse, (x0, _, x1, _)), *_ = modell.beispiele
    assert groesse == (512, 512)
    assert x1 - x0 == pytest.approx(30, abs=1)
    assert len(ergebnis.detections) == len(KREISE)
    assert {d.label for d in ergebnis.detections} == {"Hahnenfuß"}
    assert ergebnis.object_set == "vorlage:1"
    assert ergebnis.image_size == (1800, 1200)


def test_beispiele_brauchen_ein_passendes_modell(tmp_path: Path) -> None:
    job = auftrag(classes=None, beispiele=[{"eingabe": "beispiel-0", "box": [0, 0, 10, 10]}])
    ablage: Any = Ablage({"owlv2-base-ensemble": Kreisfinder()})
    pfad = wiese(tmp_path / "wiese.png")
    eingaben = {"bild": pfad, "beispiel-0": pfad}
    kontext = Context(job, eingaben, JobControl(), ablage, "owlv2-base-ensemble", tmp_path)
    with pytest.raises(AnalysisError, match="Beispielen"):
        asyncio.run(execute(kontext, "w-erkennung"))
    zu_viele = auftrag(classes=None, beispiele=[])
    leer: Any = Ablage({})
    kontext = Context(zu_viele, eingaben, JobControl(), leer, "owlv2-base-ensemble", tmp_path)
    with pytest.raises(AnalysisError, match="Beispiele"):
        asyncio.run(execute(kontext, "w-erkennung"))
