"""Bereitstellung mit GPU nach Bedarf. Trockenläufe der Skripte und Kostenübersicht."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from feldblick import kosten
from feldblick.cli import app

WURZEL = Path(__file__).resolve().parents[2]
GCP = WURZEL / "deploy" / "gcp"
SCHRITTE = [
    "1-projekt",
    "2-dienstkonten",
    "3-abbilder",
    "4-web-instanz",
    "5-gpu-instanz",
    "6-budget",
]


def _attrappen(ordner: Path) -> dict[str, str]:
    """gcloud und docker als Attrappen, die jeden Aufruf in aufrufe.txt schreiben."""
    ordner.mkdir()
    for name in ("gcloud", "docker"):
        datei = ordner / name
        datei.write_text(f'#!/usr/bin/env bash\necho "{name} $*" >> "{ordner}/aufrufe.txt"\n')
        datei.chmod(0o755)
    return {**os.environ, "PATH": f"{ordner}:{os.environ['PATH']}"}


def _lauf(
    skript: str, *argumente: str, umgebung: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603  (feste Skripte des Repositorys)
        [str(GCP / skript), *argumente], capture_output=True, text=True, env=umgebung, check=False
    )


def test_trockenlauf_aller_schritte_ruft_nichts_auf(tmp_path: Path) -> None:
    umgebung = _attrappen(tmp_path / "bin")
    lauf = _lauf("alle.sh", umgebung=umgebung)
    assert lauf.returncode == 0, lauf.stderr
    assert not (tmp_path / "bin" / "aufrufe.txt").exists()
    ausgabe = lauf.stdout
    for schritt in SCHRITTE:
        assert f"## {schritt}" in ausgabe
    for erwartet in (
        "gcloud iam roles create feldblickGpuSteuerung",
        "--permissions=compute.instances.get,compute.instances.start,compute.instances.stop",
        "gcloud compute instances create feldblick-web",
        "gcloud compute instances create feldblick-gpu",
        "--maintenance-policy=TERMINATE",
        "gcloud compute instances add-iam-policy-binding feldblick-gpu",
        "gcloud secrets create feldblick-worker-token",
        "gcloud billing budgets create",
        "docker push europe-west3-docker.pkg.dev/feldblick-beispiel/feldblick/feldblick-analyse",
        "--filter=quotas.metric=NVIDIA_L4_GPUS",
    ):
        assert erwartet in ausgabe, erwartet
    # Geheimnisse erscheinen nie als Wert, nur als Variable oder Datei.
    assert "$HF_TOKEN" in ausgabe
    assert "WORKER_TOKEN=" not in ausgabe


def test_ausfuehren_braucht_einstellungen_und_reicht_befehle_durch(tmp_path: Path) -> None:
    umgebung = _attrappen(tmp_path / "bin")
    umgebung["FELDBLICK_GCP_EINSTELLUNGEN"] = str(tmp_path / "fehlt.env")
    ohne = _lauf("6-budget.sh", "--ausfuehren", umgebung=umgebung)
    assert ohne.returncode == 2
    assert "einstellungen.beispiel.env" in ohne.stderr

    einstellungen = tmp_path / "einstellungen.env"
    einstellungen.write_text((GCP / "einstellungen.beispiel.env").read_text())
    umgebung["FELDBLICK_GCP_EINSTELLUNGEN"] = str(einstellungen)
    mit = _lauf("6-budget.sh", "--ausfuehren", umgebung=umgebung)
    assert mit.returncode == 0, mit.stderr
    aufrufe = (tmp_path / "bin" / "aufrufe.txt").read_text()
    assert "gcloud billing budgets create --billing-account=000000-000000-000000" in aufrufe
    assert "--budget-amount=30EUR" in aufrufe


def test_web_instanz_ohne_gpu_preis_verweigert(tmp_path: Path) -> None:
    umgebung = _attrappen(tmp_path / "bin")
    einstellungen = tmp_path / "einstellungen.env"
    einstellungen.write_text((GCP / "einstellungen.beispiel.env").read_text())
    umgebung["FELDBLICK_GCP_EINSTELLUNGEN"] = str(einstellungen)
    lauf = _lauf("4-web-instanz.sh", "--ausfuehren", umgebung=umgebung)
    assert lauf.returncode == 2
    assert "GPU_PREIS_EUR_STUNDE" in lauf.stderr
    assert not (tmp_path / "bin" / "aufrufe.txt").exists()


# Erfundene Werte nur für die Rechnung im Test, keine Preise eines Anbieters.
ANNAHMEN = {
    "preise": {
        "quelle": "Testwerte",
        "stand": "01.01.2026",
        "web_stunde": 0.1,
        "gpu_stunde": 1.0,
        "speicher_gb_monat": 0.1,
    },
    "betrieb": {
        "web_disk_gb": 50,
        "gpu_disk_gb": 100,
        "modelle_disk_gb": 50,
        "kaltstart_minuten": 5,
        "leerlauf_minuten": 10,
        "fotos_je_sitzung": 50,
        "gpu_sekunden_je_foto": 36,
    },
}


def test_kosten_nach_bedarf_und_dauer() -> None:
    a = kosten.Annahmen.aus_daten(ANNAHMEN)
    assert kosten.grundkosten(a) == pytest.approx(0.1 * 730 + 200 * 0.1)
    z = kosten.zeile(a, 100)
    # 100 Fotos zu 36 s sind 1 h, dazu 2 Sitzungen mit je 15 min.
    assert z.sitzungen == 2
    assert z.gpu_stunden_bedarf == pytest.approx(1.5)
    assert z.kosten_bedarf == pytest.approx(93 + 1.5)
    assert z.kosten_dauer == pytest.approx(93 + 730)
    gross = kosten.zeile(a, 100_000)
    assert not gross.dauer_reicht
    text = kosten.bericht(a)
    assert "Preise laut Testwerte, Stand 01.01.2026" in text
    assert "| 10 000 | 200 |" in text


def test_kosten_ohne_preise_rechnet_nicht(tmp_path: Path) -> None:
    vorlage = WURZEL / "deploy" / "kosten.beispiel.toml"
    with pytest.raises(kosten.FehlendeWerteError) as fehler:
        kosten.Annahmen.lesen(vorlage)
    assert "preise.gpu_stunde" in fehler.value.namen
    assert "betrieb.gpu_sekunden_je_foto" in fehler.value.namen
    ergebnis = CliRunner().invoke(app, ["kosten", "--annahmen", str(vorlage)])
    assert ergebnis.exit_code == 2
