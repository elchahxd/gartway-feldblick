"""Sicherung, Wiederherstellung, Update und Rückfall mit einer Attrappe von docker.

Die Skripte laufen in einer Kopie von deploy/ in einem leeren Verzeichnis. Die Attrappe schreibt
jeden Aufruf in aufrufe.txt und liefert feste Antworten. Den Durchlauf mit echten Containern
übernimmt deploy/probe.sh.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[2]
GIT = shutil.which("git") or "git"
SHA256SUM = shutil.which("sha256sum") or "sha256sum"
SKRIPTE = ["gemeinsam.sh", "backup.sh", "restore.sh", "update.sh", "rollback.sh", "probe.sh"]

ATTRAPPE = r"""#!/usr/bin/env bash
echo "docker $*" >> "$ATTRAPPE/aufrufe.txt"
if [[ -n "${ATTRAPPE_SCHEITERT:-}" && "$*" =~ $ATTRAPPE_SCHEITERT ]]; then
    exit 1
fi
case "$*" in
    "compose ps --services --status running") printf 'db\napp\napp-worker\n' ;;
    "compose ps -a -q") echo c1 ;;
    *pg_dump*) echo DUMP ;;
    *"SELECT version_num"*) echo 0042_schema ;;
    *"SELECT count(*) FROM job"*) echo "${ATTRAPPE_AUFTRAEGE:-0}" ;;
    *"-cf - ."*) echo "TAR $*" ;;
    *"-xf -"* | *pg_restore* | *" -q -v ON_ERROR_STOP=1")
        cat >"$ATTRAPPE/eingabe-$(wc -l <"$ATTRAPPE/aufrufe.txt")"
        ;;
    inspect*) echo "app feldblick-app:0.1.0 sha256:0123" ;;
