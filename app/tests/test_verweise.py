"""Prüfung der internen Verweise in der Dokumentation (`tools/dokumente/verweise.py`)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

WURZEL = Path(__file__).resolve().parents[2]


def _modul() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "verweise", WURZEL / "tools" / "dokumente" / "verweise.py"
    )
    assert spec is not None
    assert spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_anker_nach_der_regel_von_github() -> None:
    verweise = _modul()
    assert verweise.anker_aus("Speicher und Laufzeit") == "speicher-und-laufzeit"
    assert verweise.anker_aus("Schritt 3, Einstellungen") == "schritt-3-einstellungen"
    assert verweise.anker_aus("Prüfung mit `make check`") == "prüfung-mit-make-check"


def test_findet_verweise_ins_leere() -> None:
    verweise = _modul()
    assert verweise.pruefe_link("docs/installation.md", "betriebshandbuch.md") is None
    assert verweise.pruefe_link("docs/installation.md", "https://example.org/x") is None
    assert "zeigt auf nichts" in verweise.pruefe_link("docs/installation.md", "gibtsnicht.md")
    assert "Anker" in verweise.pruefe_link("docs/installation.md", "betriebshandbuch.md#gibtsnicht")
    assert "aus dem Repository" in verweise.pruefe_link("docs/installation.md", "../../x.md")
    assert verweise.pfad_in_code("docs/gibtsnicht.md") == "docs/gibtsnicht.md"
    assert verweise.pfad_in_code("sicherungen/<Datum>") is None
    assert verweise.pfad_in_code("app/tests/test_version.py::test_x") == "app/tests/test_version.py"


def test_dokumentation_ohne_verweise_ins_leere() -> None:
    assert _modul().main() == 0


@pytest.mark.skipif(not (WURZEL / ".git").exists(), reason="braucht einen Klon mit git")
def test_ohne_git_dieselben_dokumente() -> None:
    verweise = _modul()

    def markdown(pfade: list[str]) -> set[str]:
        return {p for p in pfade if p.endswith(".md") and not verweise.ausgenommen(p)}

    assert markdown(verweise.im_dateisystem()) == markdown(verweise.versioniert())
