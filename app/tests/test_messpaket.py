"""Bericht des Messpakets aus abgelegten Läufen, Speicheraufzeichnung und Kaltstarts."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from feldblick.validation import messung


def _lauf(ablauf: str, konfiguration: str, simulator: bool = False) -> messung.Lauf:
    return messung.Lauf(
        id=f"{ablauf}-{konfiguration}",
        ablauf=ablauf,
        pruefsatz="blueten-ewd",
        konfiguration=konfiguration,
        simulator=simulator,
        status="SUCCEEDED",
        hardware={"geraet": "cuda"},
        kennzahlen={
            "laufzeit": {
                "je_geraet": {
                    "cuda": {
                        "auftraege": 60,
                        "median_ms": 812.4,
                        "p90_ms": 1410.0,
                        "durchsatz_je_stunde": 4431.2,
                    }
                },
                "kosten_je_100_eur": 0.0182,
            }
        },
        dauer_s=930.0,
    )


def test_speicher_aus_nvidia_smi(tmp_path: Path) -> None:
    datei = tmp_path / "gpu.csv"
    datei.write_text(
        "2026/12/02 10:00:00.000, 1200, 24564\n"
        "2026/12/02 10:00:01.000, 18320, 24564\n"
        "kaputt\n"
        "2026/12/02 10:00:02.000, n/a, 24564\n",
        encoding="utf-8",
    )
    assert messung.speicher(datei) == {
        "hoechstens_mib": 18320.0,
        "gesamt_mib": 24564.0,
        "proben": 2,
    }
    assert messung.speicher(tmp_path / "fehlt.csv") is None
    assert messung.speicher(None) is None


def test_kaltstart_aus_sitzungen_vor_messungen() -> None:
    start = datetime(2026, 12, 2, 10, tzinfo=UTC)
    sitzungen = [
        (start, start + timedelta(seconds=95)),
        (start, start + timedelta(seconds=121)),
        (start, None),
    ]
    aus_sitzungen = messung.kaltstarts(sitzungen)
    assert aus_sitzungen == {
        "quelle": "gpu-steuerung",
        "anzahl": 2,
        "median_s": 108.0,
        "hoechstens_s": 121.0,
    }
    assert messung.kaltstarts([(start, None)]) is None
    gemessen = messung.kaltstart_messungen([14.2, 9.8, 10.1])
    assert gemessen is not None
    assert (gemessen["quelle"], gemessen["median_s"], gemessen["hoechstens_s"]) == (
        "worker",
        10.1,
        14.2,
    )


def test_bericht_auf_der_gpu_mit_zwei_konfigurationen(tmp_path: Path) -> None:
    laeufe = [_lauf("struktur", "standard@1"), _lauf("struktur", "gpu-struktur-voll@1")]
    daten, text = messung.bericht(
        laeufe,
        simulator=False,
        speicher_gpu={"hoechstens_mib": 18320.0, "gesamt_mib": 24564.0, "proben": 2},
        kaltstart=messung.kaltstart_messungen([12.0]),
        preis_eur_stunde=0.98,
        erstellt="02.12.2026 10:00",
    )
    assert daten["art"] == "Messung auf der GPU"
    assert [z["konfiguration"] for z in daten["laufzeiten"]] == [
        "standard@1",
        "gpu-struktur-voll@1",
    ]
    assert text.startswith("# Messung auf der GPU mit echten Modellen")
    zeile = (
        "| Strukturanalyse | gpu-struktur-voll@1 | cuda | 60 | 812 | 1\u202f410 | "
        "4\u202f431,2 | 0,02 € |"
    )
    assert zeile in text
    assert "Höchstens 18\u202f320 MiB von 24\u202f564 MiB belegt" in text
    assert "bis zur Meldung `worker_bereit`" in text
    assert "Simulator" not in text
    json_pfad, md_pfad = messung.schreiben(tmp_path, daten, text, simulator=False)
    assert json_pfad.name == "messung-gpu.json"
    assert json.loads(json_pfad.read_text(encoding="utf-8"))["simulator"] is False
    assert md_pfad.read_text(encoding="utf-8") == text


def test_simulator_lauf_steht_ueberall(tmp_path: Path) -> None:
    daten, text = messung.bericht(
        [_lauf("struktur", "standard@1", simulator=True)],
        simulator=True,
        speicher_gpu=None,
        kaltstart=None,
        preis_eur_stunde=None,
        erstellt="02.12.2026 10:00",
    )
    assert daten["simulator"] is True
    assert daten["art"] == "Simulator-Lauf"
    assert text.startswith("# Messpaket, Simulator-Lauf ohne GPU")
    assert "Keine Zahl darin beschreibt ein Modell oder eine GPU." in text
    assert "(Simulator)" in text
    assert "Speicher der GPU nicht gemessen" in text
    assert "Kaltstart nicht gemessen" in text
    assert "Ohne eingetragenen Stundenpreis" in text
    json_pfad, md_pfad = messung.schreiben(tmp_path, daten, text, simulator=True)
    assert (json_pfad.name, md_pfad.name) == (
        "messung-gpu-simulator.json",
        "messung-gpu-simulator.md",
    )
