"""Analysearten des echten Workers mit winzigen Ersatzmodellen."""

from __future__ import annotations

import asyncio
import io
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest
import torch
from PIL import Image

from feldblick_analyse.analyses.capture_kind import CLASSES, distribution
from feldblick_analyse.images import load_image
from feldblick_analyse.kinds import Context, execute, usable
from feldblick_analyse.registry import ModelStore
from feldblick_analyse.runtime import Runtime
from feldblick_protokoll import HABITATS, CaptureKindPayload, HabitatPayload
from feldblick_protokoll.loop import AnalysisError, JobControl
from feldblick_protokoll.messages import ClaimedJob

from .test_umsetzungen import ids

SIGLIP = "siglip2-base-patch16-224"
PROMPTS = {k: [f"ein Foto der Klasse {k.lower()}", f"a photo of {k.lower()}"] for k in CLASSES}


def _siglip_klein() -> Any:
    from transformers import SiglipConfig, SiglipModel

    from feldblick_analyse.models.siglip import SiglipClassifier

    torch.manual_seed(0)
    klein = dict(hidden_size=16, intermediate_size=32, num_hidden_layers=1, num_attention_heads=2)
    config = SiglipConfig(
        text_config=dict(vocab_size=100, max_position_embeddings=64, **klein),
        vision_config=dict(image_size=32, patch_size=16, **klein),
    )
    return SiglipClassifier(
        SiglipModel(config),
        lambda texte: {"input_ids": ids(texte, 64)},
        image_size=32,
        mean=(0.5, 0.5, 0.5),
        std=(0.5, 0.5, 0.5),
        runtime=Runtime(),
        name=SIGLIP,
        revision="test",
    )


class Ablage:
    """Ersatz für ModelStore mit fertig geladenen Modellen."""

    def __init__(self, modelle: dict[str, Any]) -> None:
        self.modelle = modelle
        self.runtime = Runtime()

    def get(self, name: str) -> Any:
        return self.modelle[name]

    def revision(self, name: str) -> str:
        return "test"


def _auftrag(params: dict[str, Any], seed: int = 7, kind: str = "capture_kind") -> ClaimedJob:
    return ClaimedJob(
        job_id="00000000-0000-0000-0000-000000000001",
        kind=kind,
        queue="CPU",
        params=params,
        seed=seed,
        attempt=1,
        lease_seconds=120,
        heartbeat_seconds=30,
        inputs=[],
        context={},
    )


def _bild(pfad: Path, breite: int = 640, hoehe: int = 480) -> Path:
    Image.new("RGB", (breite, hoehe), (90, 140, 60)).save(pfad, "JPEG")
    return pfad


def _kontext(
    tmp_path: Path, params: dict[str, Any], bild: Path | None, kind: str = "capture_kind"
) -> Context:
    return Context(
        job=_auftrag(params, kind=kind),
        inputs={"bild": bild} if bild else {},
        control=JobControl(),
        store=cast(ModelStore, Ablage({SIGLIP: _siglip_klein()})),
        model=SIGLIP,
        workdir=tmp_path,
    )


def test_bildzuordnung_nur_mit_siglip() -> None:
    assert usable([SIGLIP]) == {"capture_kind": SIGLIP, "habitat": SIGLIP}
    assert "capture_kind" not in usable(["bioclip-2"])
    assert "habitat" not in usable(["bioclip-2"])


def test_bildzuordnung_liefert_verteilung_mit_herkunft(tmp_path: Path) -> None:
    bild = _bild(tmp_path / "wiese.jpg")
    params = {"prompt_set": "v1", "prompts": PROMPTS}
    erstes, dateien = asyncio.run(execute(_kontext(tmp_path, params, bild), "analyse-1"))
    zweites, _ = asyncio.run(execute(_kontext(tmp_path, params, bild), "analyse-1"))
    assert dateien == {}
    nutzlast = erstes.payload
    assert isinstance(nutzlast, CaptureKindPayload)
    assert set(nutzlast.scores) == set(CLASSES)
    assert sum(nutzlast.scores.values()) == pytest.approx(1.0, abs=1e-6)
    assert nutzlast.prompt_set == "v1"
    assert erstes.model.name == SIGLIP
    assert erstes.model.revision == "test"
    assert erstes.params == params
    assert erstes.seed == 7
    assert erstes.device.startswith("cpu")
    assert erstes.gpu_seconds == 0.0
    assert zweites.payload == nutzlast


