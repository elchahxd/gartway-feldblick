"""Schreibt `deploy/modelle.lock` aus geprüften lokalen Kopien der Modelle.

Aufruf: `uv run python tools/modelle/sperre_schreiben.py [MODELLVERZEICHNIS]`

Die Liste unten legt Modell, Aufgabe, Quelle, Revision, Dateien, Lizenz und Zugang
fest. Prüfsummen und Größen kommen aus den lokalen Dateien. Für Dateien in Git LFS
vergleicht `--abgleich` die Prüfsumme zusätzlich mit den Angaben von Hugging Face.

Fehlt die lokale Kopie eines offenen Modells, nimmt `--aus-quelle` Prüfsumme und Größe der
Gewichte aus den LFS-Angaben von Hugging Face und lädt nur die kleinen Dateien (Einstellungen,
Tokenizer) zum Prüfen. Beim ersten Laden mit `feldblick-analyse modelle` werden alle Dateien
gegen diese Sperre geprüft.

Weicht beim Abgleich eine Datei ab, bleibt die Sperre unverändert und das Skript endet mit 1.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
SPERRE = WURZEL / "deploy" / "modelle.lock"

TOKENIZER_CLIP = [
    "added_tokens.json",
    "merges.txt",
    "special_tokens_map.json",
    "tokenizer_config.json",
    "vocab.json",
]
GEWICHTE_MIT_VORBEREITUNG = ["config.json", "model.safetensors", "preprocessor_config.json"]


@dataclass(frozen=True)
class Modell:
    name: str
    aufgabe: str
    quelle: str
    revision: str
    dateien: list[str]
    lizenz: str
    zugang: str = "offen"


MODELLE = [
    Modell(
        "bioclip-2",
        "artbestimmung",
        "imageomics/bioclip-2",
        "2957b322090f9cb17ae72c71981c7218a28d81e0",
        ["open_clip_config.json", "open_clip_model.safetensors"],
        "MIT",
    ),
    # Neuere Fassung derselben Familie mit ViT-H/14, nur für den Modellvergleich der Artbestimmung.
    Modell(
        "bioclip-2.5-vith14",
        "artbestimmung",
        "imageomics/bioclip-2.5-vith14",
        "6e3d04e3d6522012c88181085c5ae666e14c45cd",
        ["open_clip_config.json", "open_clip_model.safetensors"],
        "MIT",
        "auswahl",
    ),
    Modell(
        "siglip2-base-patch16-224",
        "bildzuordnung",
        "google/siglip2-base-patch16-224",
        "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2",
        [
            *GEWICHTE_MIT_VORBEREITUNG,
            "special_tokens_map.json",
            "tokenizer.json",
            "tokenizer.model",
            "tokenizer_config.json",
        ],
        "Apache-2.0",
    ),
    Modell(
        "dinov3-vitb16",
        "strukturanalyse",
        "facebook/dinov3-vitb16-pretrain-lvd1689m",
        "5931719e67bbdb9737e363e781fb0c67687896bc",
        GEWICHTE_MIT_VORBEREITUNG,
        "DINOv3-License",
        "token",
    ),
    Modell(
        "dinov2-base",
        "strukturanalyse",
        "facebook/dinov2-base",
        "f9e44c814b77203eaa57a6bdbbd535f21ede1415",
        GEWICHTE_MIT_VORBEREITUNG,
        "Apache-2.0",
    ),
    Modell(
        "owlv2-base-ensemble",
        "objekterkennung",
        "google/owlv2-base-patch16-ensemble",
        "cfd3195ba4ea9592eec887ded089f4c08eff231d",
        [*GEWICHTE_MIT_VORBEREITUNG, *TOKENIZER_CLIP],
        "Apache-2.0",
    ),
    Modell(
        "grounding-dino-tiny",
        "objekterkennung",
        "IDEA-Research/grounding-dino-tiny",
        "a2bb814dd30d776dcf7e30523b00659f4f141c71",
        [
            *GEWICHTE_MIT_VORBEREITUNG,
            "added_tokens.json",
            "special_tokens_map.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "vocab.txt",
        ],
        "Apache-2.0",
    ),
    Modell(
        "deepforest-tree",
        "baumkronen",
        "weecology/deepforest-tree",
        "cc21436bc5d572dde8ff5f93c1e71a32f563cace",
        ["config.json", "model.safetensors"],
        "MIT",
    ),
    Modell(
        "qwen3-vl-2b-instruct",
        "bildbeschreibung",
        "Qwen/Qwen3-VL-2B-Instruct",
        "89644892e4d85e24eaac8bacfd4f463576704203",
        [
            "chat_template.json",
            "config.json",
            "generation_config.json",
            "merges.txt",
            "model.safetensors",
            "preprocessor_config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "video_preprocessor_config.json",
            "vocab.json",
        ],
        "Apache-2.0",
        "auswahl",
    ),
    Modell(
        "qwen3-4b-instruct-q4km",
        "sprachmodell",
        "unsloth/Qwen3-4B-Instruct-2507-GGUF",
        "a06e946bb6b655725eafa393f4a9745d460374c9",
        ["Qwen3-4B-Instruct-2507-Q4_K_M.gguf"],
        "Apache-2.0",
    ),
]

KOPF = """# Modellsperre von Feldblick
# Eine Zeile je Datei, Felder durch Tabulator getrennt.
# Zugang "token" bedeutet, dass die Gewichte nur mit HF_TOKEN und akzeptierten Bedingungen
# geladen werden. Sie gelangen weder ins Repository noch in ein Abbild. Zugang "auswahl"
# bedeutet, dass das Modell nur geladen wird, wenn es mit --nur genannt ist.
# Erzeugt mit tools/modelle/sperre_schreiben.py
# modell\taufgabe\tquelle\trevision\tdatei\tsha256\tbytes\tlizenz\tzugang
"""


def sha256(pfad: Path) -> str:
    digest = hashlib.sha256()
    with pfad.open("rb") as handle:
        while block := handle.read(4 * 1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def pfadangaben(quelle: str, revision: str, dateien: list[str]) -> list[dict[str, object]]:
    anfrage = urllib.request.Request(
        f"https://huggingface.co/api/models/{quelle}/paths-info/{revision}",
        data=json.dumps({"paths": dateien}).encode(),
        headers={"content-type": "application/json"},
    )
    with urllib.request.urlopen(anfrage, timeout=60) as antwort:  # noqa: S310
        eintraege: list[dict[str, object]] = json.loads(antwort.read())
    return eintraege


def lfs_pruefsummen(quelle: str, revision: str, dateien: list[str]) -> dict[str, str]:
    return {
        str(e["path"]): str(e["lfs"]["oid"])  # type: ignore[index]
        for e in pfadangaben(quelle, revision, dateien)
        if e.get("lfs")
    }


def aus_quelle(modell: Modell) -> dict[str, tuple[str, int]]:
    """Prüfsumme und Größe je Datei, ohne die Gewichte herunterzuladen."""
    werte: dict[str, tuple[str, int]] = {}
    for eintrag in pfadangaben(modell.quelle, modell.revision, modell.dateien):
        lfs = eintrag.get("lfs")
        if isinstance(lfs, dict):
            werte[str(eintrag["path"])] = (str(lfs["oid"]), int(lfs["size"]))
    for datei in modell.dateien:
        if datei in werte:
            continue
        adresse = f"https://huggingface.co/{modell.quelle}/resolve/{modell.revision}/{datei}"
        with urllib.request.urlopen(adresse, timeout=60) as antwort:
            inhalt = antwort.read()
        werte[datei] = (hashlib.sha256(inhalt).hexdigest(), len(inhalt))
    fehlend = [d for d in modell.dateien if d not in werte]
    if fehlend:
        raise SystemExit(f"{modell.name}: keine Angaben zu {', '.join(fehlend)}")
    return {datei: werte[datei] for datei in modell.dateien}


def main(argv: list[str]) -> int:
    abgleich = "--abgleich" in argv
    quelle_erlaubt = "--aus-quelle" in argv
    argumente = [a for a in argv if not a.startswith("--")]
    verzeichnis = Path(argumente[0]) if argumente else Path.home() / "feldblick-daten" / "modelle"
    zeilen = []
    abweichungen = 0
    for modell in MODELLE:
        ordner = verzeichnis / modell.quelle.replace("/", "--")
        if not ordner.is_dir() and quelle_erlaubt and modell.zugang != "token":
            for datei, (pruefsumme, groesse) in aus_quelle(modell).items():
                felder = [
                    modell.name,
                    modell.aufgabe,
                    modell.quelle,
                    modell.revision,
                    datei,
                    pruefsumme,
                    str(groesse),
                    modell.lizenz,
                    modell.zugang,
                ]
                zeilen.append("\t".join(felder))
            print(f"{modell.name}: Angaben von Hugging Face, keine lokale Kopie")
            continue
        entfernt: dict[str, str] = {}
        if abgleich and modell.zugang == "offen":
            entfernt = lfs_pruefsummen(modell.quelle, modell.revision, modell.dateien)
        for datei in modell.dateien:
            pfad = ordner / datei
            pruefsumme = sha256(pfad)
            if datei in entfernt and entfernt[datei] != pruefsumme:
                print(f"{modell.name}/{datei}: weicht von Hugging Face ab", file=sys.stderr)
                abweichungen += 1
            elif datei in entfernt:
                print(f"{modell.name}/{datei}: stimmt mit Hugging Face überein")
            felder = [
                modell.name,
                modell.aufgabe,
                modell.quelle,
                modell.revision,
                datei,
                pruefsumme,
                str(pfad.stat().st_size),
                modell.lizenz,
                modell.zugang,
            ]
            zeilen.append("\t".join(felder))
    if abweichungen:
        print(
            f"{abweichungen} Dateien weichen ab, {SPERRE.relative_to(WURZEL)} bleibt unverändert",
            file=sys.stderr,
        )
        return 1
    SPERRE.write_text(KOPF + "\n".join(zeilen) + "\n", encoding="utf-8")
    print(f"{len(zeilen)} Dateien in {SPERRE.relative_to(WURZEL)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
