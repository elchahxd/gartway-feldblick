"""Simulator: jedes Szenario und Determinismus."""

from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from analyse_simulator import beispiele
from analyse_simulator.scenarios import SimulatedCrashError, choose
from analyse_simulator.worker import Simulator
from feldblick_protokoll import ClaimedJob, CrownPayload, DetectionPayload, ResultEnvelope
from feldblick_protokoll.loop import AnalysisError, JobCancelledError, JobControl


def bild(pfad: Path, saat: int = 1, groesse: tuple[int, int] = (320, 240)) -> Path:
    rng = np.random.default_rng(saat)
    grund = rng.integers(0, 255, (groesse[1] // 8, groesse[0] // 8, 3), dtype=np.uint8)
    daten = np.kron(grund, np.ones((8, 8, 1), dtype=np.uint8))
    Image.fromarray(daten, "RGB").save(pfad, "PNG")
    return pfad


def kandidaten(pfad: Path) -> Path:
    taxa = [
        {"taxon_key": 1000 + i, "scientific_name": f"Art {i}", "genus": f"Gattung {i // 3}"}
        for i in range(40)
    ]
    pfad.write_text(json.dumps({"id": "test-1", "taxa": taxa}), encoding="utf-8")
    return pfad


def auftrag(art: str, **params: Any) -> ClaimedJob:
    queue = "CPU" if art == "capture_kind" else "GPU"
    return ClaimedJob(
        job_id="00000000-0000-0000-0000-000000000001",
        kind=art,
        queue=queue,  # type: ignore[arg-type]
        params=params,
        seed=7,
        attempt=1,
        lease_seconds=120,
        heartbeat_seconds=30,
        inputs=[],
        context={"width": 320, "height": 240},
    )


@pytest.fixture
def sim(tmp_path: Path) -> Simulator:
    return Simulator("sim-test", tmp_path / "arbeit", cold_start_seconds=0.05)


async def ausfuehren(
    sim: Simulator, job: ClaimedJob, eingaben: dict[str, Path]
) -> tuple[ResultEnvelope, dict[str, bytes]]:
    umschlag, dateien = await sim.analyse(job, eingaben, JobControl())
    inhalt = {n: (d.read_bytes() if isinstance(d, Path) else d) for n, d in dateien.items()}
    return umschlag, inhalt


def softmax_max(werte: list[float]) -> float:
    exp = np.exp(np.array(werte) - max(werte))
    return float((exp / exp.sum()).max())


@pytest.mark.parametrize("art", ["capture_kind", "species", "detection", "crowns", "structure"])
async def test_gleiches_bild_gleiches_ergebnis(sim: Simulator, tmp_path: Path, art: str) -> None:
    eingaben = {"bild": bild(tmp_path / "a.png"), "kandidaten": kandidaten(tmp_path / "k.json")}
    erstes = await ausfuehren(sim, auftrag(art), eingaben)
    zweites = await ausfuehren(sim, auftrag(art), eingaben)
    assert erstes[0].payload == zweites[0].payload
    assert erstes[1] == zweites[1]
    assert erstes[0].model.name == "feldblick-simulator"
    anderes = await ausfuehren(sim, auftrag(art), {**eingaben, "bild": bild(tmp_path / "b.png", 2)})
    if art != "crowns":
        assert anderes[0].payload != erstes[0].payload


async def test_normal_liefert_eindeutige_bestimmung(sim: Simulator, tmp_path: Path) -> None:
    eingaben = {"bild": bild(tmp_path / "a.png"), "kandidaten": kandidaten(tmp_path / "k.json")}
    umschlag, _ = await ausfuehren(sim, auftrag("species"), eingaben)
    werte = [s.score for s in umschlag.payload.scores]  # type: ignore[union-attr]
    assert len(werte) == 20
    assert werte == sorted(werte, reverse=True)
    assert softmax_max(werte) > 0.8
    art, _ = await ausfuehren(sim, auftrag("capture_kind"), eingaben)
    assert max(art.payload.scores.values()) >= 0.85  # type: ignore[union-attr]


async def test_unsicher_liefert_flache_verteilungen(sim: Simulator, tmp_path: Path) -> None:
    eingaben = {"bild": bild(tmp_path / "a.png"), "kandidaten": kandidaten(tmp_path / "k.json")}
    umschlag, _ = await ausfuehren(sim, auftrag("species", scenario="unsicher"), eingaben)
    werte = [s.score for s in umschlag.payload.scores]  # type: ignore[union-attr]
    assert softmax_max(werte) < 0.5
    art, _ = await ausfuehren(sim, auftrag("capture_kind", scenario="unsicher"), eingaben)
    assert max(art.payload.scores.values()) < 0.5  # type: ignore[union-attr]


async def test_hinweise_aus_metadaten_bestimmen_die_aufnahmeart(
    sim: Simulator, tmp_path: Path
) -> None:
    eingaben = {"bild": bild(tmp_path / "a.png")}
    faelle = {
        "AERIAL": {"geo": {"epsg": 25832}},
        "TOPDOWN": {"metadata": {"kameraneigung_grad": -88.0}},
    }
    for erwartet, kontext in faelle.items():
        job = auftrag("capture_kind").model_copy(update={"context": kontext})
        umschlag, _ = await ausfuehren(sim, job, eingaben)
        werte = umschlag.payload.scores  # type: ignore[union-attr]
        assert max(werte, key=lambda k: werte[k]) == erwartet
    for klasse in ("CLOSEUP", "OBLIQUE", "LANDSCAPE"):
        umschlag, _ = await ausfuehren(
            sim, auftrag("capture_kind", sim_capture_kind=klasse), eingaben
        )
        werte = umschlag.payload.scores  # type: ignore[union-attr]
        assert max(werte, key=lambda k: werte[k]) == klasse


async def test_leer_liefert_keine_erkennungen(sim: Simulator, tmp_path: Path) -> None:
    eingaben = {"bild": bild(tmp_path / "a.png")}
    satz = {"gelb": ["a yellow flower"]}
    voll, _ = await ausfuehren(sim, auftrag("detection", classes=satz), eingaben)
    leer, _ = await ausfuehren(sim, auftrag("detection", scenario="leer"), eingaben)
    kronen, _ = await ausfuehren(sim, auftrag("crowns", scenario="leer"), eingaben)
    assert isinstance(voll.payload, DetectionPayload)
    assert voll.payload.detections
    assert {d.label for d in voll.payload.detections} == {"gelb"}
    assert voll.payload.image_size == (320, 240)
    assert all(d.box.x1 <= 320 and d.box.y1 <= 240 for d in voll.payload.detections)
    assert isinstance(leer.payload, DetectionPayload)
    assert leer.payload.detections == []
    assert isinstance(kronen.payload, CrownPayload)
    assert kronen.payload.crowns == []


async def test_kronen_passen_zur_bodenaufloesung(sim: Simulator, tmp_path: Path) -> None:
    eingaben = {"bild": bild(tmp_path / "a.png", groesse=(800, 800))}
    umschlag, _ = await ausfuehren(sim, auftrag("crowns", ground_resolution_m=0.1), eingaben)
    assert isinstance(umschlag.payload, CrownPayload)
    kronen = umschlag.payload.crowns
    assert kronen
    durchmesser = [(k.box.x1 - k.box.x0) * 0.1 for k in kronen]
    assert 3.0 < float(np.median(durchmesser)) <= 10.0
    assert umschlag.payload.tiles == math.ceil(800 / 400) ** 2


async def test_strukturkarten_als_png(sim: Simulator, tmp_path: Path) -> None:
    eingaben = {"bild": bild(tmp_path / "a.png")}
    umschlag, dateien = await ausfuehren(sim, auftrag("structure", clusters=4), eingaben)
    nutzlast = umschlag.payload
    assert umschlag.files == ["cluster.png", "pca.png", "projektion.npy", "varimax.png"]
    assert len(nutzlast.clusters) == 4  # type: ignore[union-attr]
    assert sum(c.area_fraction for c in nutzlast.clusters) == pytest.approx(1)  # type: ignore[union-attr]
    flaechen = [c.area_fraction for c in nutzlast.clusters]  # type: ignore[union-attr]
    assert flaechen == sorted(flaechen, reverse=True)
    assert dateien["pca.png"].startswith(b"\x89PNG")
    assert nutzlast.quality == "voll"  # type: ignore[union-attr]
    vorschau, _ = await ausfuehren(
        sim, auftrag("structure").model_copy(update={"queue": "CPU"}), eingaben
    )
    assert vorschau.payload.quality == "vorschau"  # type: ignore[union-attr]


async def test_fehler(sim: Simulator, tmp_path: Path) -> None:
    with pytest.raises(AnalysisError) as fehler:
        await ausfuehren(
            sim, auftrag("species", scenario="fehler"), {"bild": bild(tmp_path / "a.png")}
        )
    assert fehler.value.error_class == "modell"
    with pytest.raises(AnalysisError) as fehler:
        await ausfuehren(sim, auftrag("species"), {"bild": bild(tmp_path / "a.png")})
    assert (fehler.value.error_class, fehler.value.retryable) == ("eingabe", False)


async def test_abbruch_simuliert_absturz(sim: Simulator, tmp_path: Path) -> None:
    with pytest.raises(SimulatedCrashError):
        await ausfuehren(
            sim, auftrag("structure", scenario="abbruch"), {"bild": bild(tmp_path / "a.png")}
        )


async def test_langsam_meldet_fortschritt_und_reagiert_auf_abbruch(
    sim: Simulator, tmp_path: Path
) -> None:
    eingaben = {"bild": bild(tmp_path / "a.png")}
    steuerung = JobControl()
    umschlag, _ = await sim.analyse(
        auftrag("capture_kind", scenario="langsam", dauer_sekunden=0.05), eingaben, steuerung
    )
    assert steuerung.progress == 1.0
    assert umschlag.params["scenario"] == "langsam"
    abbrechen = JobControl()
    abbrechen.cancelled.set()
    with pytest.raises(JobCancelledError):
        await sim.analyse(
            auftrag("capture_kind", scenario="langsam", dauer_sekunden=0.05), eingaben, abbrechen
        )


async def test_kaltstart_verzoegert_nur_den_ersten_auftrag(tmp_path: Path) -> None:
    sim = Simulator("sim-kalt", tmp_path, scenario="kaltstart", cold_start_seconds=0.2)
    eingaben = {"bild": bild(tmp_path / "a.png")}
    loop = asyncio.get_running_loop()
    beginn = loop.time()
    await sim.analyse(auftrag("capture_kind"), eingaben, JobControl())
    erster = loop.time() - beginn
    beginn = loop.time()
    await sim.analyse(auftrag("capture_kind"), eingaben, JobControl())
    zweiter = loop.time() - beginn
    assert erster >= 0.2 > zweiter


def test_unbekanntes_szenario() -> None:
    assert choose({}, "leer") == "leer"
    with pytest.raises(ValueError, match="Szenario"):
        choose({"scenario": "zauber"}, "normal")


BEISPIELFOTOS = Path(__file__).resolve().parents[3] / "web" / "bildschirmfotos" / "fotos"


def test_beispielfoto_wird_auch_verkleinert_erkannt(tmp_path: Path) -> None:
    original = Image.open(BEISPIELFOTOS / "fall-1.jpg")
    kleiner = tmp_path / "kleiner.jpg"
    original.resize((original.width // 3, original.height // 3)).save(kleiner, "JPEG", quality=70)
    eintrag = beispiele.finde(Image.open(kleiner))
    assert eintrag is not None
    assert eintrag["art"] == "Cardamine pratensis"
    assert beispiele.finde(Image.open(bild(tmp_path / "rauschen.png"))) is None


def test_ausschnitt_ohne_bluete_nennt_keine_art() -> None:
    art = "Cardamine pratensis"
    eintrag = {"art": art, "blueten": [[0.1, 0.1, 0.2, 0.2, art]]}
    assert beispiele.art_im_ausschnitt(eintrag, None) == "Cardamine pratensis"
    ganz = {"x0": 0.0, "y0": 0.0, "x1": 1.0, "y1": 1.0}
    assert beispiele.art_im_ausschnitt(eintrag, ganz) == "Cardamine pratensis"
    leer = {"x0": 0.5, "y0": 0.5, "x1": 0.9, "y1": 0.9}
    assert beispiele.art_im_ausschnitt(eintrag, leer) is None