def test_bildzuordnung_mit_motiven_fuer_die_kandidatenliste(tmp_path: Path) -> None:
    bild = _bild(tmp_path / "pilz.jpg")
    motive = {"pflanze": ["a flowering plant", "eine Pflanze"], "pilz": ["a mushroom", "ein Pilz"]}
    params = {"prompt_set": "v1", "prompts": PROMPTS, "subject_prompts": motive}
    ergebnis, _ = asyncio.run(execute(_kontext(tmp_path, params, bild), "analyse-1"))
    nutzlast = ergebnis.payload
    assert isinstance(nutzlast, CaptureKindPayload)
    assert nutzlast.subjects is not None
    assert set(nutzlast.subjects) == {"pflanze", "pilz"}
    assert sum(nutzlast.subjects.values()) == pytest.approx(1.0, abs=1e-6)
    ohne, _ = asyncio.run(execute(_kontext(tmp_path, {"prompts": PROMPTS}, bild), "analyse-1"))
    assert isinstance(ohne.payload, CaptureKindPayload)
    assert ohne.payload.subjects is None
    kaputt = params | {"subject_prompts": {"pilz": ["ein Pilz"]}}
    with pytest.raises(AnalysisError):
        asyncio.run(execute(_kontext(tmp_path, kaputt, bild), "analyse-1"))


def test_bildzuordnung_ohne_beschreibungen_oder_bild(tmp_path: Path) -> None:
    bild = _bild(tmp_path / "wiese.jpg")
    with pytest.raises(AnalysisError) as fehler:
        asyncio.run(execute(_kontext(tmp_path, {"prompts": {"CLOSEUP": ["x"]}}, bild), "a-1"))
    assert (fehler.value.error_class, fehler.value.retryable) == ("eingabe", False)
    with pytest.raises(AnalysisError):
        asyncio.run(execute(_kontext(tmp_path, {"prompts": PROMPTS}, None), "a-1"))
    kaputt = tmp_path / "kaputt.jpg"
    kaputt.write_bytes(b"\xff\xd8\xff" + b"0" * 100)
    with pytest.raises(AnalysisError):
        asyncio.run(execute(_kontext(tmp_path, {"prompts": PROMPTS}, kaputt), "a-1"))


def test_grosses_bild_wird_verkleinert_und_gedreht(tmp_path: Path) -> None:
    exif = Image.Exif()
    exif[0x0112] = 6
    puffer = io.BytesIO()
    Image.new("RGB", (4000, 3000), (200, 200, 200)).save(puffer, "JPEG", exif=exif.tobytes())
    pfad = tmp_path / "gross.jpg"
    pfad.write_bytes(puffer.getvalue())
    bild = load_image(pfad)
    assert max(bild.size) <= 1024
    assert bild.height > bild.width


def test_verteilung_summiert_genau_eins() -> None:
    werte = distribution({k: v for k, v in zip(CLASSES, (0.1, 0.2, 0.3, 0.15, 0.25), strict=True)})
    assert sum(werte.values()) == pytest.approx(1.0, abs=1e-9)
    assert werte["OBLIQUE"] == pytest.approx(0.3)


def _openclip_scorer() -> Any:
    from feldblick_analyse.models.bioclip import OpenClipScorer

    from .test_umsetzungen import _openclip_klein

    torch.manual_seed(0)
    modell = _openclip_klein()

    def tokenize(texte: Any) -> torch.Tensor:
        return ids(texte, 77, 49408)

    return OpenClipScorer(
        modell,
        tokenize,
        image_size=32,
        mean=(0.5, 0.5, 0.5),
        std=(0.5, 0.5, 0.5),
        resample="bicubic",
        runtime=Runtime(),
        name="bioclip-2",
        revision="test",
    )


def _kandidaten(pfad: Path, anzahl: int = 30) -> Path:
    import json

    taxa = [
        {
            "taxon_key": 1000 + i,
            "kingdom": "Plantae",
            "phylum": "Tracheophyta",
            "class": "Magnoliopsida",
            "order": "Ordnung",
            "family": f"Familie{i % 3}",
            "genus": f"Gattung{i % 7}",
            "canonical_name": f"Gattung{i % 7} art{i}",
            "name_en": f"plant {i}" if i % 2 else None,
        }
        for i in range(anzahl)
    ]
    pfad.write_text(json.dumps({"id": "probe", "taxa": taxa}), encoding="utf-8")
    return pfad


