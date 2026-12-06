"""Lizenzen der Abhängigkeiten: Liste, Prüfung gegen die erlaubten Lizenzen und SBOM.

Die Python-Pakete stammen aus der Umgebung von `uv sync`, die Pakete der Oberfläche aus
`pnpm licenses list`. Das Werkzeug schreibt `THIRD_PARTY_LICENSES.md` und je Abbild eine
SBOM im Format CycloneDX 1.6 unter `deploy/sbom/`. Mit `--pruefen` schreibt es nichts und
scheitert, wenn eine Lizenz außerhalb der erlaubten Liste liegt oder eine Datei veraltet ist.

    uv run python tools/lizenzen/lizenzen.py [--pruefen]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import json
import re
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

WURZEL = Path(__file__).resolve().parents[2]
LISTE = WURZEL / "THIRD_PARTY_LICENSES.md"
SBOM_ORDNER = WURZEL / "deploy" / "sbom"

# Erlaubte Lizenzen nach den Vorgaben des Projekts.
ERLAUBT = {
    "MIT",
    "ISC",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "Apache-2.0",
    "0BSD",
    "PSF-2.0",
    "Python-2.0",
    "HPND",
    "PostgreSQL",
    "MPL-2.0",
}
# Gleichwertig, weil sie nur einen Lizenzhinweis verlangen (E-026, E-173).
GLEICHWERTIG = {
    "MIT-0",
    "MIT-CMU",
    "Zlib",
    "CC0-1.0",
    "BSL-1.0",
    "CNRI-Python",
    "BlueOak-1.0.0",
}
AUSNAHMEN = {"LLVM-exception"}
# Schriften unter OFL und Daten unter CC BY sind nur für diese Pakete zugelassen.
NUR_FUER = {
    "OFL-1.1": re.compile(r"^@fontsource(-variable)?/"),
    "CC-BY-4.0": re.compile(r"^caniuse-lite$"),
}

# Pakete ohne SPDX-Angabe. Die Lizenz wurde aus der mitgelieferten Lizenzdatei gelesen.
FESTGELEGT = {
    "jinja2": "BSD-3-Clause",
    "mpmath": "BSD-3-Clause",
    "scipy": "BSD-3-Clause",
    "sympy": "BSD-3-Clause",
    "torchvision": "BSD-3-Clause",
    "python-dwca-reader": "BSD-3-Clause",
    "uvloop": "MIT OR Apache-2.0",
    "pathspec": "MPL-2.0",
    "defusedxml": "PSF-2.0",
    "tiktoken": "MIT",
}
NAMEN = {
    "MIT License": "MIT",
    "MIT license": "MIT",
    "Apache 2.0": "Apache-2.0",
    "Apache 2.0 License": "Apache-2.0",
    "Apache License 2.0": "Apache-2.0",
    "Apache Software License": "Apache-2.0",
    "BSD-3-Clause License": "BSD-3-Clause",
    "ISC License": "ISC",
    "ISC License (ISCL)": "ISC",
    "PSFL": "PSF-2.0",
}
KLASSIFIKATOREN = {
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: OSI Approved :: BSD License": "BSD-3-Clause",
}
# Pakete der Abbilder. Alles, was sie nicht brauchen, dient nur der Entwicklung.
ABBILDER = {
    "feldblick-app": ["feldblick", "feldblick-protokoll"],
    "feldblick-analyse": ["feldblick-analyse", "feldblick-protokoll"],
}
EIGENE = re.compile(r"^feldblick")
# Verweise, die zu einem Paketnamen gehören, damit die Herkunft eindeutig ist.
VERWEISE = {"vividrgb": "https://github.com/masahiroryo-1988/vividRGB"}


@dataclass(frozen=True)
class Paket:
    quelle: str  # "pypi" oder "npm"
    name: str
    version: str
    lizenz: str
    laufzeit: bool

    @property
    def purl(self) -> str:
        if self.quelle == "npm" and self.name.startswith("@"):
            bereich, rest = self.name[1:].split("/", 1)
            return f"pkg:npm/%40{bereich}/{rest}@{self.version}"
        name = self.name.lower() if self.quelle == "pypi" else self.name
        return f"pkg:{self.quelle}/{name}@{self.version}"


def spdx_aus_metadaten(dist: metadata.Distribution) -> str:
    name = canonicalize_name(dist.metadata["Name"])
    ausdruck = dist.metadata.get("License-Expression")
    if ausdruck:
        return str(ausdruck)
    if name in FESTGELEGT:
        return FESTGELEGT[name]
    text = (dist.metadata.get("License") or "").strip()
    if text and "\n" not in text and len(text) < 60:
        return NAMEN.get(text, text)
    gefunden = sorted(
        {
            KLASSIFIKATOREN[k]
            for k in dist.metadata.get_all("Classifier") or []
            if k in KLASSIFIKATOREN
        }
    )
    return " OR ".join(gefunden) if gefunden else "unbekannt"


def _bezeichner(ausdruck: str) -> list[list[str]]:
    """Zerlegt einen SPDX-Ausdruck in Alternativen aus Bestandteilen, die alle gelten müssen."""
    teile = re.sub(r"[()]", " ", ausdruck).split()
    alternativen: list[list[str]] = [[]]
    i = 0
    while i < len(teile):
        wort = teile[i]
        if wort == "OR":
            alternativen.append([])
        elif wort == "WITH" and i + 1 < len(teile):
            alternativen[-1].append(f"WITH {teile[i + 1]}")
            i += 1
        elif wort != "AND":
            alternativen[-1].append(wort)
        i += 1
    return alternativen


def zulaessig(paket: Paket) -> bool:
    def einzeln(teil: str) -> bool:
        if teil.startswith("WITH "):
            return teil[5:] in AUSNAHMEN
        if teil in ERLAUBT or teil in GLEICHWERTIG:
            return True
        muster = NUR_FUER.get(teil)
        return bool(muster and muster.match(paket.name))

    return any(alt and all(einzeln(t) for t in alt) for alt in _bezeichner(paket.lizenz))


def _abhaengigkeiten(
    wurzeln: list[str], verteilungen: dict[str, metadata.Distribution]
) -> set[str]:
    """Pakete, die die Wurzeln zur Laufzeit brauchen, ohne Extras und Entwicklungsgruppen."""
    gesehen: set[str] = set()
    offen = [str(canonicalize_name(w)) for w in wurzeln]
    while offen:
        name = offen.pop()
        if name in gesehen or name not in verteilungen:
            continue
        gesehen.add(name)
        for zeile in verteilungen[name].requires or []:
            anforderung = Requirement(zeile)
            if anforderung.marker and not anforderung.marker.evaluate({"extra": ""}):
                continue
            offen.append(str(canonicalize_name(anforderung.name)))
    return gesehen


def python_pakete() -> tuple[list[Paket], dict[str, set[str]]]:
    verteilungen = {str(canonicalize_name(d.metadata["Name"])): d for d in metadata.distributions()}
    abbilder = {a: _abhaengigkeiten(w, verteilungen) for a, w in ABBILDER.items()}
    laufzeit = set().union(*abbilder.values())
    pakete = [
        Paket("pypi", d.metadata["Name"], d.version, spdx_aus_metadaten(d), name in laufzeit)
        for name, d in sorted(verteilungen.items())
        if not EIGENE.match(name)
    ]
    return pakete, abbilder


def npm_pakete() -> list[Paket]:
    def liste(*zusatz: str) -> dict[str, list[dict[str, object]]]:
        ausgabe = subprocess.run(  # noqa: S603  (fester Befehl)
            ["pnpm", "-s", "licenses", "list", "--json", *zusatz],  # noqa: S607
            cwd=WURZEL / "web",
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return json.loads(ausgabe) if ausgabe.strip() else {}

    produktion = {
        (str(p["name"]), str(v))
        for eintraege in liste("--prod").values()
        for p in eintraege
        for v in p.get("versions", [])  # type: ignore[attr-defined]
    }
    pakete = [
        Paket("npm", str(p["name"]), str(v), lizenz, (str(p["name"]), str(v)) in produktion)
        for lizenz, eintraege in liste().items()
        for p in eintraege
        for v in p.get("versions", [])  # type: ignore[attr-defined]
    ]
    return sorted(pakete, key=lambda p: (p.name.lower(), p.version))


def _zelle(paket: Paket) -> str:
    verweis = VERWEISE.get(canonicalize_name(paket.name))
    return f"{paket.name} ({verweis})" if verweis else paket.name


def liste_schreiben(python: list[Paket], npm: list[Paket]) -> str:
    erlaubt = ", ".join(sorted(ERLAUBT))
    gleich = ", ".join(sorted(GLEICHWERTIG))
    text = [
        "# Lizenzen von Drittanbietern",
        "",
        "Erzeugt mit `make lizenzen` aus den installierten Paketen. `make check` prüft, dass diese "
        "Datei aktuell ist und jede Lizenz zulässig.",
        "",
        f"Zulässig sind {erlaubt}. Als gleichwertig gelten {gleich}, weil sie nur einen "
        "Lizenzhinweis verlangen (E-026, E-173). Schriften unter OFL-1.1 und die Browserdaten "
        "von caniuse-lite unter CC-BY-4.0 sind nur für diese Pakete zugelassen. Ein Ausdruck mit "
        "OR ist zulässig, wenn eine Alternative zulässig ist.",
        "",
        "Modelle und ihre Lizenzen stehen in `docs/ki-einsatz.md`, Daten und Quellenangaben in "
        "`docs/datenlizenzen.md`. Die SBOM der Abbilder liegt im Format CycloneDX unter "
        "`deploy/sbom/`.",
        "",
    ]
    for titel, pakete in (("Python", python), ("Oberfläche", npm)):
        text += [
            f"## {titel}",
            "",
            "| Paket | Version | Lizenz | Einsatz |",
            "|---|---|---|---|",
        ]
        text += [
            f"| {_zelle(p)} | {p.version} | {p.lizenz} | "
            f"{'Laufzeit' if p.laufzeit else 'Entwicklung'} |"
            for p in pakete
        ]
        text.append("")
    return "\n".join(text)


def sbom(name: str, pakete: list[Paket]) -> str:
    komponenten = [
        {
            "type": "library",
            "bom-ref": p.purl,
            "name": p.name,
            "version": p.version,
            "purl": p.purl,
            "licenses": [{"expression": p.lizenz}],
        }
        for p in sorted(pakete, key=lambda p: p.purl)
    ]
    inhalt = json.dumps(komponenten, sort_keys=True).encode()
    kennung = uuid.uuid5(
        uuid.NAMESPACE_URL, f"feldblick/{name}/{hashlib.sha256(inhalt).hexdigest()}"
    )
    dokument = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": f"urn:uuid:{kennung}",
        "version": 1,
        "metadata": {
            "component": {"type": "container", "bom-ref": name, "name": name},
            "properties": [
                {
                    "name": "feldblick:hinweis",
                    "value": "Aus der Entwicklungsumgebung mit PyTorch für die CPU erzeugt. "
                    "Das GPU-Abbild ersetzt torch und torchvision durch die CUDA-Fassung "
                    "derselben Version.",
                }
            ],
        },
        "components": komponenten,
    }
    return json.dumps(dokument, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pruefen", action="store_true", help="nur prüfen, nichts schreiben")
    args = parser.parse_args()

    python, abbilder = python_pakete()
    npm = npm_pakete()
    dateien = {LISTE: liste_schreiben(python, npm)}
    nach_name = {str(canonicalize_name(p.name)): p for p in python}
    for abbild, namen in abbilder.items():
        pakete = [nach_name[n] for n in sorted(namen) if n in nach_name]
        if abbild == "feldblick-app":
            pakete += [p for p in npm if p.laufzeit]
        dateien[SBOM_ORDNER / f"{abbild}.cdx.json"] = sbom(abbild, pakete)

    fehler = [
        f"{p.quelle} {p.name} {p.version}: {p.lizenz}" for p in python + npm if not zulaessig(p)
    ]
    for pfad, inhalt in dateien.items():
        if args.pruefen:
            if not pfad.exists() or pfad.read_text(encoding="utf-8") != inhalt:
                fehler.append(f"{pfad.relative_to(WURZEL)} ist veraltet, `make lizenzen` erneuert")
        else:
            pfad.parent.mkdir(parents=True, exist_ok=True)
            pfad.write_text(inhalt, encoding="utf-8")
    if fehler:
        print("Lizenzprüfung gescheitert", *fehler, sep="\n  ", file=sys.stderr)
        return 1
    print(f"{len(python)} Python-Pakete und {len(npm)} Pakete der Oberfläche geprüft")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
