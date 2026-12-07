"""Bereitstellung mit GPU nach Bedarf. Trockenläufe der Skripte und Kostenübersicht."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from feldblick import kosten
from feldblick.cli import app
from feldblick.config import Settings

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


GCLOUD_TOKEN = r"""#!/usr/bin/env bash
echo "gcloud $*" >> "$ATTRAPPE/aufrufe.txt"
case "$*" in
    "compute regions describe"*) echo "1 0" ;;
    "compute ssh"*)
        [[ "$ATTRAPPE_SSH" == scheitert ]] && exit 255
        printf '%s\n' "$ATTRAPPE_SSH"
        ;;
    "secrets describe feldblick-worker-token"*) exit "${ATTRAPPE_GEHEIMNIS_DA:-1}" ;;
    "secrets create feldblick-worker-token"* | "secrets versions add"*)
        cat > "$ATTRAPPE/eingabe"
        ;;
esac
"""


def _gpu_schritt(
    tmp_path: Path, ssh: str, **mehr: str
) -> tuple[subprocess.CompletedProcess[str], Path]:
    bin_ordner = tmp_path / "bin"
    bin_ordner.mkdir()
    (bin_ordner / "gcloud").write_text(GCLOUD_TOKEN)
    (bin_ordner / "gcloud").chmod(0o755)
    einstellungen = tmp_path / "einstellungen.env"
    einstellungen.write_text((GCP / "einstellungen.beispiel.env").read_text())
    umgebung = {k: v for k, v in os.environ.items() if k != "HF_TOKEN"}
    umgebung |= {
        "PATH": f"{bin_ordner}:{os.environ['PATH']}",
        "ATTRAPPE": str(bin_ordner),
        "ATTRAPPE_SSH": ssh,
        "FELDBLICK_GCP_EINSTELLUNGEN": str(einstellungen),
        **mehr,
    }
    return _lauf("5-gpu-instanz.sh", "--ausfuehren", umgebung=umgebung), bin_ordner


@pytest.mark.parametrize("ssh", ["scheitert", ""])
def test_gpu_schritt_legt_ohne_worker_token_kein_geheimnis_an(tmp_path: Path, ssh: str) -> None:
    lauf, bin_ordner = _gpu_schritt(tmp_path, ssh)
    assert lauf.returncode == 4
    assert "Worker-Token" in lauf.stderr
    aufrufe = (bin_ordner / "aufrufe.txt").read_text()
    assert "secrets create" not in aufrufe
    assert "versions add" not in aufrufe
    assert "instances create" not in aufrufe


@pytest.mark.parametrize("vorhanden", ["0", "1"])
def test_gpu_schritt_gibt_das_token_nur_ueber_die_eingabe_weiter(
    tmp_path: Path, vorhanden: str
) -> None:
    lauf, bin_ordner = _gpu_schritt(tmp_path, "fbw_testtoken", ATTRAPPE_GEHEIMNIS_DA=vorhanden)
    assert lauf.returncode == 0, lauf.stderr
    assert (bin_ordner / "eingabe").read_text() == "fbw_testtoken"
    aufrufe = (bin_ordner / "aufrufe.txt").read_text()
    assert "fbw_testtoken" not in aufrufe + lauf.stdout + lauf.stderr
    # Ein zweiter Lauf von Schritt 5 legt eine neue Version an, statt am Bestand zu scheitern.
    erwartet = "versions add feldblick-worker-token" if vorhanden == "0" else "secrets create"
    assert erwartet in aufrufe


def test_trockenlauf_der_web_instanz_nennt_eine_bleibende_datei(tmp_path: Path) -> None:
    # Vorübergehende Dateien entstehen in einem eigenen Ordner, damit der Test nicht davon
    # abhängt, wo das Repository liegt.
    voruebergehend = tmp_path / "voruebergehend"
    voruebergehend.mkdir()
    umgebung = {**_attrappen(tmp_path / "bin"), "TMPDIR": str(voruebergehend)}
    lauf = _lauf("4-web-instanz.sh", umgebung=umgebung)
    assert lauf.returncode == 0, lauf.stderr
    assert "cat > feldblick-web.env <<'ENDE'" in lauf.stdout
    assert "feldblick-env=feldblick-web.env" in lauf.stdout
    assert str(voruebergehend) not in lauf.stdout


def test_gcp_dokumente_nennen_vorhandene_skripte_und_variablen() -> None:
    aliase = {feld.alias for feld in Settings.model_fields.values() if feld.alias}
    einstellungen = {
        zeile.split("=", 1)[0]
        for zeile in (GCP / "einstellungen.beispiel.env").read_text().splitlines()
        if re.match(r"^[A-Z_]+=", zeile)
    }
    for datei in sorted(GCP.iterdir()):
        text = datei.read_text()
        for skript in re.findall(r"\b[1-9]-[a-z-]+\.sh\b", text):
            assert (GCP / skript).exists(), f"{datei.name} nennt {skript}"
        # Variablen der Anwendung für die GPU stehen in config.py oder in den Einstellungen.
        for variable in re.findall(r"\b(GPU_[A-Z0-9_]+)", text):
            assert variable in aliase | einstellungen, f"{datei.name} nennt {variable}"
    readme = (GCP / "README.md").read_text()
    assert "`GPU_HEARTBEAT_TIMEOUT_MINUTES` ohne Herzschlag" in readme


def _attrappe_docker(ordner: Path, rueckgabe_run: int) -> dict[str, str]:
    ordner.mkdir()
    (ordner / "docker").write_text(
        "#!/usr/bin/env bash\n"
        f'echo "docker $*" >> "{ordner}/aufrufe.txt"\n'
        f'[[ "$*" == *" run "* ]] && exit {rueckgabe_run}\n'
        "exit 0\n"
    )
    (ordner / "docker").chmod(0o755)
    return {
        **os.environ,
        "PATH": f"{ordner}:{os.environ['PATH']}",
        "COMPOSE_PROJECT_NAME": "feldblick",
    }


@pytest.mark.parametrize("rueckgabe", [0, 17])
def test_e2e_container_raeumt_immer_auf_und_meldet_den_test(tmp_path: Path, rueckgabe: int) -> None:
    make = shutil.which("make") or "make"
    umgebung = _attrappe_docker(tmp_path / "bin", rueckgabe)
    lauf = subprocess.run(  # noqa: S603  (make mit festem Ziel des Repositorys)
        [make, "-s", "-C", str(WURZEL), "e2e-container"],
        capture_output=True,
        text=True,
        env=umgebung,
        check=False,
    )
    assert (lauf.returncode == 0) == (rueckgabe == 0), lauf.stderr
    aufrufe = (tmp_path / "bin" / "aufrufe.txt").read_text().splitlines()
    assert [a.split()[6] for a in aufrufe] == ["run", "down"], aufrufe
    assert all(
        a.startswith("docker compose -p feldblick-test -f compose.test.yml ") for a in aufrufe
    )


def test_demo_ziele_nennen_immer_ihr_projekt() -> None:
    make = shutil.which("make") or "make"
    lauf = subprocess.run(  # noqa: S603  (make -n zeigt nur die Befehle)
        [make, "-n", "-C", str(WURZEL), "demo", "demo-ende", "demo-loeschen", "demo-paket"],
        capture_output=True,
        text=True,
        env={**os.environ, "COMPOSE_PROJECT_NAME": "feldblick"},
        check=False,
    )
    assert lauf.returncode == 0, lauf.stderr
    befehle = re.findall(r"docker compose[^\n;]*", lauf.stdout)
    assert befehle
    assert all(b.startswith("docker compose -p feldblick-demo ") for b in befehle), befehle


def test_dokumentierte_befehle_fuer_demo_und_tests_nennen_ihr_projekt() -> None:
    projekte = {"compose.demo.yml": "feldblick-demo", "compose.test.yml": "feldblick-test"}
    dateien = [WURZEL / "README.md", *WURZEL.glob("docs/*.md"), *WURZEL.glob("deploy/**/*.md")]
    befehle = [
        zeile
        for datei in dateien
        for zeile in re.findall(r"docker compose [^\n`]*", datei.read_text(encoding="utf-8"))
        if any(name in zeile for name in projekte)
    ]
    assert len(befehle) >= 3
    for befehl in befehle:
        for name, projekt in projekte.items():
            if name in befehl:
                assert f"-p {projekt} " in befehl, befehl


def _bytes(wert: str, einheiten: dict[str, int]) -> int:
    zahl, einheit = re.fullmatch(r"(\d+)([A-Za-z]*)", wert).groups()  # type: ignore[union-attr]
    return int(zahl) * einheiten[einheit]


def test_proxys_lassen_den_groessten_upload_samt_formular_durch() -> None:
    noetig = Settings.model_fields["upload_max_bytes"].default + 1024 * 1024
    caddy = re.search(r"max_size (\S+)", (WURZEL / "deploy/proxy/Caddyfile").read_text())
    nginx_text = (WURZEL / "deploy/proxy/nginx.conf").read_text()
    nginx = re.search(r"client_max_body_size (\S+);", nginx_text)
    assert caddy
    assert nginx
    caddy_einheiten = {"MB": 10**6, "MiB": 2**20, "GB": 10**9, "GiB": 2**30, "": 1}
    nginx_einheiten = {"k": 2**10, "m": 2**20, "g": 2**30, "": 1}
    assert _bytes(caddy.group(1), caddy_einheiten) >= noetig
    assert _bytes(nginx.group(1), nginx_einheiten) >= noetig


def test_nginx_vorlage_laeuft_mit_nginx_aus_debian_und_ubuntu() -> None:
    # nginx 1.22 und 1.24 kennen `http2` nur als Teil von `listen`.
    nginx_text = (WURZEL / "deploy/proxy/nginx.conf").read_text()
    assert not re.search(r"^\s*http2 on;", nginx_text, re.MULTILINE)
    assert re.search(r"^\s*listen 443 ssl http2;", nginx_text, re.MULTILINE)


def test_proxys_schreiben_zugaenge_von_freigaben_nicht_ins_zugriffsprotokoll() -> None:
    nginx = (WURZEL / "deploy/proxy/nginx.conf").read_text()
    zuordnung = re.search(r"map \$uri \$(\w+) \{(.*?)\}", nginx, re.DOTALL)
    assert zuordnung
    variable, regeln = zuordnung.group(1), zuordnung.group(2)
    for pfad in ("/oeffentlich/", "/api/v1/public/"):
        assert re.search(rf"~\*?\^{re.escape(pfad)}\s+0;", regeln), pfad
    assert re.search(r"default\s+1;", regeln)
    server = nginx.count("server {")
    assert server == 2
    protokolle = re.findall(r"^\s*access_log\s+(.*);", nginx, re.MULTILINE)
    assert len(protokolle) == server
    assert all(eintrag.endswith(f"if=${variable}") for eintrag in protokolle)
    caddy = (WURZEL / "deploy/proxy/Caddyfile").read_text()
    # Caddy schreibt ohne die Anweisung log kein Zugriffsprotokoll.
    assert not re.search(r"^\s*log\b", caddy, re.MULTILINE)
