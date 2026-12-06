"""Regeldatei der Analysewege gegen ihr Schema."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

from feldblick.analysis import pathways
from feldblick.config import load_or_exit, override_settings
from feldblick_protokoll import HABITATS

from .hilfen import BASIS

DATEI = Path(__file__).resolve().parents[2] / "config" / "analysewege.yaml"
SCHEMA = DATEI.with_name("analysewege.schema.json")


def _roh() -> dict[str, Any]:
    daten = yaml.safe_load(DATEI.read_text(encoding="utf-8"))
    assert isinstance(daten, dict)
    return daten


def _schreiben(tmp_path: Path, daten: Any) -> Path:
    pfad = tmp_path / "analysewege.yaml"
    pfad.write_text(yaml.safe_dump(daten, allow_unicode=True), encoding="utf-8")
    return pfad


def test_mitgelieferte_datei_ist_gueltig_und_schema_aktuell() -> None:
    regeln = pathways.load(DATEI)
    assert set(regeln.pathways) == set(pathways.CAPTURE_CLASSES)
    assert regeln.pathways["CLOSEUP"] == ["species", "habitat_context"]
    assert all("habitat_context" in namen for namen in regeln.pathways.values())
    assert set(regeln.habitat.prompts) == set(HABITATS)
    for texte in regeln.habitat.prompts.values():
        assert len(texte) >= 4, "Je Lebensraumtyp Beschreibungen in Deutsch und Englisch"
    assert regeln.analyses["structure_plot"].then == ["composition"]
    for texte in regeln.capture_kind.prompts.values():
        assert len(texte) >= 4, "Je Klasse Beschreibungen in Deutsch und Englisch"
    assert SCHEMA.read_text(encoding="utf-8") == pathways.json_schema(), (
        "Schema veraltet, mit make schemata neu erzeugen"
    )


def _ohne_klasse(d: dict[str, Any]) -> None:
    del d["pathways"]["AERIAL"]


def _unbekannte_analyse(d: dict[str, Any]) -> None:
    d["pathways"]["CLOSEUP"] = ["gibt_es_nicht"]


def _kreis(d: dict[str, Any]) -> None:
    d["analyses"]["composition"]["then"] = ["structure_plot"]


def _falsche_art(d: dict[str, Any]) -> None:
    d["analyses"]["species"]["kind"] = "zauberei"


def _falsche_app_aufgabe(d: dict[str, Any]) -> None:
    d["analyses"]["habitat_context"]["kind"] = "species"


def _reservierter_parameter(d: dict[str, Any]) -> None:
    d["analyses"]["crowns"]["params"] = {"generation": 3}


def _zu_wenig_beschreibungen(d: dict[str, Any]) -> None:
    d["capture_kind"]["prompts"]["TOPDOWN"] = ["nur eine"]


def _unbekannter_schluessel(d: dict[str, Any]) -> None:
    d["capture_kind"]["modell"] = "irgendwas"


def _leere_bedingung(d: dict[str, Any]) -> None:
    d["capture_kind"]["hints"][0]["when"] = {}


def _doppelte_hinweise(d: dict[str, Any]) -> None:
    d["capture_kind"]["hints"].append(copy.deepcopy(d["capture_kind"]["hints"][0]))


def _falsche_version(d: dict[str, Any]) -> None:
    d["version"] = 2


@pytest.mark.parametrize(
    ("aenderung", "erwartet"),
    [
        (_ohne_klasse, "Analysewege fehlen für AERIAL"),
        (_unbekannte_analyse, "unbekannte Analyse 'gibt_es_nicht'"),
        (_kreis, "Folgeanalysen bilden einen Kreis"),
        (_falsche_art, "Unbekannte Analyseart 'zauberei'"),
        (_falsche_app_aufgabe, "Unbekannte Aufgabe 'species' für die Warteschlange APP"),
        (_reservierter_parameter, "Reservierte Parameter: generation"),
        (_zu_wenig_beschreibungen, "TOPDOWN braucht zwischen 2 und 20 Beschreibungen"),
        (_unbekannter_schluessel, "capture_kind.modell"),
        (_leere_bedingung, "mindestens eine Angabe"),
        (_doppelte_hinweise, "nicht eindeutig"),
        (_falsche_version, "version"),
    ],
)
def test_ungueltige_regeln_werden_benannt(tmp_path: Path, aenderung: Any, erwartet: str) -> None:
    daten = _roh()
    aenderung(daten)
    with pytest.raises(pathways.PathwaysError) as fehler:
        pathways.load(_schreiben(tmp_path, daten))
    assert any(erwartet in meldung for meldung in fehler.value.messages), fehler.value.messages


def test_kein_yaml_und_keine_zuordnung(tmp_path: Path) -> None:
    kaputt = tmp_path / "kaputt.yaml"
    kaputt.write_text("version: 1\ncapture_kind: [\n", encoding="utf-8")
    with pytest.raises(pathways.PathwaysError) as fehler:
        pathways.load(kaputt)
    assert "kein gültiges YAML in Zeile" in fehler.value.messages[0]
    with pytest.raises(pathways.PathwaysError):
        pathways.load(_schreiben(tmp_path, ["liste"]))
    with pytest.raises(pathways.PathwaysError) as fehler:
        pathways.load(tmp_path / "fehlt.yaml")
    assert fehler.value.messages == ["Die Datei ist nicht lesbar"]


def test_ungueltige_regeldatei_verhindert_den_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    daten = _roh()
    _unbekannte_analyse(daten)
    pfad = _schreiben(tmp_path, daten)
    for name, wert in BASIS.items():
        monkeypatch.setenv(name, wert)
    monkeypatch.setenv("ANALYSIS_PATHWAYS_FILE", str(pfad))
    override_settings(None)
    try:
        with pytest.raises(SystemExit) as info:
            load_or_exit()
        assert info.value.code == 2
        fehler = capsys.readouterr().err
        assert f"Die Regeldatei {pfad} ist ungültig." in fehler
        assert "unbekannte Analyse 'gibt_es_nicht'" in fehler

        monkeypatch.setenv("ANALYSIS_PATHWAYS_FILE", str(DATEI))
        override_settings(None)
        assert load_or_exit().analysis_pathways_file == DATEI
    finally:
        override_settings(None)


def test_tabelle_der_analysewege_in_der_architektur() -> None:
    """Die Tabelle in docs/architektur.md nennt dieselben Analysen wie die Regeldatei."""
    klassen = {
        "CLOSEUP": "Nahaufnahme",
        "TOPDOWN": "Draufsicht",
        "OBLIQUE": "Schrägaufnahme",
        "LANDSCAPE": "Landschaft",
        "AERIAL": "Luftbild",
    }
    namen = {
        "species": "Artbestimmung",
        "habitat_context": "Lebensraumkontext",
        "structure_plot": "Strukturanalyse mit folgender Zusammensetzung",
        "structure_aerial": "Strukturanalyse",
        "flower_count": "Blütenzählung",
        "habitat": "Lebensraumvorschlag aus dem Foto",
        "crowns": "Kronenerkennung",
    }
    wege = yaml.safe_load(DATEI.read_text(encoding="utf-8"))["pathways"]
    erwartet = {klassen[k]: [namen[a] for a in v] for k, v in wege.items()}
    text = (DATEI.parents[1] / "docs" / "architektur.md").read_text(encoding="utf-8")
    tabelle = text.split("| Aufnahmeart | Analysen |", 1)[1].split("\n\n", 1)[0]
    zeilen = [z.strip("| ").split(" | ") for z in tabelle.splitlines()[2:]]
    assert {z[0]: z[1].split(", ") for z in zeilen} == erwartet
