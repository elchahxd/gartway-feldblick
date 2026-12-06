"""Bericht des Messpakets aus abgelegten Validierungsläufen.

`deploy/messpaket/messung.sh` wiederholt die Läufe der Messung auf der CPU mit einer GPU und ruft
danach `feldblick validierung messung` auf. Jede Zahl im Bericht stammt aus einem abgelegten Lauf,
aus der Speicheraufzeichnung von nvidia-smi oder aus den Sitzungen der GPU-Steuerung. Ein Lauf
gegen den Simulator steht als Simulator-Lauf im Titel, in jeder Tabelle und im JSON.
"""

from __future__ import annotations

import csv
import json
import statistics
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from feldblick.db import session as db_session
from feldblick.db.models import Dataset, GpuSession, RunStatus, ValidationRun

ABLAEUFE = {
    "artbestimmung": "Artbestimmung",
    "bildzuordnung": "Bildzuordnung",
    "kronen": "Kronenerkennung",
    "blueten": "Blütenzählung",
    "struktur": "Strukturanalyse",
    "beschreibung": "Beschreibung",
}


@dataclass(frozen=True)
class Lauf:
    id: str
    ablauf: str
    pruefsatz: str
    konfiguration: str
    simulator: bool
    status: str
    hardware: dict[str, Any]
    kennzahlen: dict[str, Any]
    dauer_s: float | None


def speicher(pfad: Path | None) -> dict[str, float] | None:
    """Höchster belegter Speicher der GPU aus `nvidia-smi --query-gpu=... --format=csv`."""
    if pfad is None or not pfad.exists():
        return None
    belegt: list[float] = []
    gesamt: list[float] = []
    with pfad.open(encoding="utf-8") as datei:
        for zeile in csv.reader(datei):
            werte = [z.strip() for z in zeile]
            if len(werte) < 3:
                continue
            try:
                belegt.append(float(werte[1]))
                gesamt.append(float(werte[2]))
            except ValueError:
                continue
    if not belegt:
        return None
    return {"hoechstens_mib": max(belegt), "gesamt_mib": max(gesamt), "proben": len(belegt)}


def kaltstarts(sitzungen: list[tuple[datetime, datetime | None]]) -> dict[str, Any] | None:
    """Sekunden vom Start der Instanz bis zum ersten Herzschlag des Workers."""
    dauern = [(bereit - start).total_seconds() for start, bereit in sitzungen if bereit]
    return _kaltstart("gpu-steuerung", dauern)


def kaltstart_messungen(dauern: list[float]) -> dict[str, Any] | None:
    """Sekunden vom Start des Worker-Containers bis zur Meldung `worker_bereit`."""
    return _kaltstart("worker", dauern)


def _kaltstart(quelle: str, dauern: list[float]) -> dict[str, Any] | None:
    if not dauern:
        return None
    return {
        "quelle": quelle,
        "anzahl": len(dauern),
        "median_s": round(statistics.median(dauern), 1),
        "hoechstens_s": round(max(dauern), 1),
    }


def _laufzeiten(lauf: Lauf) -> dict[str, Any]:
    laufzeit: dict[str, Any] = lauf.kennzahlen.get("laufzeit", {})
    return laufzeit


def bericht(
    laeufe: list[Lauf],
    *,
    simulator: bool,
    speicher_gpu: dict[str, float] | None,
    kaltstart: dict[str, Any] | None,
    preis_eur_stunde: float | None,
    erstellt: str,
) -> tuple[dict[str, Any], str]:
    """JSON und Markdown des Berichts."""
    art = "Simulator-Lauf" if simulator else "Messung auf der GPU"
    zeilen: list[dict[str, Any]] = []
    for lauf in laeufe:
        geraete = _laufzeiten(lauf).get("je_geraet", {})
        for geraet, werte in sorted(geraete.items()):
            zeilen.append(
                {
                    "lauf": lauf.id,
                    "ablauf": lauf.ablauf,
                    "pruefsatz": lauf.pruefsatz,
                    "konfiguration": lauf.konfiguration,
                    "geraet": geraet,
                    "auftraege": werte.get("auftraege"),
                    "median_ms": werte.get("median_ms"),
                    "p90_ms": werte.get("p90_ms"),
                    "durchsatz_je_stunde": werte.get("durchsatz_je_stunde"),
                    "kosten_je_100_eur": _laufzeiten(lauf).get("kosten_je_100_eur"),
                }
            )
    daten = {
        "art": art,
        "simulator": simulator,
        "erstellt": erstellt,
        "laeufe": [
            {
                "id": lauf.id,
                "ablauf": lauf.ablauf,
                "pruefsatz": lauf.pruefsatz,
                "konfiguration": lauf.konfiguration,
                "status": lauf.status,
                "simulator": lauf.simulator,
                "hardware": lauf.hardware,
                "dauer_s": lauf.dauer_s,
            }
            for lauf in laeufe
        ],
        "laufzeiten": zeilen,
        "speicher_gpu": speicher_gpu,
        "kaltstart": kaltstart,
        "preis_eur_stunde": preis_eur_stunde,
    }
    return daten, _markdown(daten)


