"""Jede Umsetzung gegen ein winziges Ersatzmodell, ohne Download."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest
import torch
from PIL import Image

from feldblick_analyse.interfaces import (
    CrownDetector,
    DenseEncoder,
    ExampleDetector,
    ObjectDetector,
    TaxonScorer,
    ZeroShotClassifier,
)
from feldblick_analyse.runtime import Runtime

RT = Runtime()


def bild(breite: int = 96, hoehe: int = 64, saat: int = 0) -> Image.Image:
    rng = np.random.default_rng(saat)
    return Image.fromarray(rng.integers(0, 255, (hoehe, breite, 3), dtype=np.uint8), "RGB")


def ids(texte: Sequence[str], laenge: int, vokabular: int = 100) -> torch.Tensor:
    return torch.tensor(
        [[(sum(map(ord, t)) + i) % (vokabular - 1) + 1 for i in range(laenge)] for t in texte]
    )


@pytest.fixture(autouse=True)
def startwert() -> None:
    torch.manual_seed(0)


def test_siglip_zuordnung() -> None:
    from transformers import SiglipConfig, SiglipModel

    from feldblick_analyse.models.siglip import SiglipClassifier

    klein = dict(hidden_size=16, intermediate_size=32, num_hidden_layers=1, num_attention_heads=2)
    config = SiglipConfig(
        text_config=dict(vocab_size=100, max_position_embeddings=64, **klein),
        vision_config=dict(image_size=32, patch_size=16, **klein),
    )
    modell: ZeroShotClassifier = SiglipClassifier(
        SiglipModel(config),
        lambda texte: {"input_ids": ids(texte, 64)},
        image_size=32,
        mean=(0.5, 0.5, 0.5),
        std=(0.5, 0.5, 0.5),
        runtime=RT,
        name="siglip-klein",
        revision="0",
    )
    klassen = {"Wiese": ["eine Wiese", "Gras"], "Wald": ["ein Wald"], "Acker": ["ein Acker"]}
    erste = modell.classify(bild(), klassen)
    assert list(erste) == ["Wiese", "Wald", "Acker"]
    assert sum(erste.values()) == pytest.approx(1)
    assert modell.classify(bild(), klassen) == erste
    assert modell.classify(bild(saat=1), klassen) != erste


def _openclip_klein() -> object:
    import open_clip

    return open_clip.CLIP(
        embed_dim=16,
        vision_cfg={"image_size": 32, "layers": 1, "width": 32, "patch_size": 16, "head_width": 16},
        text_cfg={"context_length": 77, "vocab_size": 49408, "width": 32, "heads": 2, "layers": 1},
    )


def test_openclip_merkmale_und_laden(tmp_path: Path) -> None:
    from safetensors.torch import save_file

    from feldblick_analyse.models.bioclip import OpenClipScorer

    modell = _openclip_klein()
    save_file(
        {k: v.contiguous() for k, v in modell.state_dict().items()},  # type: ignore[attr-defined]
        tmp_path / "open_clip_model.safetensors",
    )
    (tmp_path / "open_clip_config.json").write_text(
        json.dumps(
            {
                "model_cfg": {
                    "embed_dim": 16,
                    "vision_cfg": {
                        "image_size": 32,
                        "layers": 1,
                        "width": 32,
                        "patch_size": 16,
                        "head_width": 16,
                    },
                    "text_cfg": {
                        "context_length": 77,
                        "vocab_size": 49408,
                        "width": 32,
                        "heads": 2,
                        "layers": 1,
                    },
                },
                "preprocess_cfg": {"interpolation": "bicubic"},
            }
        )
    )
    eng = Runtime(batch_sizes={"text": 1, "image": 1})
    scorer: TaxonScorer = OpenClipScorer.from_dir(tmp_path, eng, "bioclip-klein", "0")
    texte = scorer.text_features(["a photo of Bellis perennis", "a photo of Poa annua", "x"])
    bilder = scorer.image_features([bild(), bild(40, 80, 1)])
    assert texte.shape == (3, 16)
    assert bilder.shape == (2, 16)
    assert np.linalg.norm(texte, axis=1) == pytest.approx(np.ones(3), abs=1e-5)
    assert scorer.logit_scale > 1
    assert np.array_equal(scorer.image_features([bild()]), bilder[:1])


@pytest.mark.parametrize("art", ["dinov2", "dinov3"])
def test_dichte_merkmale(tmp_path: Path, art: str) -> None:
    from transformers import AutoModel, Dinov2Config, DINOv3ViTConfig

    from feldblick_analyse.models.dino import DinoEncoder

    klein = dict(
        hidden_size=32,
        intermediate_size=64,
        num_hidden_layers=1,
        num_attention_heads=2,
        patch_size=8,
        image_size=32,
    )
    config = (
        Dinov2Config(**klein)
        if art == "dinov2"
        else DINOv3ViTConfig(num_register_tokens=4, **klein)
    )
    AutoModel.from_config(config).save_pretrained(tmp_path)
    (tmp_path / "preprocessor_config.json").write_text(
        json.dumps({"image_mean": [0.485, 0.456, 0.406], "image_std": [0.229, 0.224, 0.225]})
    )
    encoder: DenseEncoder = DinoEncoder.from_dir(tmp_path, RT, art, "0")
    merkmale = encoder.encode([bild(64, 48), bild(64, 48, 1)])
    assert merkmale.shape == (2, 6, 8, 32)
    assert merkmale.dtype == np.float16
    assert np.array_equal(encoder.encode([bild(64, 48)]), merkmale[:1])
    with pytest.raises(ValueError, match="Vielfache"):
        encoder.encode([bild(60, 48)])
    with pytest.raises(ValueError, match="gleich große"):
        encoder.encode([bild(64, 48), bild(64, 56)])


def test_owlv2_erkennung() -> None:
    from transformers import Owlv2Config, Owlv2ForObjectDetection

    from feldblick_analyse.models.owl import Owlv2Detector

    klein = dict(hidden_size=16, intermediate_size=32, num_hidden_layers=1, num_attention_heads=2)
    config = Owlv2Config(
        text_config=dict(vocab_size=100, max_position_embeddings=16, **klein),
        vision_config=dict(image_size=64, patch_size=16, **klein),
        projection_dim=16,
    )
    detektor: ObjectDetector = Owlv2Detector(
        Owlv2ForObjectDetection(config),
        lambda texte: {
            "input_ids": ids(texte, 16),
            "attention_mask": torch.ones(len(texte), 16, dtype=torch.long),
        },
        mean=(0.48, 0.46, 0.41),
        std=(0.27, 0.26, 0.28),
        runtime=RT,
        name="owlv2-klein",
        revision="0",
    )
    breit = bild(120, 60)
    alle = detektor.detect(breit, ["Blüte gelb", "Blüte weiß"], threshold=0.0)
    assert len(alle) <= (64 // 16) ** 2
    assert alle
    for erkennung in alle:
        x0, y0, x1, y1 = erkennung.box
        assert 0 <= x0 < x1 <= 120
        assert 0 <= y0 < y1 <= 60
        assert erkennung.label in {"Blüte gelb", "Blüte weiß"}
    assert detektor.detect(breit, ["Blüte"], threshold=1.01) == []
    assert detektor.detect(breit, [], threshold=0.0) == []


def test_owlv2_erkennung_nach_beispielen() -> None:
    from transformers import Owlv2Config, Owlv2ForObjectDetection

    from feldblick_analyse.models.owl import Owlv2Detector

    klein = dict(hidden_size=16, intermediate_size=32, num_hidden_layers=1, num_attention_heads=2)
    config = Owlv2Config(
        text_config=dict(vocab_size=100, max_position_embeddings=16, **klein),
        vision_config=dict(image_size=64, patch_size=16, **klein),
        projection_dim=16,
    )
    detektor: ExampleDetector = Owlv2Detector(
        Owlv2ForObjectDetection(config),
        lambda texte: {"input_ids": ids(texte, 16)},
        mean=(0.48, 0.46, 0.41),
        std=(0.27, 0.26, 0.28),
        runtime=RT,
        name="owlv2-klein",
        revision="0",
    )
    vorlage = bild(120, 60)
    abfragen = detektor.embed_examples(vorlage, [(10, 10, 40, 40), (60, 5, 100, 55)])
    assert abfragen.shape == (2, 16)
    assert np.isfinite(abfragen).all()
    assert np.array_equal(detektor.embed_examples(vorlage, [(10, 10, 40, 40)]), abfragen[:1])
    funde = detektor.detect_examples(bild(80, 120), abfragen, threshold=0.0)
    assert 0 < len(funde) <= (64 // 16) ** 2
    for fund in funde:
        x0, y0, x1, y1 = fund.box
        assert 0 <= x0 < x1 <= 80
        assert 0 <= y0 < y1 <= 120
        assert fund.label == "beispiel"
    assert detektor.detect_examples(bild(80, 120), abfragen, threshold=1.01) == []
    assert detektor.detect_examples(bild(80, 120), abfragen[:0], threshold=0.0) == []


def test_kronen_retinanet(tmp_path: Path) -> None:
    from safetensors.torch import save_file

    from feldblick_analyse.models import deepforest

    modell = deepforest.build(min_size=64, max_size=64)
    save_file(
        {"model." + k: v.contiguous() for k, v in modell.state_dict().items()},
        tmp_path / "model.safetensors",
    )
    geladen = deepforest.RetinaNetCrownDetector.from_dir(tmp_path, RT, "deepforest-klein", "0")
    geladen.model.transform.min_size = (64,)
    geladen.model.transform.max_size = 64
    geladen.model.score_thresh = 0.0
    detektor: CrownDetector = geladen
    kronen = detektor.detect(bild(64, 64))
    assert kronen
    assert all(k.label == "Krone" for k in kronen)
    assert all(0 <= k.box[0] < k.box[2] <= 64 for k in kronen)
    assert [k.score for k in detektor.detect(bild(64, 64))] == [k.score for k in kronen]


def test_grounding_dino(tmp_path: Path) -> None:
    from transformers import (
        BertConfig,
        BertTokenizer,
        GroundingDinoConfig,
        GroundingDinoForObjectDetection,
        GroundingDinoImageProcessor,
        GroundingDinoProcessor,
        SwinConfig,
    )

    from feldblick_analyse.models.grounding import GroundingDinoDetector

    woerter = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", ".", "blute", "gelb", "kafer"]
    (tmp_path / "vocab.txt").write_text("\n".join(woerter) + "\n")
    tokenizer = BertTokenizer(str(tmp_path / "vocab.txt"))
    prozessor = GroundingDinoProcessor(
        image_processor=GroundingDinoImageProcessor(
            size={"shortest_edge": 128, "longest_edge": 128}
        ),
        tokenizer=tokenizer,
    )
    config = GroundingDinoConfig(
        backbone_config=SwinConfig(
            image_size=128,
            embed_dim=16,
            depths=[1, 1, 1, 1],
            num_heads=[1, 1, 1, 1],
            window_size=4,
            out_features=["stage2", "stage3", "stage4"],
        ),
        text_config=BertConfig(
            vocab_size=len(woerter),
            hidden_size=16,
            num_hidden_layers=1,
            num_attention_heads=2,
            intermediate_size=32,
        ),
        d_model=32,
        encoder_layers=1,
        decoder_layers=2,
        encoder_attention_heads=2,
        decoder_attention_heads=2,
        encoder_ffn_dim=64,
        decoder_ffn_dim=64,
        num_queries=12,
        num_feature_levels=4,
        encoder_n_points=2,
        decoder_n_points=2,
        max_text_len=16,
    )
    detektor: ObjectDetector = GroundingDinoDetector(
        GroundingDinoForObjectDetection(config),
        prozessor,
        runtime=RT,
        name="grounding-klein",
        revision="0",
    )
    erkennungen = detektor.detect(bild(80, 64), ["Blute gelb", "Kafer"], threshold=0.0)
    assert len(erkennungen) <= 12
    for erkennung in erkennungen:
        assert 0 <= erkennung.box[0] < erkennung.box[2] <= 80
    assert detektor.detect(bild(80, 64), ["Kafer"], threshold=1.01) == []
