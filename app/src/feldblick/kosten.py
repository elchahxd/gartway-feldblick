"""Kostenübersicht für den Betrieb mit GPU nach Bedarf gegen Dauerbetrieb.

Das Werkzeug behauptet keine Preise. Es rechnet nur mit den Preisen und Messwerten, die in
einer TOML-Datei eingetragen sind, und nennt deren Quelle und Stand. Fehlt ein Wert, sagt es
welcher und rechnet nicht. Vorlage ist `deploy/kosten.beispiel.toml`.

Rechnung je Monat mit 730 Stunden:

- Web-Instanz und Datenträger laufen in beiden Varianten dauernd.
- Dauerbetrieb: die GPU-Instanz läuft 730 Stunden.
- Nach Bedarf: Rechenzeit aller Fotos plus je GPU-Sitzung Kaltstart und Leerlauf bis zum
  Herunterfahren. Die Zahl der Sitzungen folgt aus der Zahl der Fotos je Sitzung.
"""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

STUNDEN_MONAT = 730
FOTOS_MONAT = (100, 1_000, 10_000)

PFLICHT = {
    "quelle": ("preise", "quelle"),
    "stand": ("preise", "stand"),
    "web_stunde": ("preise", "web_stunde"),
    "gpu_stunde": ("preise", "gpu_stunde"),
    "speicher_gb_monat": ("preise", "speicher_gb_monat"),
    "web_disk_gb": ("betrieb", "web_disk_gb"),
    "gpu_disk_gb": ("betrieb", "gpu_disk_gb"),
    "modelle_disk_gb": ("betrieb", "modelle_disk_gb"),
    "kaltstart_minuten": ("betrieb", "kaltstart_minuten"),
    "leerlauf_minuten": ("betrieb", "leerlauf_minuten"),
    "fotos_je_sitzung": ("betrieb", "fotos_je_sitzung"),
    "gpu_sekunden_je_foto": ("betrieb", "gpu_sekunden_je_foto"),
}


class FehlendeWerteError(ValueError):
    """In der Datei fehlen Preise oder Messwerte."""

    def __init__(self, namen: list[str]) -> None:
        super().__init__("Es fehlen " + ", ".join(namen) + ".")
        self.namen = namen


@dataclass(frozen=True)
class Annahmen:
    quelle: str
    stand: str
    web_stunde: float
    gpu_stunde: float
    speicher_gb_monat: float
    web_disk_gb: float
    gpu_disk_gb: float
    modelle_disk_gb: float
    kaltstart_minuten: float
    leerlauf_minuten: float
    fotos_je_sitzung: int
    gpu_sekunden_je_foto: float

    @classmethod
    def aus_daten(cls, daten: dict[str, Any]) -> Annahmen:
        werte: dict[str, Any] = {}
        fehlend = []
        for name, (abschnitt, schluessel) in PFLICHT.items():
            wert = daten.get(abschnitt, {}).get(schluessel)
            if wert is None or wert == "":
                fehlend.append(f"{abschnitt}.{schluessel}")
            else:
                werte[name] = wert
        if fehlend:
            raise FehlendeWerteError(fehlend)
        werte["fotos_je_sitzung"] = max(1, int(werte["fotos_je_sitzung"]))
        return cls(**werte)

    @classmethod
    def lesen(cls, pfad: Path) -> Annahmen:
        return cls.aus_daten(tomllib.loads(pfad.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class Zeile:
    fotos: int
    sitzungen: int
    gpu_stunden_bedarf: float
    kosten_bedarf: float
    kosten_dauer: float
    dauer_reicht: bool


def grundkosten(a: Annahmen) -> float:
    """Web-Instanz und alle Datenträger für einen Monat."""
    speicher = (a.web_disk_gb + a.gpu_disk_gb + a.modelle_disk_gb) * a.speicher_gb_monat
    return a.web_stunde * STUNDEN_MONAT + speicher


def zeile(a: Annahmen, fotos: int) -> Zeile:
    sitzungen = math.ceil(fotos / a.fotos_je_sitzung)
    rechnen = fotos * a.gpu_sekunden_je_foto / 3600
    neben = sitzungen * (a.kaltstart_minuten + a.leerlauf_minuten) / 60
    stunden = rechnen + neben
    basis = grundkosten(a)
    return Zeile(
        fotos=fotos,
        sitzungen=sitzungen,
        gpu_stunden_bedarf=stunden,
        kosten_bedarf=basis + stunden * a.gpu_stunde,
        kosten_dauer=basis + STUNDEN_MONAT * a.gpu_stunde,
        dauer_reicht=rechnen <= STUNDEN_MONAT,
    )


def _euro(wert: float) -> str:
    return f"{wert:,.2f} €".replace(",", " ").replace(".", ",")


def _zahl(wert: float, stellen: int = 1) -> str:
    return f"{wert:,.{stellen}f}".replace(",", " ").replace(".", ",")


def bericht(a: Annahmen, fotos_monat: tuple[int, ...] = FOTOS_MONAT) -> str:
    zeilen = [zeile(a, n) for n in fotos_monat]
    teile = [
        "# Kosten im Monat, GPU nach Bedarf gegen Dauerbetrieb",
        "",
        f"Preise laut {a.quelle}, Stand {a.stand}. Die Rechnung nutzt nur die eingetragenen "
        "Werte und rundet erst in der Anzeige.",
        "",
        "| Annahme | Wert |",
        "|---|---:|",
        f"| Web-Instanz je Stunde | {_euro(a.web_stunde)} |",
        f"| GPU-Instanz je Stunde | {_euro(a.gpu_stunde)} |",
        f"| Speicher je GB und Monat | {_euro(a.speicher_gb_monat)} |",
        f"| Datenträger Web, GPU, Modelle in GB | {_zahl(a.web_disk_gb, 0)}, "
        f"{_zahl(a.gpu_disk_gb, 0)}, {_zahl(a.modelle_disk_gb, 0)} |",
        f"| Rechenzeit der GPU je Foto in Sekunden | {_zahl(a.gpu_sekunden_je_foto)} |",
        f"| Kaltstart je Sitzung in Minuten | {_zahl(a.kaltstart_minuten)} |",
        f"| Leerlauf vor dem Herunterfahren in Minuten | {_zahl(a.leerlauf_minuten)} |",
        f"| Fotos je GPU-Sitzung | {a.fotos_je_sitzung} |",
        "",
        f"Web-Instanz und Datenträger kosten in beiden Varianten {_euro(grundkosten(a))} im "
        f"Monat. Der Dauerbetrieb rechnet {STUNDEN_MONAT} Stunden GPU.",
        "",
        "| Fotos im Monat | GPU-Sitzungen | GPU-Stunden nach Bedarf | nach Bedarf | Dauerbetrieb |",
        "|---:|---:|---:|---:|---:|",
    ]
    for z in zeilen:
        dauer = _euro(z.kosten_dauer) if z.dauer_reicht else "reicht nicht"
        teile.append(
            f"| {_zahl(z.fotos, 0)} | {z.sitzungen} | {_zahl(z.gpu_stunden_bedarf)} | "
            f"{_euro(z.kosten_bedarf)} | {dauer} |"
        )
    teile += [
        "",
        "Nach Bedarf zählen die Rechenzeit aller Fotos und je Sitzung Kaltstart und Leerlauf. "
        "„reicht nicht“ heißt, dass eine dauernd laufende GPU die Fotos im Monat nicht schafft.",
        "",
    ]
    return "\n".join(teile)