def _zahl(wert: Any, stellen: int = 0) -> str:
    if wert is None:
        return "nicht gemessen"
    return f"{float(wert):,.{stellen}f}".replace(",", " ").replace(".", ",")


def _markdown(daten: dict[str, Any]) -> str:
    simulator = daten["simulator"]
    titel = (
        "# Messpaket, Simulator-Lauf ohne GPU"
        if simulator
        else "# Messung auf der GPU mit echten Modellen"
    )
    teile = [titel, ""]
    if simulator:
        teile += [
            "**Dieser Bericht stammt aus einem Lauf gegen den Analyse-Simulator. Er prüft nur, "
            "dass das Messpaket vollständig durchläuft. Keine Zahl darin beschreibt ein Modell "
            "oder eine GPU.**",
            "",
        ]
    teile += [
        f"Erstellt am {daten['erstellt']} mit `deploy/messpaket/messung.sh`. Jede Zahl stammt "
        "aus einem abgelegten Validierungslauf, aus der Aufzeichnung von nvidia-smi oder aus "
        "den Sitzungen der GPU-Steuerung.",
        "",
        "## Läufe",
        "",
        "| Ablauf | Prüfsatz | Konfiguration | Status | Dauer | Lauf |",
        "|---|---|---|---|---:|---|",
    ]
    for lauf in daten["laeufe"]:
        dauer = _zahl(lauf["dauer_s"] / 60, 1) + " min" if lauf["dauer_s"] else "nicht gemessen"
        kennung = f"{lauf['id']} (Simulator)" if lauf["simulator"] else lauf["id"]
        teile.append(
            f"| {ABLAEUFE.get(lauf['ablauf'], lauf['ablauf'])} | {lauf['pruefsatz']} | "
            f"{lauf['konfiguration']} | {lauf['status']} | {dauer} | `{kennung}` |"
        )
    teile += [
        "",
        "## Laufzeit je Bild",
        "",
        "| Ablauf | Konfiguration | Gerät | Aufträge | Median ms | 90. Perzentil ms | "
        "Bilder je Stunde und Worker | Kosten je 100 Fotos |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for z in daten["laufzeiten"]:
        kosten = (
            _zahl(z["kosten_je_100_eur"], 2) + " €"
            if z["kosten_je_100_eur"] is not None
            else "ohne Preis"
        )
        teile.append(
            f"| {ABLAEUFE.get(z['ablauf'], z['ablauf'])} | {z['konfiguration']} | {z['geraet']} | "
            f"{_zahl(z['auftraege'])} | {_zahl(z['median_ms'])} | {_zahl(z['p90_ms'])} | "
            f"{_zahl(z['durchsatz_je_stunde'], 1)} | {kosten} |"
        )
    speicher_gpu = daten["speicher_gpu"]
    kaltstart = daten["kaltstart"]
    teile += ["", "## GPU", ""]
    if speicher_gpu:
        teile.append(
            f"Höchstens {_zahl(speicher_gpu['hoechstens_mib'])} MiB von "
            f"{_zahl(speicher_gpu['gesamt_mib'])} MiB belegt, aus "
            f"{_zahl(speicher_gpu['proben'])} Proben im Abstand von einer Sekunde."
        )
    else:
        teile.append(
            "Speicher der GPU nicht gemessen, es liegt keine Aufzeichnung von nvidia-smi vor."
        )
    teile.append("")
    if kaltstart and kaltstart["quelle"] == "gpu-steuerung":
        teile.append(
            "Kaltstart vom Start der Instanz bis zum ersten Herzschlag des Workers im Median "
            f"{_zahl(kaltstart['median_s'], 1)} s, höchstens "
            f"{_zahl(kaltstart['hoechstens_s'], 1)} s, aus {_zahl(kaltstart['anzahl'])} "
            "Sitzungen der GPU-Steuerung."
        )
    elif kaltstart:
        teile.append(
            "Kaltstart des Workers vom Start des Containers bis zur Meldung `worker_bereit` im "
            f"Median {_zahl(kaltstart['median_s'], 1)} s, höchstens "
            f"{_zahl(kaltstart['hoechstens_s'], 1)} s, aus {_zahl(kaltstart['anzahl'])} Starts. "
            "Darin steckt die Prüfung der Modelldateien, nicht das Hochfahren einer Instanz. "
            "Das Laden eines Modells in den Speicher der GPU fällt in den ersten Auftrag je "
            "Art und hebt das 90. Perzentil."
        )
    else:
        teile.append(
            "Kaltstart nicht gemessen. In dieser Datenbank gibt es keine Sitzung der "
            "GPU-Steuerung, und es wurden keine Starts des Workers übergeben. Auf der "
            "Web-Instanz liefert `feldblick validierung messung` den Wert aus deren Sitzungen."
        )
    teile.append("")
    preis = daten["preis_eur_stunde"]
    teile.append(
        f"Kosten je 100 Fotos aus GPU-Sekunden mal {_zahl(preis, 2)} € je Stunde."
        if preis
        else "Ohne eingetragenen Stundenpreis rechnet der Bericht keine Kosten."
    )
    teile.append("")
    return "\n".join(teile)


async def laden(
    konfiguration: str | None, simulator: bool
) -> tuple[list[Lauf], list[tuple[datetime, datetime | None]]]:
    """Letzter Lauf je Ablauf, Prüfsatz und Konfiguration, dazu alle Sitzungen der GPU."""
    async with db_session.session_scope() as db:
        abfrage = (
            select(ValidationRun, Dataset.slug)
            .join(Dataset, Dataset.id == ValidationRun.dataset_id, isouter=True)
            .where(ValidationRun.simulator.is_(simulator))
            .order_by(ValidationRun.created_at)
        )
        if konfiguration:
            abfrage = abfrage.where(ValidationRun.config_version == konfiguration)
        letzte: dict[tuple[str, str, str], Lauf] = {}
        for run, slug in (await db.execute(abfrage)).all():
            dauer = (
                (run.finished_at - run.started_at).total_seconds()
                if run.finished_at and run.started_at
                else None
            )
            status = run.status.value if isinstance(run.status, RunStatus) else str(run.status)
            letzte[(run.workflow, slug or "", run.config_version)] = Lauf(
                id=str(run.id),
                ablauf=run.workflow,
                pruefsatz=slug or "",
                konfiguration=run.config_version,
                simulator=run.simulator,
                status=status,
                hardware=run.hardware,
                kennzahlen=run.metrics,
                dauer_s=dauer,
            )
        sitzungen = [
            (s.requested_at, s.ready_at)
            for s in (await db.scalars(select(GpuSession).order_by(GpuSession.requested_at))).all()
        ]
    reihenfolge = list(ABLAEUFE)
    laeufe = sorted(
        letzte.values(),
        key=lambda lauf: (
            reihenfolge.index(lauf.ablauf) if lauf.ablauf in reihenfolge else 99,
            lauf.pruefsatz,
            lauf.konfiguration,
        ),
    )
    return laeufe, sitzungen


def schreiben(ziel: Path, daten: dict[str, Any], text: str, simulator: bool) -> tuple[Path, Path]:
    """Schreibt JSON und Markdown. Ein Simulator-Lauf trägt das auch im Dateinamen."""
    ziel.mkdir(parents=True, exist_ok=True)
    name = "messung-gpu-simulator" if simulator else "messung-gpu"
    json_pfad = ziel / f"{name}.json"
    md_pfad = ziel / f"{name}.md"
    json_pfad.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_pfad.write_text(text, encoding="utf-8")
    return json_pfad, md_pfad
