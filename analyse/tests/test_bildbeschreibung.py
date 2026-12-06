"""Bildbeschreibung mit einem Ersatz für das Bild-Sprach-Modell."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import cast

import pytest
from PIL import Image

from feldblick_analyse.analyses.description import MAX_TEXT, image_description, trimmed
from feldblick_analyse.kinds import Context, usable
from feldblick_analyse.models.vlm import MAX_SIDE, PROMPT_VERSION, shrink
from feldblick_analyse.registry import ModelStore
from feldblick_protokoll.loop import AnalysisError, JobControl

from .test_analysearten import Ablage, _auftrag

VLM = "qwen3-vl-2b-instruct"


class Beschreiber:
    """Antwortet je Sprache mit einem festen Text und merkt sich die Bildgrößen."""

    def __init__(self, texte: dict[str, str]) -> None:
        self.texte = texte
        self.sprachen: list[str] = []

    def describe(self, image: Image.Image, language: str) -> str:
        self.sprachen.append(language)
        return self.texte[language]


def _kontext(tmp_path: Path, modell: Beschreiber, bild: Path | None) -> Context:
    return Context(
        job=_auftrag({}, kind="image_description"),
        inputs={"bild": bild} if bild else {},
        control=JobControl(),
        store=cast(ModelStore, Ablage({VLM: modell})),
        model=VLM,
        workdir=tmp_path,
    )


def _wiese(tmp_path: Path) -> Path:
    pfad = tmp_path / "wiese.jpg"
    Image.new("RGB", (64, 48), (70, 130, 60)).save(pfad)
    return pfad


def test_bildbeschreibung_nur_mit_dem_bild_sprach_modell() -> None:
    assert usable([VLM]).get("image_description") == VLM
    assert "image_description" not in usable(["bioclip-2"])


def test_bildbeschreibung_deutsch_und_englisch(tmp_path: Path) -> None:
    modell = Beschreiber(
        {"de": "Eine  Wiese mit\nGräsern und gelben Blüten.", "en": "A meadow with grasses."}
    )
    payload, dateien = asyncio.run(image_description(_kontext(tmp_path, modell, _wiese(tmp_path))))
    assert modell.sprachen == ["de", "en"]
    assert payload.de == "Eine Wiese mit Gräsern und gelben Blüten."
    assert payload.en == "A meadow with grasses."
    assert payload.prompt_version == PROMPT_VERSION
    assert dateien == {}


def test_lange_beschreibung_endet_am_satz() -> None:
    satz = "Die Fläche zeigt dichte Gräser mit einzelnen Kräutern. "
    text = trimmed(satz * 40)
    assert len(text) <= MAX_TEXT
    assert text.endswith("Kräutern.")


def test_bildbeschreibung_ohne_bild_oder_text(tmp_path: Path) -> None:
    modell = Beschreiber({"de": "   ", "en": "A meadow."})
    with pytest.raises(AnalysisError):
        asyncio.run(image_description(_kontext(tmp_path, modell, None)))
    with pytest.raises(AnalysisError, match="keine Beschreibung"):
        asyncio.run(image_description(_kontext(tmp_path, modell, _wiese(tmp_path))))


def test_foto_wird_fuer_das_modell_verkleinert() -> None:
    klein = shrink(Image.new("RGB", (4000, 3000)))
    assert max(klein.size) == MAX_SIDE
    assert klein.size[0] / klein.size[1] == pytest.approx(4 / 3, rel=0.01)