def _art_kontext(
    tmp_path: Path, params: dict[str, Any], scorer: Any, inputs: dict[str, Path]
) -> Context:
    job = _auftrag(params).model_copy(update={"kind": "species", "queue": "GPU"})
    return Context(
        job=job,
        inputs=inputs,
        control=JobControl(),
        store=cast(ModelStore, Ablage({"bioclip-2": scorer})),
        model="bioclip-2",
        workdir=tmp_path,
        cache=tmp_path / "zwischenspeicher",
    )


def test_artbestimmung_mit_zwischenspeicher_und_ausschnitt(tmp_path: Path) -> None:
    from feldblick_analyse.analyses import species as art
    from feldblick_protokoll import SpeciesPayload

    art._memory.clear()
    scorer = _openclip_scorer()
    aufrufe: list[int] = []
    original = scorer.text_features

    def zaehlen(texte: Any) -> Any:
        aufrufe.append(len(texte))
        return original(texte)

    scorer.text_features = zaehlen
    eingaben = {"bild": _bild(tmp_path / "nah.jpg"), "kandidaten": _kandidaten(tmp_path / "k.json")}
    erstes, _ = asyncio.run(execute(_art_kontext(tmp_path, {}, scorer, eingaben), "w"))
    nutzlast = erstes.payload
    assert isinstance(nutzlast, SpeciesPayload)
    assert nutzlast.candidate_list == "probe"
    assert len(nutzlast.scores) == 20
    werte = [s.score for s in nutzlast.scores]
    assert werte == sorted(werte, reverse=True)
    assert sum(aufrufe) == 30 + 15, "zwei Texte für Taxa mit englischem Namen, sonst einer"
    assert len(list((tmp_path / "zwischenspeicher").glob("*.npy"))) == 1

    art._memory.clear()
    zweites, _ = asyncio.run(execute(_art_kontext(tmp_path, {}, scorer, eingaben), "w"))
    assert sum(aufrufe) == 45, "Textmerkmale kommen aus dem Zwischenspeicher"
    assert zweites.payload == nutzlast

    ausschnitt = {"x0": 10, "y0": 20, "x1": 300, "y1": 200}
    drittes, _ = asyncio.run(
        execute(_art_kontext(tmp_path, {"region": ausschnitt}, scorer, eingaben), "w")
    )
    assert isinstance(drittes.payload, SpeciesPayload)
    assert drittes.payload.region is not None
    assert drittes.payload.region.x1 == 300
    with pytest.raises(AnalysisError):
        asyncio.run(
            execute(
                _art_kontext(
                    tmp_path,
                    {"region": {"x0": 900, "y0": 0, "x1": 950, "y1": 40}},
                    scorer,
                    eingaben,
                ),
                "w",
            )
        )
    with pytest.raises(AnalysisError) as fehler:
        asyncio.run(execute(_art_kontext(tmp_path, {}, scorer, {"bild": eingaben["bild"]}), "w"))
    assert fehler.value.error_class == "eingabe"


def test_artbestimmung_ohne_beschreibbaren_zwischenspeicher(tmp_path: Path) -> None:
    """Ohne beschreibbaren Zwischenspeicher wird der Auftrag langsamer, scheitert aber nicht."""
    from feldblick_analyse.analyses import species as art
    from feldblick_protokoll import SpeciesPayload

    art._memory.clear()
    gesperrt = tmp_path / "gesperrt"
    gesperrt.write_text("kein Verzeichnis", encoding="utf-8")
    scorer = _openclip_scorer()
    eingaben = {"bild": _bild(tmp_path / "nah.jpg"), "kandidaten": _kandidaten(tmp_path / "k.json")}
    kontext = replace(_art_kontext(tmp_path, {}, scorer, eingaben), cache=gesperrt / "zwischen")
    ergebnis, _ = asyncio.run(execute(kontext, "w"))
    assert isinstance(ergebnis.payload, SpeciesPayload)
    assert len(ergebnis.payload.scores) == 20
    assert len(art._memory) == 1, "die Matrix bleibt im Speicher des Workers"


