"""Fortschrittszeilen für lange Schritte wie die Textmerkmale einer Kandidatenliste."""

from __future__ import annotations

import logging

import pytest

from feldblick_analyse.fortschritt import Fortschritt


class Uhr:
    def __init__(self) -> None:
        self.jetzt = 100.0

    def __call__(self) -> float:
        return self.jetzt


def test_kurze_schritte_bleiben_stumm(caplog: pytest.LogCaptureFixture) -> None:
    uhr = Uhr()
    fortschritt = Fortschritt("textmerkmale", "bioclip-2", 300, uhr=uhr)
    with caplog.at_level(logging.INFO, logger="feldblick.analyse"):
        for fertig in (100, 200, 300):
            uhr.jetzt += 1
            fortschritt.weiter(fertig)
    assert caplog.messages == []


def test_lange_schritte_melden_takt_und_ende(caplog: pytest.LogCaptureFixture) -> None:
    uhr = Uhr()
    fortschritt = Fortschritt("textmerkmale", "bioclip-2", 3942, takt=30, uhr=uhr)
    with caplog.at_level(logging.INFO, logger="feldblick.analyse"):
        for fertig in range(256, 4097, 256):
            uhr.jetzt += 12
            fortschritt.weiter(fertig)
    assert caplog.messages[0] == ("textmerkmale modell=bioclip-2 fertig=768 von=3942 sekunden=36")
    assert caplog.messages[-1].startswith("textmerkmale modell=bioclip-2 fertig=3942 von=3942")
    assert len(caplog.messages) == 6