esac
"""


def _installation(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """Leeres Verzeichnis mit compose.yml, .env, den Skripten und der Attrappe im PATH."""
    ordner = tmp_path / "feldblick"
    (ordner / "deploy").mkdir(parents=True)
    for name in [*SKRIPTE, "modelle.lock"]:
        shutil.copy2(WURZEL / "deploy" / name, ordner / "deploy" / name)
    (ordner / "compose.yml").write_text("name: feldblick\n")
    (ordner / ".env").write_text("FELDBLICK_PORT=8000\nFELDBLICK_VERSION=0.1.0\n")
    attrappe = tmp_path / "bin"
    attrappe.mkdir()
    (attrappe / "docker").write_text(ATTRAPPE)
    (attrappe / "docker").chmod(0o755)
    umgebung = {
        **os.environ,
        "PATH": f"{attrappe}:{os.environ['PATH']}",
        "ATTRAPPE": str(attrappe),
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    return ordner, umgebung


def _lauf(
    ordner: Path, skript: str, *argumente: str, umgebung: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603  (Skripte des Repositorys in einer Kopie)
        [str(ordner / "deploy" / skript), *argumente],
        capture_output=True,
        text=True,
        env=umgebung,
        cwd=ordner.parent,
        check=False,
    )


def _aufrufe(umgebung: dict[str, str]) -> list[str]:
    datei = Path(umgebung["ATTRAPPE"]) / "aufrufe.txt"
    return datei.read_text().splitlines() if datei.exists() else []


def _index(aufrufe: list[str], teil: str) -> int:
    return next(i for i, aufruf in enumerate(aufrufe) if teil in aufruf)


def _git(ordner: Path, *argumente: str) -> str:
    befehl = [GIT, "-C", str(ordner), "-c", "user.name=Test", "-c", "user.email=t@example.org"]
    return subprocess.run(  # noqa: S603  (git mit festen Argumenten)
        [*befehl, *argumente],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


@pytest.mark.parametrize("skript", [s for s in SKRIPTE if s != "gemeinsam.sh"])
def test_hilfe_und_unbekannte_schalter(tmp_path: Path, skript: str) -> None:
    ordner, umgebung = _installation(tmp_path)
    hilfe = _lauf(ordner, skript, "--hilfe", umgebung=umgebung)
    assert hilfe.returncode == 0, hilfe.stderr
    assert "Aufruf" in hilfe.stdout
    assert "shellcheck" not in hilfe.stdout
    falsch = _lauf(ordner, skript, "--gibt-es-nicht", umgebung=umgebung)
    assert falsch.returncode == 2
    assert not _aufrufe(umgebung)


def test_sicherung_mit_allen_teilen_und_pruefsummen(tmp_path: Path) -> None:
    ordner, umgebung = _installation(tmp_path)
    ziel = tmp_path / "sicherung"
    lauf = _lauf(ordner, "backup.sh", str(ziel), umgebung=umgebung)
    assert lauf.returncode == 0, lauf.stderr

    dateien = {p.name for p in ziel.iterdir()}
    assert dateien == {
        "datenbank.dump",
        "daten.tar",
        "geheim.tar",
        "einstellungen.env",
        "abbilder.txt",
        "modelle.lock",
        "stand.env",
        "SHA256SUMS",
    }
    assert (ziel / "datenbank.dump").read_text() == "DUMP\n"
    assert (ziel / "einstellungen.env").read_text() == (ordner / ".env").read_text()
    assert "app feldblick-app:0.1.0 sha256:0123" in (ziel / "abbilder.txt").read_text()
    stand = (ziel / "stand.env").read_text()
    assert "VERSION=0.1.0\n" in stand
    assert "SCHEMA=0042_schema\n" in stand
    pruefung = subprocess.run(  # noqa: S603  (sha256sum mit fester Datei)
        [SHA256SUM, "-c", "SHA256SUMS"], cwd=ziel, capture_output=True, text=True, check=False
    )
    assert pruefung.returncode == 0, pruefung.stdout
    assert len(pruefung.stdout.splitlines()) == len(dateien) - 1
    # Nur die eigene Kennung liest die Sicherung, sie enthält Geheimnisse.
    assert stat.S_IMODE(ziel.stat().st_mode) == 0o700
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in ziel.iterdir())

    aufrufe = _aufrufe(umgebung)
    daten = next(a for a in aufrufe if "/daten" in a)
    for ordner_ohne in ("abgeleitet", "exporte", "zwischenspeicher", "tmp"):
        assert f"--exclude=./{ordner_ohne}" in daten
    assert "--exclude=./originale" not in daten
    halt = _index(aufrufe, "compose stop app app-worker")
    abzug = _index(aufrufe, "pg_dump")
    start = _index(aufrufe, "compose start app app-worker")
    assert halt < abzug < aufrufe.index(daten) < start
    assert "sicherung vermerken --ort " + str(ziel) in aufrufe[-1]


def test_sicherung_braucht_neues_ziel_und_laufende_datenbank(tmp_path: Path) -> None:
    ordner, umgebung = _installation(tmp_path)
    vorhanden = tmp_path / "vorhanden"
    vorhanden.mkdir()
    lauf = _lauf(ordner, "backup.sh", str(vorhanden), umgebung=umgebung)
    assert lauf.returncode == 1
    assert "gibt es schon" in lauf.stderr
    assert not _aufrufe(umgebung)

    umgebung["ATTRAPPE_SCHEITERT"] = "pg_dump"
    lauf = _lauf(ordner, "backup.sh", str(tmp_path / "neu"), umgebung=umgebung)
    assert lauf.returncode != 0
    # Auch nach einem Fehler laufen die angehaltenen Dienste wieder.
    assert "compose start app app-worker" in _aufrufe(umgebung)[-1]


def test_wiederherstellung_prueft_zuerst_die_pruefsummen(tmp_path: Path) -> None:
    ordner, umgebung = _installation(tmp_path)
    ziel = tmp_path / "sicherung"
    assert _lauf(ordner, "backup.sh", str(ziel), umgebung=umgebung).returncode == 0
    (Path(umgebung["ATTRAPPE"]) / "aufrufe.txt").unlink()
    (ziel / "daten.tar").write_text("verändert\n")
    lauf = _lauf(ordner, "restore.sh", str(ziel), umgebung=umgebung)
    assert lauf.returncode == 1
    assert "Prüfsummen stimmen nicht" in lauf.stderr
    assert not _aufrufe(umgebung)


def test_wiederherstellung_in_der_richtigen_reihenfolge(tmp_path: Path) -> None:
    ordner, umgebung = _installation(tmp_path)
    ziel = tmp_path / "sicherung"
    assert _lauf(ordner, "backup.sh", str(ziel), umgebung=umgebung).returncode == 0
    (Path(umgebung["ATTRAPPE"]) / "aufrufe.txt").unlink()
    lauf = _lauf(ordner, "restore.sh", str(ziel), umgebung=umgebung)
    assert lauf.returncode == 0, lauf.stderr

    aufrufe = _aufrufe(umgebung)
    reihenfolge = [
        "compose up --no-start",
        "compose stop app app-worker",
        "geheimnisse -c find /geheim -mindepth 1 -delete && tar -C /geheim -xf -",
        "compose up -d --wait --wait-timeout 600 db",
        "dropdb -U feldblick --if-exists --force feldblick",
        "createdb -U feldblick feldblick",
        "pg_restore -U feldblick -d feldblick --no-owner --exit-on-error --single-transaction",
        "psql -U feldblick -d feldblick -q -v ON_ERROR_STOP=1",
        "app -c find /daten -mindepth 1 -delete && tar -C /daten -xf -",
        "compose run --rm --no-deps -T app ableitungen erneuern",
    ]
    stellen = [_index(aufrufe, teil) for teil in reihenfolge]
    stellen.append(aufrufe.index("docker compose up -d --wait --wait-timeout 600"))
    stellen.append(_index(aufrufe, "feldblick pruefen"))
    assert stellen == sorted(stellen), aufrufe
    # Jede Datei der Sicherung gelangt unverändert in ihren Container.
    eingaben = Path(umgebung["ATTRAPPE"])
    for datei, teil in (
        ("geheim.tar", "/geheim -xf"),
        ("datenbank.dump", "pg_restore"),
        ("daten.tar", "/daten -xf"),
    ):
        nummer = _index(aufrufe, teil) + 1
        assert (eingaben / f"eingabe-{nummer}").read_bytes() == (ziel / datei).read_bytes()
    passwort = (eingaben / f"eingabe-{_index(aufrufe, 'ON_ERROR_STOP') + 1}").read_text()
    assert "`cat /geheim/postgres_passwort`" in passwort
    assert "ALTER ROLE feldblick PASSWORD :'passwort';" in passwort


def _git_installation(tmp_path: Path) -> tuple[Path, dict[str, str], str, str]:
    """Installation mit git, Commit A und Tag v0.2.0 auf Commit B."""
    ordner, umgebung = _installation(tmp_path)
    (ordner / ".gitignore").write_text(".env\n/sicherungen/\n")
    _git(ordner, "init", "-q", "-b", "haupt")
    _git(ordner, "add", "-A")
    _git(ordner, "commit", "-q", "-m", "A")
    commit_a = _git(ordner, "rev-parse", "HEAD")
    (ordner / "NEU").write_text("B\n")
    _git(ordner, "add", "-A")
    _git(ordner, "commit", "-q", "-m", "B")
    _git(ordner, "tag", "v0.2.0")
    commit_b = _git(ordner, "rev-parse", "HEAD")
    _git(ordner, "checkout", "-q", "haupt~1")
    _git(ordner, "branch", "-q", "-f", "haupt", commit_a)
    _git(ordner, "checkout", "-q", "haupt")
    return ordner, umgebung, commit_a, commit_b


def _env(ordner: Path, name: str) -> str:
    zeilen = (ordner / ".env").read_text().splitlines()
    return next(z.split("=", 1)[1] for z in zeilen if z.startswith(f"{name}="))


def test_update_und_rueckfall_ohne_sicherung(tmp_path: Path) -> None:
    ordner, umgebung, commit_a, commit_b = _git_installation(tmp_path)
    lauf = _lauf(ordner, "update.sh", "v0.2.0", umgebung=umgebung)
    assert lauf.returncode == 0, lauf.stderr
    assert _git(ordner, "rev-parse", "HEAD") == commit_b
    assert _env(ordner, "FELDBLICK_VERSION") == "0.2.0"
    assert _env(ordner, "FELDBLICK_COMMIT") == commit_b[:7]
    assert _env(ordner, "FELDBLICK_PORT") == "8000"
    rueckfall = (ordner / "sicherungen" / "rueckfall.env").read_text()
    assert f"VORIGER_COMMIT={commit_a}\n" in rueckfall
    assert "VORIGER_REF=haupt\n" in rueckfall
    assert "VORIGE_VERSION=0.1.0\n" in rueckfall
    sicherung = next(z for z in rueckfall.splitlines() if z.startswith("SICHERUNG="))
    assert sicherung.endswith("-vor-0.2.0")
    assert (Path(sicherung.split("=", 1)[1]) / "SHA256SUMS").exists()
    aufrufe = _aufrufe(umgebung)
    assert _index(aufrufe, "pg_dump") < _index(aufrufe, "up -d --wait --wait-timeout 600 --build")

    lauf = _lauf(ordner, "rollback.sh", umgebung=umgebung)
    assert lauf.returncode == 0, lauf.stderr
    assert _git(ordner, "rev-parse", "HEAD") == commit_a
    assert _git(ordner, "symbolic-ref", "--short", "HEAD") == "haupt"
    assert _env(ordner, "FELDBLICK_VERSION") == "0.1.0"
    nach_rueckfall = _aufrufe(umgebung)[len(aufrufe) :]
    assert not any("pg_restore" in a or "--build" in a for a in nach_rueckfall)


def test_gescheitertes_update_faellt_mit_der_sicherung_zurueck(tmp_path: Path) -> None:
    ordner, umgebung, commit_a, _ = _git_installation(tmp_path)
    umgebung["ATTRAPPE_SCHEITERT"] = "--build"
    lauf = _lauf(ordner, "update.sh", "v0.2.0", umgebung=umgebung)
    assert lauf.returncode == 1
    assert "Rückfall auf 0.1.0 mit der Sicherung" in lauf.stderr
    assert _git(ordner, "rev-parse", "HEAD") == commit_a
    assert _env(ordner, "FELDBLICK_VERSION") == "0.1.0"
    aufrufe = _aufrufe(umgebung)
    assert _index(aufrufe, "--build") < _index(aufrufe, "pg_restore")


def test_update_verweigert_ungeeignete_lagen(tmp_path: Path) -> None:
    ordner, umgebung, _, _ = _git_installation(tmp_path)
    ohne_version = _lauf(ordner, "update.sh", "haupt", umgebung=umgebung)
    assert ohne_version.returncode == 2
    assert "keine Version ableiten" in ohne_version.stderr
    falsch = _lauf(ordner, "update.sh", "v0.2.0", "0.2.0/x", umgebung=umgebung)
    assert falsch.returncode == 2
    unbekannt = _lauf(ordner, "update.sh", "v9.9.9", umgebung=umgebung)
    assert unbekannt.returncode == 1
    assert "git fetch --tags" in unbekannt.stderr

    umgebung["ATTRAPPE_AUFTRAEGE"] = "3"
    laufend = _lauf(ordner, "update.sh", "v0.2.0", umgebung=umgebung)
    assert laufend.returncode == 1
    assert "3 Aufträge laufen" in laufend.stderr
    del umgebung["ATTRAPPE_AUFTRAEGE"]

    (ordner / "NEU2").write_text("lokal\n")
    _git(ordner, "add", "NEU2")
    geaendert = _lauf(ordner, "update.sh", "v0.2.0", umgebung=umgebung)
    assert geaendert.returncode == 1
    assert "lokale Änderungen" in geaendert.stderr
    assert not any("pg_dump" in a for a in _aufrufe(umgebung))
    assert not (ordner / "sicherungen").exists()


def test_rueckfall_ohne_stand(tmp_path: Path) -> None:
    ordner, umgebung, _, _ = _git_installation(tmp_path)
    lauf = _lauf(ordner, "rollback.sh", "--mit-sicherung", umgebung=umgebung)
    assert lauf.returncode == 1
    assert "keinen Rückfallstand" in lauf.stderr
    assert not _aufrufe(umgebung)


def test_update_verlangt_fuer_neuen_commit_eine_eigene_version(tmp_path: Path) -> None:
    ordner, umgebung, commit_a, _ = _git_installation(tmp_path)
    lauf = _lauf(ordner, "update.sh", "v0.2.0", "0.1.0", umgebung=umgebung)
    assert lauf.returncode == 1
    assert "eigene Version" in lauf.stderr
    assert "v0.2.0 0.1.0-1" in lauf.stderr
    # Abbruch vor Sicherung und Bau, die Abbilder der laufenden Version bleiben unberührt.
    assert _git(ordner, "rev-parse", "HEAD") == commit_a
    assert not any("--build" in a or "pg_dump" in a for a in _aufrufe(umgebung))
    assert not (ordner / "sicherungen").exists()


PROBE_ATTRAPPE = r"""#!/usr/bin/env bash
echo "docker $* | projekt=${COMPOSE_PROJECT_NAME:-}" >> "$ATTRAPPE/aufrufe.txt"
case "$*" in
    "compose -p "*" config "*)
        read -r _ _ name _ <<<"$*"
        printf '{"name": "%s"}\n' "$name"
        ;;
    "compose config "*) printf '{"name": "%s"}\n' "${COMPOSE_PROJECT_NAME:-feldblick}" ;;
    *" up "*) exit 1 ;;
