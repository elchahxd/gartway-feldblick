"""Modellsperre, Ladeskript und Start des Workers, ohne echten Download."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from feldblick_analyse import lock
from feldblick_analyse.__main__ import main, prepare
from feldblick_analyse.runtime import Runtime, RuntimeConfigError

WURZEL = Path(__file__).resolve().parents[2]
SKRIPT = WURZEL / "deploy" / "modelle-laden.sh"
INHALT = b"gewichte " * 100
BASH = shutil.which("bash") or "/bin/bash"


def zeile(modell: str, quelle: str, datei: str, inhalt: bytes, zugang: str = "offen") -> str:
    sha = hashlib.sha256(inhalt).hexdigest()
    felder = [modell, "test", quelle, "abc123", datei, sha, str(len(inhalt)), "MIT", zugang]
    return "\t".join(felder)


@pytest.fixture
def anordnung(tmp_path: Path) -> dict[str, Path]:
    """Quelle im Aufbau von Hugging Face, leeres Ziel und passende Sperre."""
    quelle = tmp_path / "quelle"
    for repo in ("org/modell", "org/geschuetzt"):
        ordner = quelle / repo / "resolve" / "abc123"
        ordner.mkdir(parents=True)
        (ordner / "model.safetensors").write_bytes(INHALT)
    sperre = tmp_path / "modelle.lock"
    sperre.write_text(
        "# Kommentar\n"
        + zeile("modell", "org/modell", "model.safetensors", INHALT)
        + "\n"
        + zeile("geschuetzt", "org/geschuetzt", "model.safetensors", INHALT, "token")
        + "\n"
    )
    return {"quelle": quelle, "ziel": tmp_path / "ziel", "sperre": sperre}


def laden(
    anordnung: dict[str, Path], *argumente: str, token: str = "", pfad: str | None = None
) -> subprocess.CompletedProcess[str]:
    umgebung = {
        "PATH": pfad or os.environ["PATH"],
        "HOME": str(anordnung["ziel"].parent),
        "MODELLE_VERZEICHNIS": str(anordnung["ziel"]),
        "MODELLE_SPERRE": str(anordnung["sperre"]),
        "MODELLE_QUELLE": anordnung["quelle"].as_uri(),
        "HF_TOKEN": token,
    }
    return subprocess.run(  # noqa: S603
        [BASH, str(SKRIPT), *argumente], env=umgebung, capture_output=True, text=True, check=False
    )


def test_laden_und_pruefen(anordnung: dict[str, Path]) -> None:
    ergebnis = laden(anordnung)
    assert ergebnis.returncode == 0, ergebnis.stderr
    assert (anordnung["ziel"] / "org--modell" / "model.safetensors").read_bytes() == INHALT
    assert "geschuetzt: übersprungen, HF_TOKEN fehlt" in ergebnis.stdout
    assert not (anordnung["ziel"] / "org--geschuetzt").exists()
    assert laden(anordnung, "--pruefen", "--nur", "modell").returncode == 0


def test_manipulierte_quelle_wird_verworfen(anordnung: dict[str, Path]) -> None:
    datei = anordnung["quelle"] / "org/modell/resolve/abc123/model.safetensors"
    datei.write_bytes(INHALT.replace(b"gewichte", b"gewichtE", 1))
    ergebnis = laden(anordnung, "--nur", "modell")
    assert ergebnis.returncode == 1
    assert "abweichende Prüfsumme" in ergebnis.stderr
    ordner = anordnung["ziel"] / "org--modell"
    assert not ordner.exists() or not list(ordner.iterdir())


def test_manipulierte_lokale_datei_wird_erkannt(anordnung: dict[str, Path]) -> None:
    assert laden(anordnung, "--nur", "modell").returncode == 0
    ziel = anordnung["ziel"] / "org--modell" / "model.safetensors"
    ziel.write_bytes(INHALT[:-1] + b"X")
    pruefung = laden(anordnung, "--pruefen")
    assert pruefung.returncode == 1
    assert "weicht von der Modellsperre ab" in pruefung.stderr
    # Ein erneuter Lauf ersetzt die Datei durch die geprüfte Fassung.
    assert laden(anordnung, "--nur", "modell").returncode == 0
    assert ziel.read_bytes() == INHALT


def test_geschuetztes_modell_nur_mit_token(anordnung: dict[str, Path]) -> None:
    ergebnis = laden(anordnung, "--nur", "geschuetzt", token="hf_test")
    assert ergebnis.returncode == 0, ergebnis.stderr
    assert (anordnung["ziel"] / "org--geschuetzt" / "model.safetensors").exists()


def test_zugang_steht_nie_in_der_befehlszeile(anordnung: dict[str, Path], tmp_path: Path) -> None:
    """curl erhält den Zugang zu geschützten Modellen über die Standardeingabe."""
    zugang = "hf_nur_fuer_tests_1234"
    ordner = tmp_path / "bin"
    ordner.mkdir()
    mitschnitt = tmp_path / "curl"
    attrappe = ordner / "curl"
    attrappe.write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$@" > "{mitschnitt}.argumente"\n'
        f'cat > "{mitschnitt}.eingabe"\n'
        "exit 22\n"
    )
    attrappe.chmod(0o755)
    pfad = f"{ordner}:{os.environ['PATH']}"

    geschuetzt = laden(anordnung, "--nur", "geschuetzt", token=zugang, pfad=pfad)
    argumente = Path(f"{mitschnitt}.argumente").read_text().splitlines()
    assert not any(zugang in a for a in argumente)
    assert zugang not in geschuetzt.stdout + geschuetzt.stderr
    assert "@-" in argumente
    assert Path(f"{mitschnitt}.eingabe").read_text() == f"Authorization: Bearer {zugang}\n"

    offen = laden(anordnung, "--nur", "modell", token=zugang, pfad=pfad)
    argumente = Path(f"{mitschnitt}.argumente").read_text().splitlines()
    assert not any("uthorization" in a or a == "@-" for a in argumente)
    assert Path(f"{mitschnitt}.eingabe").read_text() == ""
    assert offen.returncode == 1


def test_abgleich_schreibt_bei_abweichung_keine_sperre(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = importlib.util.spec_from_file_location(
        "sperre_schreiben", WURZEL / "tools" / "modelle" / "sperre_schreiben.py"
    )
    assert spec is not None
    assert spec.loader is not None
    werkzeug = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "sperre_schreiben", werkzeug)
    spec.loader.exec_module(werkzeug)
    (tmp_path / "modelle" / "org--m").mkdir(parents=True)
    (tmp_path / "modelle" / "org--m" / "model.safetensors").write_bytes(INHALT)
    sperre = tmp_path / "modelle.lock"
    sperre.write_text("bisherige Sperre\n")
    modell = werkzeug.Modell("m", "test", "org/m", "abc123", ["model.safetensors"], "MIT")
    monkeypatch.setattr(werkzeug, "SPERRE", sperre)
    monkeypatch.setattr(werkzeug, "WURZEL", tmp_path)
    monkeypatch.setattr(werkzeug, "MODELLE", [modell])
    monkeypatch.setattr(werkzeug, "lfs_pruefsummen", lambda *_: {"model.safetensors": "0" * 64})

    assert werkzeug.main([str(tmp_path / "modelle"), "--abgleich"]) == 1
    assert sperre.read_text() == "bisherige Sperre\n"

    echt = hashlib.sha256(INHALT).hexdigest()
    monkeypatch.setattr(werkzeug, "lfs_pruefsummen", lambda *_: {"model.safetensors": echt})
    assert werkzeug.main([str(tmp_path / "modelle"), "--abgleich"]) == 0
    assert echt in sperre.read_text()


def test_sperre_lesen_und_pruefen(anordnung: dict[str, Path]) -> None:
    eintraege = lock.read_lock(anordnung["sperre"])
    assert [e.model for e in eintraege] == ["modell", "geschuetzt"]
    assert eintraege[0].folder == "org--modell"
    probleme = lock.verify(anordnung["ziel"], eintraege)
    assert probleme == [
        "modell: model.safetensors fehlt",
        "geschuetzt: model.safetensors fehlt",
    ]
    kaputt = anordnung["sperre"].with_suffix(".kaputt")
    kaputt.write_text("modell\tzu\twenig\n")
    with pytest.raises(ValueError, match="Felder"):
        lock.read_lock(kaputt)


def test_echte_sperre_ist_vollstaendig() -> None:
    eintraege = lock.read_lock(WURZEL / "deploy" / "modelle.lock")
    modelle = lock.by_model(eintraege)
    assert {"bioclip-2", "siglip2-base-patch16-224", "dinov2-base", "dinov3-vitb16"} <= set(modelle)
    assert {e.access for e in modelle["dinov3-vitb16"]} == {"token"}
    erlaubt = {"MIT", "Apache-2.0", "DINOv3-License"}
    assert {e.license for e in eintraege} <= erlaubt
    assert all(len(e.revision) == 40 for e in eintraege)


def test_worker_verweigert_start_bei_abweichender_pruefsumme(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    inhalt = b"{}"
    sperre = tmp_path / "modelle.lock"
    sperre.write_text(
        zeile("deepforest-tree", "weecology/deepforest-tree", "config.json", inhalt) + "\n"
    )
    ordner = tmp_path / "modelle" / "weecology--deepforest-tree"
    ordner.mkdir(parents=True)
    (ordner / "config.json").write_bytes(b"[]")
    umgebung = {
        "MODELLE_VERZEICHNIS": str(tmp_path / "modelle"),
        "MODELLE_SPERRE": str(sperre),
        "ANALYSE_GERAET": "cpu",
    }
    with pytest.raises(lock.ModelLockError) as fehler:
        prepare(umgebung)
    assert fehler.value.problems == ["deepforest-tree: config.json hat eine abweichende Prüfsumme"]
    for name, wert in umgebung.items():
        monkeypatch.setenv(name, wert)
    assert main(["modelle"]) == 3
    assert "Der Start wird verweigert" in capsys.readouterr().err
    (ordner / "config.json").write_bytes(inhalt)
    bereit = prepare(umgebung)
    assert bereit.models == ["deepforest-tree"]
    bevorzugt = prepare({**umgebung, "ANALYSE_BEVORZUGT": "unbekannt, deepforest-tree"})
    assert bevorzugt.kinds == bereit.kinds
    monkeypatch.setenv("ANALYSE_MODELLE", "unbekannt")
    assert main(["modelle"]) == 3


def test_laufzeit_aus_der_umgebung() -> None:
    cpu = Runtime.from_env({"ANALYSE_GERAET": "cpu", "ANALYSE_THREADS": "2"})
    assert (cpu.device, cpu.precision, cpu.threads) == ("cpu", "fp32", 2)
    assert cpu.batch("text") == 64
    assert cpu.batch("unbekannt") == 1
    assert cpu.describe().startswith("cpu")
    with cpu.autocast():
        pass
    with pytest.raises(RuntimeConfigError):
        Runtime.from_env({"ANALYSE_GERAET": "tpu"})
    with pytest.raises(RuntimeConfigError):
        Runtime.from_env({"ANALYSE_GERAET": "cpu", "ANALYSE_PRAEZISION": "fp16"})
    with pytest.raises(RuntimeConfigError):
        Runtime.from_env({"ANALYSE_GERAET": "cpu", "ANALYSE_GPU_SPEICHER": "3"})
    import torch

    if not torch.cuda.is_available():
        with pytest.raises(RuntimeConfigError):
            Runtime.from_env({"ANALYSE_GERAET": "cuda"})
        assert Runtime.from_env({}).device == "cpu"


def test_nur_sichere_gewichtsformate() -> None:
    """Gewichte nur als safetensors oder GGUF, nie über pickle, auch nicht über torch.load."""
    eintraege = lock.read_lock(WURZEL / "deploy" / "modelle.lock")
    gewichte = [e.path for e in eintraege if not e.path.endswith((".json", ".txt", ".model"))]
    assert gewichte
    assert all(p.endswith((".safetensors", ".gguf")) for p in gewichte)
    quelltext = "\n".join(
        p.read_text(encoding="utf-8") for p in (WURZEL / "analyse" / "src").rglob("*.py")
    )
    assert "torch.load" not in quelltext
    assert "import pickle" not in quelltext
    aufrufe = re.findall(r"(?:AutoModel|ForObjectDetection)\.from_pretrained\([^)]*\)", quelltext)
    assert len(aufrufe) == 4
    assert all("use_safetensors=True" in a for a in aufrufe)


def test_python_lader_wie_das_skript(anordnung: dict[str, Path]) -> None:
    from feldblick_analyse import laden as lader

    anfragen: list[tuple[str, str | None]] = []
    inhalt = {"value": INHALT}

    def antwort(anfrage: httpx.Request) -> httpx.Response:
        anfragen.append((anfrage.url.path, anfrage.headers.get("authorization")))
        return httpx.Response(200, content=inhalt["value"])

    eintraege = lock.read_lock(anordnung["sperre"])
    transport = httpx.MockTransport(antwort)
    meldungen: list[str] = []
    probleme = lader.load(
        anordnung["ziel"], eintraege, transport=transport, report=meldungen.append
    )
    assert probleme == []
    assert "geschuetzt: übersprungen, HF_TOKEN fehlt" in meldungen
    assert anfragen == [("/org/modell/resolve/abc123/model.safetensors", None)]
    assert lock.verify(anordnung["ziel"], eintraege[:1]) == []

    # Eine vorhandene, passende Datei wird nicht erneut geladen. Der Schlüssel geht nur mit
    # dem geschützten Modell an die Quelle.
    anfragen.clear()
    meldungen.clear()
    probleme = lader.load(
        anordnung["ziel"], eintraege, token="hf_test", transport=transport, report=meldungen.append
    )
    assert probleme == []
    assert anfragen == [("/org/geschuetzt/resolve/abc123/model.safetensors", "Bearer hf_test")]
    assert meldungen[-1] == (
        "Modelldateien mit SHA-256 geprüft: 1 neu geladen, 1 schon vorhanden, "
        "0 übersprungen, 0 fehlerhaft"
    )

    # Eine Antwort mit abweichendem Inhalt bleibt nicht liegen, auch nicht als Teildatei.
    ziel = anordnung["ziel"] / "org--modell" / "model.safetensors"
    ziel.unlink()
    inhalt["value"] = INHALT[:-1] + b"X"
    probleme = lader.load(
        anordnung["ziel"], eintraege, only=["modell"], transport=transport, report=lambda _: None
    )
    assert probleme == ["modell: model.safetensors nicht geladen oder Prüfsumme falsch"]
    assert list(ziel.parent.iterdir()) == []


def test_worker_token_aus_datei(tmp_path: Path) -> None:
    from feldblick_analyse.__main__ import _secret

    datei = tmp_path / "token"
    datei.write_text("geheim\n")
    assert _secret({"WORKER_TOKEN_FILE": str(datei)}, "WORKER_TOKEN") == "geheim"
    assert _secret({"WORKER_TOKEN": "direkt", "WORKER_TOKEN_FILE": str(datei)}, "WORKER_TOKEN") == (
        "direkt"
    )
    assert _secret({}, "WORKER_TOKEN") == ""


def test_modell_nach_wahl_nur_wenn_genannt(tmp_path: Path) -> None:
    from feldblick_analyse import laden as lader

    quelle = tmp_path / "quelle"
    for repo in ("org/modell", "org/gross"):
        ordner = quelle / repo / "resolve" / "abc123"
        ordner.mkdir(parents=True)
        (ordner / "model.safetensors").write_bytes(INHALT)
    sperre = tmp_path / "modelle.lock"
    sperre.write_text(
        zeile("modell", "org/modell", "model.safetensors", INHALT)
        + "\n"
        + zeile("gross", "org/gross", "model.safetensors", INHALT, "auswahl")
        + "\n"
    )
    anordnung = {"quelle": quelle, "ziel": tmp_path / "ziel", "sperre": sperre}
    gross = anordnung["ziel"] / "org--gross" / "model.safetensors"

    # Ohne Nennung bleibt das Modell nach Wahl aus, im Skript wie im Python-Lader.
    assert laden(anordnung).returncode == 0
    assert not gross.exists()
    eintraege = lock.read_lock(sperre)
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=INHALT))
    assert (
        lader.load(anordnung["ziel"], eintraege, transport=transport, report=lambda _: None) == []
    )
    assert not gross.exists()

    # Mit MODELLE_AUSWAHL kommt es zur Grundausstattung hinzu, ohne sie einzuschränken.
    ergebnis = lader.load(
        anordnung["ziel"], eintraege, selected=["gross"], transport=transport, report=lambda _: None
    )
    assert ergebnis == []
    assert gross.is_file()
    gross.unlink()
    (anordnung["ziel"] / "org--modell" / "model.safetensors").unlink()
    umgebung = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "MODELLE_VERZEICHNIS": str(anordnung["ziel"]),
        "MODELLE_SPERRE": str(sperre),
        "MODELLE_QUELLE": quelle.as_uri(),
        "MODELLE_AUSWAHL": "gross, anderes",
    }
    skript = subprocess.run(  # noqa: S603
        [BASH, str(SKRIPT)], env=umgebung, capture_output=True, text=True, check=False
    )
    assert skript.returncode == 0, skript.stderr
    assert gross.is_file()
    assert (anordnung["ziel"] / "org--modell" / "model.safetensors").is_file()
