"""Lieferkette: Lizenzen der Abhängigkeiten, Rechte der Abbilder und Container, Verweise der
Dokumentation."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import yaml

WURZEL = Path(__file__).resolve().parents[2]


def test_lizenzen_zulaessig_und_liste_aktuell() -> None:
    werkzeug = WURZEL / "tools" / "lizenzen" / "lizenzen.py"
    ergebnis = subprocess.run(  # noqa: S603  (festes Werkzeug des Repositorys)
        [sys.executable, str(werkzeug), "--pruefen"], capture_output=True, text=True, check=False
    )
    assert ergebnis.returncode == 0, ergebnis.stderr


def _compose_dateien() -> list[Path]:
    dateien = [*WURZEL.glob("compose*.yml"), *(WURZEL / "deploy").rglob("compose*.yml")]
    return sorted(dateien)


def test_abbilder_ohne_root() -> None:
    """Abbilder enden mit einem Nutzer ohne Root-Rechte, Container laufen schreibgeschützt."""
    abbilder = sorted((WURZEL / "deploy").rglob("Dockerfile*"))
    assert abbilder
    for datei in abbilder:
        nutzer = [
            zeile.split()[1]
            for zeile in datei.read_text(encoding="utf-8").splitlines()
            if zeile.startswith("USER ")
        ]
        assert nutzer, f"{datei} setzt keinen Nutzer"
        assert nutzer[-1] not in {"root", "0"}, datei
    dateien = _compose_dateien()
    assert dateien
    basis = yaml.safe_load((WURZEL / "compose.yml").read_text(encoding="utf-8"))["services"]
    for datei in dateien:
        dienste = (yaml.safe_load(datei.read_text(encoding="utf-8")) or {}).get("services", {})
        eigenstaendig = datei.name in {"compose.yml", "compose.test.yml"}
        for name, dienst in dienste.items():
            # Ergänzungen ändern Dienste aus compose.yml und erben dort read_only.
            if not eigenstaendig and name in basis:
                continue
            # Der Prüfcontainer der End-to-End-Tests baut die Oberfläche und schreibt Berichte in
            # seinen Arbeitsbaum. Er läuft nur in der Prüfumgebung, nie im Betrieb.
            if (datei.name, name) == ("compose.test.yml", "e2e"):
                continue
            assert dienst.get("read_only") is True, f"{datei}: {name} nicht schreibgeschützt"
            assert str(dienst.get("user", "")).split(":")[0] not in {"root", "0"}, name
    start = (WURZEL / "deploy" / "gpu" / "instanz-start.sh").read_text(encoding="utf-8")
    assert "--read-only" in start


def _dienste(datei: Path) -> dict[str, dict[str, object]]:
    inhalt = yaml.safe_load(datei.read_text(encoding="utf-8")) or {}
    return dict(inhalt.get("services") or {})


def test_selbst_gebaute_abbilder_holt_compose_nie_aus_dem_netz() -> None:
    """Dienste mit einem Abbild, das auf dem Rechner entsteht, tragen pull_policy never.

    Fehlt ein solches Abbild, sucht Compose es sonst zuerst in einer Registry und meldet für
    den Dienst einen Fehler, bevor der Bau beginnt. Ergänzungen, die ein Abbild aus einer
    Registry einsetzen, müssen das Holen dagegen ausdrücklich erlauben, sonst bliebe das
    never aus compose.yml wirksam.
    """
    dateien = sorted(
        datei
        for datei in (*WURZEL.glob("*.yml"), *(WURZEL / "deploy").rglob("*.yml"))
        if _dienste(datei)
    )
    basis = _dienste(WURZEL / "compose.yml")
    lokal: set[str] = set()
    registry: set[str] = set()
    for datei in dateien:
        ergaenzung = datei.name not in {"compose.yml", "compose.test.yml"}
        for name, dienst in _dienste(datei).items():
            wirksam = {**basis.get(name, {}), **dienst} if ergaenzung else dict(dienst)
            # Variablen wie ${REGISTRY:?...} enthalten selbst Doppelpunkte und Schrägstriche.
            abbild = re.sub(r"\$\{[^}]*\}", "wert", str(wirksam.get("image", "")))
            ort = f"{datei.relative_to(WURZEL)}: {name}"
            if "/" in abbild.split(":")[0]:
                # Mit Registry im Namen. Feste fremde Abbilder holt Compose wie voreingestellt.
                if "feldblick-" in abbild:
                    registry.add(name)
                    assert wirksam.get("pull_policy") == "always", ort
                continue
            if "build" in wirksam or abbild.startswith("feldblick-"):
                lokal.add(name)
                assert wirksam.get("pull_policy") == "never", ort
    assert {"geheimnisse", "db", "app", "app-worker", "modelle", "analyse"} <= lokal & registry
    assert {"demo", "analyse-gpu", "e2e"} <= lokal


def _stufen(datei: Path) -> list[tuple[str, list[str]]]:
    """Stufen eines Dockerfiles als (Name, Anweisungen), Fortsetzungszeilen zusammengefügt."""
    text = re.sub(r"\\\n\s*", " ", datei.read_text(encoding="utf-8"))
    stufen: list[tuple[str, list[str]]] = []
    for zeile in text.splitlines():
        zeile = zeile.strip()
        if zeile.startswith("FROM "):
            teile = zeile.split()
            stufen.append((teile[3] if len(teile) > 3 else "", []))
        elif stufen and zeile and not zeile.startswith("#"):
            stufen[-1][1].append(zeile)
    return stufen


def test_abbilder_unabhaengig_von_der_umask_des_klons() -> None:
    """Ein Quellstand mit `umask 077` ergibt trotzdem lesbare Abbilder.

    Jede Datei, die aus dem Baukontext in die letzte Stufe gelangt, bekommt dort `--chmod` oder
    kommt aus einer Stufe, die nach dem Kopieren `chmod -R a+rX` ausführt.
    """
    for datei in sorted((WURZEL / "deploy").rglob("Dockerfile*")):
        if datei.parent.name == "test":
            continue  # Prüfcontainer, läuft nur in der Prüfumgebung als Nutzer mit Schreibrecht
        stufen = _stufen(datei)
        namen = {name: anweisungen for name, anweisungen in stufen if name}
        for anweisung in stufen[-1][1]:
            if not anweisung.startswith(("COPY ", "ADD ")):
                continue
            quelle = re.search(r"--from=(\S+)", anweisung)
            if quelle is None:
                assert "--chmod=" in anweisung, f"{datei}: {anweisung}"
                continue
            stufe = namen.get(quelle.group(1))
            if stufe is None:
                continue  # fremdes Abbild, keine Dateien aus dem Klon
            aus_kontext = [
                a for a in stufe if a.startswith(("COPY ", "ADD ")) and "--from=" not in a
            ]
            if aus_kontext:
                letzte = max(stufe.index(a) for a in aus_kontext)
                assert any("chmod -R a+rX" in a for a in stufe[letzte + 1 :]), (
                    f"{datei}: Stufe {quelle.group(1)} setzt nach dem Kopieren keine Leserechte"
                )


def test_chmod_beim_kopieren_nur_in_vorhandene_verzeichnisse() -> None:
    """`COPY --chmod` legt fehlende Verzeichnisse mit demselben Modus an.

    Mit 0644 fehlte dem Verzeichnis das Ausführrecht, und der Nutzer des Dienstes konnte die Datei
    darin nicht lesen. Das Ziel liegt deshalb in einem Verzeichnis, das die Stufe vorher anlegt,
    oder ist ein Verzeichnis des Grundabbilds (Ziel mit Schrägstrich am Ende).
    """
    for datei in sorted((WURZEL / "deploy").rglob("Dockerfile*")):
        for _, anweisungen in _stufen(datei):
            angelegt: set[str] = set()
            for anweisung in anweisungen:
                if anweisung.startswith("RUN ") and "mkdir" in anweisung:
                    angelegt.update(re.findall(r"(/[\w./-]+)", anweisung))
                if not anweisung.startswith(("COPY ", "ADD ")) or "--chmod=" not in anweisung:
                    continue
                ziel = anweisung.split()[-1]
                if ziel.endswith("/"):
                    continue
                eltern = str(Path(ziel).parent)
                assert eltern in angelegt, f"{datei}: {anweisung} ohne angelegtes {eltern}"


def test_zertifizierungsstelle_auch_im_betrieb() -> None:
    """Hinter einem Proxy mit eigener Zertifizierungsstelle sehen auch Dienste im Betrieb sie."""
    ergaenzung = yaml.safe_load((WURZEL / "deploy" / "ca-bundle.yml").read_text(encoding="utf-8"))
    dienste = ergaenzung["services"]
    for name in ("modelle", "app", "app-worker"):
        dienst = dienste[name]
        ziel = dienst["environment"]["SSL_CERT_FILE"]
        assert any(str(v).endswith(f":{ziel}:ro") for v in dienst["volumes"]), name
    for name in ("geheimnisse", "modelle"):
        assert dienste[name]["build"]["secrets"] == ["ca_bundle"], name


def test_bedrohungstabelle_verweist_auf_vorhandene_tests() -> None:
    """Jede Zeile der Bedrohungstabelle in docs/sicherheit.md nennt Tests, die es gibt."""
    text = (WURZEL / "docs" / "sicherheit.md").read_text(encoding="utf-8")
    abschnitt = text.split("## Bedrohungen", 1)[1].split("\n## ", 1)[0]
    zeilen = [z for z in abschnitt.splitlines() if z.startswith("| ") and "---" not in z][1:]
    assert len(zeilen) >= 14
    for zeile in zeilen:
        spalte = zeile.rstrip(" |").rsplit(" | ", 1)[1]
        verweise = re.findall(r"`([^`]+)`", spalte)
        assert verweise, zeile
        datei: Path | None = None
        for verweis in verweise:
            pfad, _, test = verweis.partition("::")
            if pfad:
                if pfad == "make audit":
                    assert "audit:" in (WURZEL / "Makefile").read_text(encoding="utf-8")
                    continue
                datei = WURZEL / pfad
                assert datei.exists(), verweis
            if test:
                assert datei is not None, verweis
                assert re.search(rf"def {test}\(", datei.read_text(encoding="utf-8")), verweis


def _ablaeufe() -> dict[str, dict[str, object]]:
    ordner = WURZEL / ".github" / "workflows"
    return {
        datei.name: yaml.safe_load(datei.read_text(encoding="utf-8"))
        for datei in sorted(ordner.glob("*.yml"))
    }


def test_ablaeufe_mit_festen_actions_und_wenig_rechten() -> None:
    """Jede Action steht auf einem Commit-Hash, Abläufe lesen nur, Pakete schreibt nur Release."""
    ablaeufe = _ablaeufe()
    assert set(ablaeufe) == {"ci.yml", "release.yml"}
    fest = re.compile(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")
    for name, ablauf in ablaeufe.items():
        assert ablauf["permissions"] == {"contents": "read"}, name
        jobs = ablauf["jobs"]
        assert isinstance(jobs, dict)
        for job_name, job in jobs.items():
            for schritt in job["steps"]:
                if "uses" in schritt:
                    assert fest.match(schritt["uses"]), f"{name} {job_name} {schritt['uses']}"
            rechte = job.get("permissions", {})
            schreibend = {k for k, v in rechte.items() if v == "write"}
            assert schreibend <= ({"packages"} if name == "release.yml" else set()), job_name
    # Release läuft nur für Tags, die Prüfung für jeden Stand.
    assert ablaeufe["release.yml"][True] == {"push": {"tags": ["v*"]}}
    jobs = ablaeufe["ci.yml"]["jobs"]
    assert isinstance(jobs, dict)
    befehle = " ".join(str(s.get("run", "")) for job in jobs.values() for s in job["steps"])
    for ziel in (
        "make lint",
        "make typecheck",
        "make test",
        "make validierung",
        "make e2e-container",
        "make audit",
        "make aktuell",
    ):
        assert ziel in befehle, ziel


# Verweise und Bilder in Markdown, ohne Adressen mit Schema und ohne reine Sprungmarken.
VERWEIS = re.compile(r"(!?)\[([^\]]*)\]\(([^)\s]+)\)")
HANDBUECHER = ("anwenderhandbuch.md", "begutachtungshandbuch.md")
HANDBUCHBILDER = WURZEL / "docs" / "bilder" / "handbuch"


def _lokale_verweise(datei: Path) -> list[tuple[bool, str, Path]]:
    """Bild oder Verweis, Beschriftung und Ziel jedes lokalen Verweises einer Markdown-Datei."""
    verweise = []
    for bild, text, ziel in VERWEIS.findall(datei.read_text(encoding="utf-8")):
        pfad = ziel.split("#", 1)[0]
        if "://" in ziel or ziel.startswith("mailto:") or not pfad:
            continue
        verweise.append((bool(bild), text, (datei.parent / pfad).resolve()))
    return verweise


def test_verweise_der_dokumentation_zeigen_auf_vorhandene_dateien() -> None:
    dateien = sorted((WURZEL / "docs").rglob("*.md"))
    assert dateien
    for datei in dateien:
        for _bild, _text, ziel in _lokale_verweise(datei):
            assert ziel.exists(), f"{datei.relative_to(WURZEL)}: {ziel} fehlt"


def test_handbuecher_nutzen_vorhandene_bilder_ihres_ordners() -> None:
    """Jedes Bild der Handbücher liegt in docs/bilder/handbuch, hat einen Alternativtext und ist ein
    PNG von vernünftiger Größe. Jedes Bild des Ordners kommt in einem Handbuch vor."""
    genutzt: set[Path] = set()
    for name in HANDBUECHER:
        bilder = [v for v in _lokale_verweise(WURZEL / "docs" / name) if v[0]]
        assert bilder, name
        for _bild, text, ziel in bilder:
            assert text.strip(), f"{name}: {ziel.name} ohne Alternativtext"
            assert ziel.parent == HANDBUCHBILDER, f"{name}: {ziel} außerhalb des Ordners"
            assert ziel.is_file(), f"{name}: {ziel.name} fehlt"
            inhalt = ziel.read_bytes()
            assert inhalt.startswith(b"\x89PNG\r\n\x1a\n"), ziel.name
            assert len(inhalt) < 2_000_000, ziel.name
            genutzt.add(ziel)
    assert set(HANDBUCHBILDER.glob("*")) == genutzt
