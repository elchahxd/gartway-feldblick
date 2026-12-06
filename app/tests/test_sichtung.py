"""Übernahme der Sichtung der Aufnahmearten aus dem Sichtungsbogen."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from feldblick.cli import app as cli
from feldblick.validation import manifest as manifest_module
from feldblick.validation import sichtung

WURZEL = Path(__file__).resolve().parents[2]
MANIFEST = WURZEL / "daten" / "pruefsaetze" / "aufnahmearten" / "manifest.json"


@pytest.fixture
def ablage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Kopie des Manifests in einem eigenen Arbeitsverzeichnis."""
    ziel = tmp_path / "daten" / "pruefsaetze" / "aufnahmearten"
    ziel.mkdir(parents=True)
    shutil.copy(MANIFEST, ziel / "manifest.json")
    (tmp_path / "docs" / "validierung" / "pruefsaetze").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    return ziel / "manifest.json"


def _eintraege() -> list[manifest_module.Entry]:
    return manifest_module.read(MANIFEST).entries


def _csv(zeilen: list[str]) -> str:
    # Wie der Bogen, mit BOM und Zeilenende CRLF.
    return "﻿" + "\r\n".join(["id,aufnahmeart,vorher,teil,bemerkung", *zeilen]) + "\r\n"


def test_ungueltige_zeilen_werden_gemeldet() -> None:
    a, b = _eintraege()[:2]
    text = _csv(
        [
            f"{a.id},TOPDOWN,{a.labels['klasse']},kalibrierung,",
            "gibt-es-nicht,CLOSEUP,,,",
            f"{b.id},Unterwasser,,,",
            f"{a.id},AERIAL,,,doppelt",
            ",CLOSEUP,,,",
            f"{b.id},luftbild,,,Kleinschreibung",
        ]
    )
    gelesen = sichtung.read_csv(text, {e.id for e in _eintraege()})
    assert gelesen.changes == {
        a.id: sichtung.Change("TOPDOWN"),
        b.id: sichtung.Change("AERIAL", "Kleinschreibung"),
    }
    assert [p.split(":")[0] for p in gelesen.problems] == [
        "Zeile 3",
        "Zeile 4",
        "Zeile 5",
        "Zeile 6",
    ]
    assert "gehört nicht zum Prüfsatz" in gelesen.problems[0]
    assert "Unterwasser" in gelesen.problems[1]
    assert "schon in Zeile 2" in gelesen.problems[2]
    assert "Kennung fehlt" in gelesen.problems[3]


def test_fehlende_spalten() -> None:
    gelesen = sichtung.read_csv("id,label\nx,CLOSEUP\n", {"x"})
    assert gelesen.changes == {}
    assert gelesen.problems == ["Spalten fehlen: aufnahmeart."]


def test_sichtung_setzt_labels_und_herkunft() -> None:
    manifest = manifest_module.read(MANIFEST)
    a, b = manifest.entries[:2]
    neu = "CLOSEUP" if a.labels["klasse"] != "CLOSEUP" else "TOPDOWN"
    wann = datetime(2026, 12, 8, 9, 30, tzinfo=UTC)
    ergebnis = sichtung.apply(
        manifest,
        {
            a.id: sichtung.Change(neu, "Blüte füllt das Bild"),
            b.id: sichtung.Change(b.labels["klasse"]),
        },
        "Erika Muster",
        wann,
    )
    eintraege = {e.id: e for e in ergebnis.manifest.entries}
    assert eintraege[a.id].labels | {} == a.labels | {
        "klasse": neu,
        "klasse_vor_sichtung": a.labels["klasse"],
        "vorlaeufig": False,
        "status": "gesichtet",
        "herkunft": "Sichtung Erika Muster",
        "gesichtet_am": "2026-12-08",
        "bemerkung": "Blüte füllt das Bild",
    }
    assert "klasse_vor_sichtung" not in eintraege[b.id].labels
    assert eintraege[b.id].labels["status"] == "gesichtet"
    andere = manifest.entries[2]
    assert eintraege[andere.id].labels == andere.labels
    assert (ergebnis.sighted, ergebnis.changed, ergebnis.open) == (2, 1, len(manifest.entries) - 2)
    assert ergebnis.manifest.built_at == wann
    assert ergebnis.manifest.counts["sichtung"]["vorige_fassung"] == "20261201"
    assert sum(ergebnis.manifest.counts["je_klasse"].values()) == len(manifest.entries)


def test_befehl_bricht_bei_ungueltigen_zeilen_ab(ablage: Path, tmp_path: Path) -> None:
    a = _eintraege()[0]
    vorher = ablage.read_bytes()
    datei = tmp_path / "sichtung.csv"
    datei.write_text(_csv([f"{a.id},AERIAL,,,", "fremd,CLOSEUP,,,"]), encoding="utf-8")
    antwort = CliRunner().invoke(
        cli, ["pruefsatz", "labels-uebernehmen", str(datei), "--durch", "Erika Muster", "--no-lauf"]
    )
    assert antwort.exit_code == 1
    assert "Zeile 3" in antwort.output
    assert "nichts übernommen" in antwort.output
    assert ablage.read_bytes() == vorher


def test_befehl_uebernimmt_die_gueltigen_auf_wunsch(ablage: Path, tmp_path: Path) -> None:
    a = _eintraege()[0]
    datei = tmp_path / "sichtung.csv"
    datei.write_text(_csv([f"{a.id},Nahaufnahme,,,", "fremd,CLOSEUP,,,"]), encoding="utf-8")
    antwort = CliRunner().invoke(
        cli,
        [
            "pruefsaetze",
            "labels-uebernehmen",
            str(datei),
            "--durch",
            "Erika Muster",
            "--datum",
            "2026-12-08",
            "--ungueltige-auslassen",
            "--no-lauf",
        ],
    )
    assert antwort.exit_code == 0, antwort.output
    assert "1 Label gesichtet" in antwort.output
    neu = manifest_module.read(ablage)
    eintrag = next(e for e in neu.entries if e.id == a.id)
    assert eintrag.labels["klasse"] == "CLOSEUP"
    assert eintrag.labels["herkunft"] == "Sichtung Erika Muster"
    assert neu.built_at.strftime("%Y%m%d") == "20261208"
    blatt = (tmp_path / "docs" / "validierung" / "pruefsaetze" / "aufnahmearten.md").read_text(
        encoding="utf-8"
    )
    assert (
        "Am 08.12.2026 wurde 1 Label gesichtet (Sichtung Erika Muster), davon 1 geändert." in blatt
    )