def test_artbestimmung_mit_siglip_nur_auf_wunsch(tmp_path: Path) -> None:
    """SigLIP 2 rechnet die Artbestimmung nur für Aufträge, die es als Vergleich verlangen."""
    from feldblick_analyse.__main__ import Prepared, model_for, served_models
    from feldblick_analyse.analyses import species as art
    from feldblick_protokoll import SpeciesPayload

    assert "species" not in usable([SIGLIP])
    assert usable(["bioclip-2", SIGLIP])["species"] == "bioclip-2"
    vorbereitet = Prepared(
        Runtime(), cast(ModelStore, None), ["bioclip-2", SIGLIP], usable(["bioclip-2", SIGLIP])
    )
    assert SIGLIP in served_models(vorbereitet)
    assert model_for(_auftrag({}, kind="species"), vorbereitet) == "bioclip-2"
    assert model_for(_auftrag({"model": SIGLIP}, kind="species"), vorbereitet) == SIGLIP

    art._memory.clear()
    eingaben = {"bild": _bild(tmp_path / "nah.jpg"), "kandidaten": _kandidaten(tmp_path / "k.json")}
    kontext = replace(
        _art_kontext(tmp_path, {"model": SIGLIP}, None, eingaben),
        store=cast(ModelStore, Ablage({SIGLIP: _siglip_klein()})),
        model=SIGLIP,
    )
    ergebnis, _ = asyncio.run(execute(kontext, "w"))
    assert isinstance(ergebnis.payload, SpeciesPayload)
    assert ergebnis.model.name == SIGLIP
    werte = [s.score for s in ergebnis.payload.scores]
    assert len(werte) == 20
    assert werte == sorted(werte, reverse=True)


def test_bevorzugtes_modell_des_betreibers() -> None:
    """Ein Worker kann BioCLIP 2.5 statt BioCLIP 2 nutzen, ohne dass Aufträge es verlangen."""
    neu = "bioclip-2.5-vith14"
    assert usable(["bioclip-2", neu], [neu])["species"] == neu
    assert usable([neu], [neu]) == {"species": neu}
    assert usable(["bioclip-2", neu])["species"] == "bioclip-2"
    assert usable(["bioclip-2"], [neu])["species"] == "bioclip-2", "fehlt es, gilt der Standard"
    assert "capture_kind" not in usable(["bioclip-2", neu], [neu])


def test_texte_folgen_der_taxonomie() -> None:
    from feldblick_analyse.analyses.species import taxon_texts

    texte = taxon_texts(
        {
            "kingdom": "Plantae",
            "phylum": "Tracheophyta",
            "class": "Magnoliopsida",
            "order": "Asterales",
            "family": "Asteraceae",
            "canonical_name": "Bellis perennis",
            "name_en": "Common Daisy",
        }
    )
    assert texte == [
        "a photo of Plantae Tracheophyta Magnoliopsida Asterales Asteraceae Bellis perennis.",
        "a photo of Plantae Tracheophyta Magnoliopsida Asterales Asteraceae Bellis perennis "
        "with common name Common Daisy.",
    ]
    assert usable(["bioclip-2"]) == {"species": "bioclip-2"}


LEBENSRAEUME = {h: [f"ein Foto von {h}", f"a photo of {h}"] for h in HABITATS}


def test_lebensraum_liefert_verteilung_ueber_alle_typen(tmp_path: Path) -> None:
    bild = _bild(tmp_path / "landschaft.jpg")
    params = {"prompt_set": "v1", "prompts": LEBENSRAEUME}
    ergebnis, dateien = asyncio.run(
        execute(_kontext(tmp_path, params, bild, kind="habitat"), "analyse-1")
    )
    assert dateien == {}
    nutzlast = ergebnis.payload
    assert isinstance(nutzlast, HabitatPayload)
    assert set(nutzlast.scores) == set(HABITATS)
    assert sum(nutzlast.scores.values()) == pytest.approx(1.0, abs=1e-6)
    assert nutzlast.prompt_set == "v1"
    assert ergebnis.model.name == SIGLIP

    with pytest.raises(AnalysisError) as fehler:
        asyncio.run(
            execute(_kontext(tmp_path, {"prompts": {"wald": ["x"]}}, bild, kind="habitat"), "a-1")
        )
    assert (fehler.value.error_class, fehler.value.retryable) == ("eingabe", False)
    with pytest.raises(AnalysisError):
        asyncio.run(execute(_kontext(tmp_path, params, None, kind="habitat"), "a-1"))