esac
"""


def _probe(
    tmp_path: Path, probe_ordner: Path
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Probe gegen die Attrappe, mit COMPOSE_PROJECT_NAME einer Instanz in der Umgebung."""
    ordner, umgebung, _, _ = _git_installation(tmp_path)
    (Path(umgebung["ATTRAPPE"]) / "docker").write_text(PROBE_ATTRAPPE)
    umgebung |= {
        "COMPOSE_PROJECT_NAME": "feldblick",
        "PROBE_ORDNER": str(probe_ordner),
        "PROBE_MIN_FREI_MB": "0",
    }
    lauf = _lauf(ordner, "probe.sh", umgebung=umgebung)
    return lauf, _aufrufe(umgebung)


def test_probe_raeumt_nur_ihr_eigenes_projekt_auf(tmp_path: Path) -> None:
    ziel = tmp_path / "probe"
    ziel.mkdir()
    lauf, aufrufe = _probe(tmp_path, ziel)
    # Der Bau scheitert in der Attrappe, danach räumt die Probe auf.
    assert lauf.returncode != 0
    compose = [a for a in aufrufe if a.startswith("docker compose")]
    assert any(" up " in a for a in compose)
    assert any(" down --volumes" in a for a in compose)
    assert all(a.startswith("docker compose -p feldblick-probe ") for a in compose), compose
    assert all(a.endswith("projekt=feldblick-probe") for a in aufrufe), aufrufe
    # Das vorgegebene Verzeichnis bleibt bestehen, nur der Inhalt der Probe ist fort.
    assert ziel.is_dir()
    assert not any(ziel.iterdir())


def test_probe_laesst_vorhandene_dateien_stehen(tmp_path: Path) -> None:
    ziel = tmp_path / "probe"
    ziel.mkdir()
    (ziel / "wichtig.txt").write_text("bleibt\n")
    lauf, aufrufe = _probe(tmp_path, ziel)
    assert lauf.returncode == 1
    assert "nicht leer" in lauf.stderr
    assert (ziel / "wichtig.txt").read_text() == "bleibt\n"
    assert not any("down" in a for a in aufrufe)


def test_probe_entfernt_ein_selbst_angelegtes_verzeichnis(tmp_path: Path) -> None:
    ziel = tmp_path / "neu" / "probe"
    lauf, _ = _probe(tmp_path, ziel)
    assert lauf.returncode != 0
    assert not ziel.exists()
