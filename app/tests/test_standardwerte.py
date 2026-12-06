"""Standardwerte des Betriebs stimmen in Vorlagen, Konfiguration und Dokumentation überein.

Die Werte gehen auf die Entscheidungen E-284 bis E-287 zurück. Wer einen Wert ändert, ändert
ihn hier und an allen genannten Stellen zugleich.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from feldblick.config import Settings
from feldblick.instance import InstanceSettings
from feldblick.server.routes.operations_models import STANDARD_USE

WURZEL = Path(__file__).resolve().parents[2]

BUDGET = 30
LEERLAUF = 10
SPRACHMODELL = "qwen3-4b-instruct-2507"
MODELL_GPU = "bioclip-2.5-vith14"
MODELL_CPU = "bioclip-2"


def _env(pfad: str) -> dict[str, str]:
    werte: dict[str, str] = {}
    for zeile in (WURZEL / pfad).read_text(encoding="utf-8").splitlines():
        if zeile and not zeile.startswith("#") and "=" in zeile:
            name, _, wert = zeile.partition("=")
            werte[name.strip()] = wert.strip()
    return werte


def _text(pfad: str) -> str:
    return (WURZEL / pfad).read_text(encoding="utf-8")


def _tabellenwert(dokument: str, variable: str) -> str:
    treffer = re.search(rf"^\| `{variable}` \| `?([^`|]*?)`? \|", dokument, re.MULTILINE)
    assert treffer, f"{variable} fehlt in der Tabelle"
    return treffer.group(1)


def test_konfiguration_der_anwendung() -> None:
    felder = Settings.model_fields
    assert felder["gpu_budget_eur_month"].default == BUDGET
    assert felder["gpu_idle_minutes"].default == LEERLAUF
    # Ohne eigenen Wert der Instanz gilt das Budget der Konfiguration.
    assert InstanceSettings().gpu_budget_eur_month is None
    beispiel = yaml.safe_load(_text("config/instanz.example.yaml"))
    assert beispiel["gpu_budget_eur_month"] is None
    assert f"Standard {BUDGET}" in _text("config/instanz.example.yaml")


def test_env_vorlage() -> None:
    env = _env(".env.example")
    assert env["GPU_BUDGET_EUR_MONTH"] == str(BUDGET)
    assert env["GPU_IDLE_MINUTES"] == str(LEERLAUF)
    assert env["LLM_MODEL"] == SPRACHMODELL
    assert env["ANALYSE_BEVORZUGT"] == ""
    assert env["ANALYSE_BEVORZUGT_GPU"] == MODELL_GPU


def test_compose_dateien() -> None:
    assert f"${{LLM_MODEL:-{SPRACHMODELL}}}" in _text("compose.yml")
    assert f"LLM_MODEL: {SPRACHMODELL}" in _text("compose.demo.yml")
    gcp = _text("deploy/gcp/compose.gcp.yml")
    assert f"${{GPU_IDLE_MINUTES:-{LEERLAUF}}}" in gcp
    assert f"${{GPU_BUDGET_EUR_MONTH:-{BUDGET}}}" in gcp
    gpu = yaml.safe_load(_text("deploy/eigener-server/compose.gpu.yml"))
    standard = f"${{ANALYSE_BEVORZUGT_GPU:-{MODELL_GPU}}}"
    assert gpu["services"]["analyse-gpu"]["environment"]["ANALYSE_BEVORZUGT"] == standard
    # Der Dienst modelle lädt das bevorzugte Modell mit, sonst fiele der Worker zurück.
    assert gpu["services"]["modelle"]["environment"]["MODELLE_AUSWAHL"] == standard


def test_vorlage_fuer_google_cloud() -> None:
    env = _env("deploy/gcp/einstellungen.beispiel.env")
    assert env["BUDGET_EUR"] == str(BUDGET)
    assert env["LEERLAUF_MINUTEN"] == str(LEERLAUF)
    assert env["ANALYSE_BEVORZUGT_GPU"] == MODELL_GPU
    assert f"${{ANALYSE_BEVORZUGT_GPU:-{MODELL_GPU}}}" in _text("deploy/gcp/5-gpu-instanz.sh")
    start = _text("deploy/gcp/gpu-start.sh")
    assert "ANALYSE_BEVORZUGT=$(meta feldblick-bevorzugt)" in start
    assert 'MODELLE_AUSWAHL="$(meta feldblick-bevorzugt)"' in start


def test_betriebsseite_nennt_den_einsatz() -> None:
    assert STANDARD_USE == {MODELL_CPU: "cpu", MODELL_GPU: "gpu"}
    sperre = _text("deploy/modelle.lock")
    for modell in STANDARD_USE:
        assert f"\n{modell}\t" in sperre


def test_dokumentation() -> None:
    handbuch = _text("docs/betriebshandbuch.md")
    assert _tabellenwert(handbuch, "GPU_BUDGET_EUR_MONTH") == str(BUDGET)
    assert _tabellenwert(handbuch, "GPU_IDLE_MINUTES") == str(LEERLAUF)
    assert _tabellenwert(handbuch, "LLM_MODEL") == SPRACHMODELL
    assert _tabellenwert(handbuch, "ANALYSE_BEVORZUGT_GPU") == MODELL_GPU
    gcp = _text("deploy/gcp/README.md")
    assert f"Budget (Standard {BUDGET} Euro im Monat)" in gcp
    assert f"Leerlauf (Standard {LEERLAUF} Minuten)" in gcp
    entscheidungen = _text("docs/entscheidungen.md")
    for nummer in ("E-284", "E-285", "E-286", "E-287", "E-288"):
        assert f"## {nummer} " in entscheidungen


def test_urheberzeile_einheitlich() -> None:
    zeile = "Copyright 2026 Chahid El Aaouadi (Gartway)"
    assert _text("LICENSE").startswith(zeile + "\n")
    assert zeile in _text("NOTICE").splitlines()
    assert zeile in _text("README.md").splitlines()
    for paket in (
        "pyproject.toml",
        "app/pyproject.toml",
        "analyse/pyproject.toml",
        "protokoll/pyproject.toml",
    ):
        assert 'authors = [{ name = "Chahid El Aaouadi" }]' in _text(paket), paket
    for paket in ("package.json", "web/package.json"):
        assert '"author": "Chahid El Aaouadi (Gartway)"' in _text(paket), paket
