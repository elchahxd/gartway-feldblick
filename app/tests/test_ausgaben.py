"""Prüfung auf Befehle, die Geheimnisse ausgeben (`tools/sicherheit/ausgaben.py`)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

WURZEL = Path(__file__).resolve().parents[2]
BEISPIELE = Path(__file__).parent / "daten" / "ausgaben"


def _modul() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ausgaben", WURZEL / "tools" / "sicherheit" / "ausgaben.py"
    )
    assert spec is not None
    assert spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _erwartet(pfad: Path) -> set[int]:
    zeilen = pfad.read_text(encoding="utf-8").splitlines()
    return {n for n, z in enumerate(zeilen, start=1) if z.rstrip().endswith("# befund")}


def test_unsichere_beispieldatei_wird_erkannt() -> None:
    ausgaben = _modul()
    for name in ("unsicher.sh", "unsicher.py"):
        pfad = BEISPIELE / name
        gefunden = {n for n, _ in ausgaben.befunde_in(pfad, pfad.read_text(encoding="utf-8"))}
        assert gefunden == _erwartet(pfad), name


def test_markdown_nur_in_codebloecken() -> None:
    ausgaben = _modul()
    pfad = BEISPIELE / "unsicher.md"
    gefunden = ausgaben.befunde_in(pfad, pfad.read_text(encoding="utf-8"))
    assert [n for n, _ in gefunden] == [6, 15]


def test_aufruf_scheitert_bei_befund(capsys: pytest.CaptureFixture[str]) -> None:
    ausgaben = _modul()
    assert ausgaben.main([str(BEISPIELE / "unsicher.sh")]) == 1
    ausgabe = capsys.readouterr().out
    assert "unsicher.sh:5: compose config ohne --no-interpolate" in ausgabe


def test_repository_ist_sauber() -> None:
    ausgaben = _modul()
    pfade = list(ausgaben.dateien())
    assert any(p.name == "probe.sh" for p in pfade)
    assert not any("daten/ausgaben" in p.as_posix() for p in pfade)
    befunde = [
        (p, n) for p in pfade for n, _ in ausgaben.befunde_in(p, p.read_text(encoding="utf-8"))
    ]
    assert befunde == []
