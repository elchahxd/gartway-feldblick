"""Bericht eines Validierungslaufs als Markdown mit SVG-Diagrammen.

Jede Zahl im Bericht stammt aus `validation_run.metrics`. Der Kopf nennt Prüfsatz mit Version,
Konfiguration mit Grund, Codeversion, Geräte und die Art der Prüfung. Diagramme sind statische
SVG-Dateien mit Farben nach Okabe und Ito, jede Kurve hat Legende oder Titel, und die Werte
stehen zusätzlich als Tabelle im Bericht.
"""

from __future__ import annotations

import html
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from feldblick.db.models import Dataset, ValidationRun

BLUE = "#0072B2"
VERMILLION = "#D55E00"
GREEN = "#009E73"
INK = "#1f1f1f"
MUTED = "#595959"
GRID = "#e3e3e3"
WIDTH, HEIGHT = 480, 360
LEFT, RIGHT, TOP, BOTTOM = 56, 20, 44, 52


def simulated(run: ValidationRun) -> bool:
    """Ein Lauf gilt als Simulatorlauf, wenn er so angelegt wurde oder ein Simulator antwortete."""
    models = (run.metrics or {}).get("modelle", [])
    return run.simulator or any("simulator" in str(m).lower() for m in models)


def kind_of_check(run: ValidationRun) -> str:
    """Art der Prüfung, Simulator, CPU, GPU oder Sprachmodell."""
    if simulated(run):
        return "gegen den Simulator geprüft"
    devices = " ".join((run.metrics or {}).get("laufzeit", {}).get("je_geraet", {})).lower()
    if "cuda" in devices or "gpu" in devices:
        return "auf GPU gemessen"
    if run.workflow == "beschreibung":
        return "mit echtem Sprachmodell gemessen"
    return "mit echtem Modell auf CPU gemessen"


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "nicht bestimmt"
    if isinstance(value, float):
        return f"{value:.{digits}f}".replace(".", ",")
    return str(value)


def _ci(block: dict[str, Any] | None) -> str:
    if not block or block.get("unten") is None:
        return "nicht bestimmt"
    return f"{_fmt(block['unten'])} bis {_fmt(block['oben'])}"


# --- SVG ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Series:
    name: str
    color: str
    points: list[tuple[float, float]]
    labels: list[str] | None = None
    # Untere und obere Grenze je Punkt, gezeichnet als senkrechter Fehlerbalken.
    errors: list[tuple[float, float]] | None = None


def _x(value: float, low: float, high: float) -> float:
    return LEFT + (value - low) / (high - low or 1) * (WIDTH - LEFT - RIGHT)


def _y(value: float, low: float, high: float) -> float:
    return HEIGHT - BOTTOM - (value - low) / (high - low or 1) * (HEIGHT - TOP - BOTTOM)


def line_chart(
    title: str,
    x_label: str,
    y_label: str,
    series: Sequence[Series],
    *,
    x_range: tuple[float, float] = (0.0, 1.0),
    y_range: tuple[float, float] = (0.0, 1.0),
    diagonal: bool = False,
    lines: bool = True,
) -> str:
    """Linien- oder Punktdiagramm mit einer Achse, Haarlinien und Legende ab zwei Reihen."""
    x0, x1 = x_range
    y0, y1 = y_range
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{html.escape(title)}" '
        'font-family="sans-serif" font-size="12">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#ffffff"/>',
        f'<text x="{LEFT}" y="20" fill="{INK}" font-size="14">{html.escape(title)}</text>',
    ]
    for step in range(6):
        value_x = x0 + (x1 - x0) * step / 5
        value_y = y0 + (y1 - y0) * step / 5
        gx, gy = _x(value_x, x0, x1), _y(value_y, y0, y1)
        parts.append(
            f'<line x1="{LEFT}" y1="{gy:.1f}" x2="{WIDTH - RIGHT}" y2="{gy:.1f}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{LEFT - 8}" y="{gy + 4:.1f}" fill="{MUTED}" text-anchor="end">'
            f"{_fmt(value_y, 1)}</text>"
        )
        parts.append(
            f'<text x="{gx:.1f}" y="{HEIGHT - BOTTOM + 18}" fill="{MUTED}" '
            f'text-anchor="middle">{_fmt(value_x, 1)}</text>'
        )
    parts.append(
        f'<text x="{(LEFT + WIDTH - RIGHT) / 2}" y="{HEIGHT - 12}" fill="{MUTED}" '
        f'text-anchor="middle">{html.escape(x_label)}</text>'
    )
    parts.append(
        f'<text x="14" y="{(TOP + HEIGHT - BOTTOM) / 2}" fill="{MUTED}" text-anchor="middle" '
        f'transform="rotate(-90 14 {(TOP + HEIGHT - BOTTOM) / 2})">{html.escape(y_label)}</text>'
    )
    if diagonal:
        parts.append(
            f'<line x1="{_x(x0, x0, x1)}" y1="{_y(y0, y0, y1)}" x2="{_x(x1, x0, x1)}" '
            f'y2="{_y(y1, y0, y1)}" stroke="{MUTED}" stroke-width="1"/>'
        )
    for item in series:
        coords = [(_x(px, x0, x1), _y(py, y0, y1)) for px, py in item.points]
        for (cx, _), (low, high) in zip(coords, item.errors or [], strict=False):
            top, bottom = _y(high, y0, y1), _y(low, y0, y1)
            parts.append(
                f'<path d="M{cx - 3:.1f},{top:.1f}h6M{cx:.1f},{top:.1f}V{bottom:.1f}'
                f'M{cx - 3:.1f},{bottom:.1f}h6" stroke="{item.color}" stroke-width="1" '
                'fill="none" opacity="0.6"/>'
            )
        if lines and len(coords) > 1:
            path = " ".join(f"{cx:.1f},{cy:.1f}" for cx, cy in coords)
            parts.append(
                f'<polyline points="{path}" fill="none" stroke="{item.color}" stroke-width="2" '
                'stroke-linejoin="round" stroke-linecap="round"/>'
            )
        for index, ((cx, cy), (px, py)) in enumerate(zip(coords, item.points, strict=True)):
            tip = f"{item.name}, {_fmt(px)} / {_fmt(py)}"
            parts.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{item.color}" '
                f'stroke="#ffffff" stroke-width="2"><title>{html.escape(tip)}</title></circle>'
            )
            if item.labels and index < len(item.labels):
                parts.append(
                    f'<text x="{cx + 8:.1f}" y="{cy - 8:.1f}" fill="{INK}">'
                    f"{html.escape(item.labels[index])}</text>"
                )
    if len(series) > 1:
        x = LEFT
        for item in series:
            parts.append(f'<rect x="{x}" y="28" width="12" height="4" rx="2" fill="{item.color}"/>')
            parts.append(f'<text x="{x + 18}" y="34" fill="{INK}">{html.escape(item.name)}</text>')
            x += 18 + 8 * len(item.name) + 24
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def species_charts(values: dict[str, Any]) -> dict[str, str]:
    def bins(name: str) -> list[tuple[float, float]]:
        return [(b["wahrscheinlichkeit"], b["trefferquote"]) for b in values.get(name, [])]

    def errors(name: str) -> list[tuple[float, float]] | None:
        found = values.get(name, [])
        if not all("unten" in b for b in found):
            return None
        return [(b["unten"], b["oben"]) for b in found]

    charts = {
        "zuverlaessigkeit.svg": line_chart(
            "Zuverlässigkeit vor und nach der Kalibrierung",
            "mittlere Wahrscheinlichkeit des besten Kandidaten",
            "Anteil richtig",
            [
                Series(
                    "vor der Kalibrierung",
                    BLUE,
                    bins("zuverlaessigkeit_vorher"),
                    errors=errors("zuverlaessigkeit_vorher"),
                ),
                Series(
                    "nach der Kalibrierung",
                    VERMILLION,
                    bins("zuverlaessigkeit_nachher"),
                    errors=errors("zuverlaessigkeit_nachher"),
                ),
            ],
            diagonal=True,
        ),
        "enthaltung.svg": line_chart(
            "Genauigkeit gegen Abdeckung bei Enthaltung",
            "Anteil der Bilder mit Antwort",
            "Top-1 auf diesem Anteil",
            [
                Series(
                    "Top-1",
                    BLUE,
                    [(p["abdeckung"], p["genauigkeit"]) for p in values.get("enthaltung", [])],
                )
            ],
        ),
    }
    sets = values.get("mengen", {})
    max_size = max([float(b["mittlere_groesse"] or 0) for b in sets.values()] + [1.0])
    series = [
        Series(
            "ohne Vorwissen" if "vorwissen" in values else "Vorhersagemengen",
            BLUE,
            [
                (float(b["mittlere_groesse"] or 0), float(b["abdeckung"] or 0))
                for b in sets.values()
            ],
            [f"{key} %" for key in sets],
        )
    ]
    prior = values.get("vorwissen", {})
    if prior.get("status") == "gemessen":
        with_prior = prior["mit"]["mengen"]
        max_size = max(
            [max_size] + [float(b["mittlere_groesse"] or 0) for b in with_prior.values()]
        )
        series.append(
            Series(
                "mit Vorwissen",
                GREEN,
                [
                    (float(b["mittlere_groesse"] or 0), float(b["abdeckung"] or 0))
                    for b in with_prior.values()
                ],
                [f"{key} %" for key in with_prior],
            )
        )
    charts["mengen.svg"] = line_chart(
        "Abdeckung gegen mittlere Größe der Vorhersagemengen",
        "mittlere Zahl der Arten in der Menge",
        "Anteil mit richtiger Art in der Menge",
        series,
        x_range=(0.0, float(int(max_size) + 1)),
        y_range=(0.5, 1.0),
    )
    return charts


# --- Markdown ------------------------------------------------------------------------------------


def _species_text(v: dict[str, Any]) -> list[str]:
    lines = [
        "## Artbestimmung",
        "",
        f"Kalibrierteil {v['anzahl']['kalibrierteil']} Bilder, Prüfteil "
        f"{v['anzahl']['pruefteil']} Bilder. Bei {v['nicht_unter_kandidaten']} Bildern des "
        "Prüfteils war die richtige Art nicht unter den gelieferten Kandidaten. Die Temperatur "
        f"{_fmt(v['temperatur'], 3)} stammt aus dem Kalibrierteil.",
        "",
        "| Kennzahl | Wert | 95-%-Intervall |",
        "|---|---|---|",
        f"| Top-1 | {_fmt(v['top1'])} | {_ci(v.get('top1_ki'))} |",
        f"| Top-5 | {_fmt(v['top5'])} | {_ci(v.get('top5_ki'))} |",
        f"| Top-1 gemittelt je Art | {_fmt(v['top1_je_art'])} | |",
        f"| Top-5 gemittelt je Art | {_fmt(v['top5_je_art'])} | |",
        f"| Gattung des besten Kandidaten richtig | {_fmt(v['gattung'])} | |",
        f"| Familie des besten Kandidaten richtig | {_fmt(v['familie'])} | |",
        f"| ECE vor der Kalibrierung | {_fmt(v['ece_vorher'])} | {_ci(v.get('ece_vorher_ki'))} |",
        f"| ECE nach der Kalibrierung | {_fmt(v['ece_nachher'])} | "
        f"{_ci(v.get('ece_nachher_ki'))} |",
        f"| Brier-Score nach der Kalibrierung | {_fmt(v['brier'])} | |",
        "",
        "![Zuverlässigkeit](zuverlaessigkeit.svg)",
        "",
        "### Vorhersagemengen",
        "",
    ]
    lines += _sets_text(v)
    lines += ["![Mengen](mengen.svg)", "", "### Genauigkeit gegen Abdeckung", ""]
    lines += ["| Anteil mit Antwort | Top-1 |", "|---|---|"]
    lines += [f"| {_fmt(p['abdeckung'], 1)} | {_fmt(p['genauigkeit'])} |" for p in v["enthaltung"]]
    lines += ["", "![Enthaltung](enthaltung.svg)", ""]
    lines += _prior_text(v.get("vorwissen"))
    if v["verwechslungen"]:
        lines += ["### Häufigste Verwechslungen", "", "| richtig | vorhergesagt | Anzahl |"]
        lines += ["|---|---|---|"]
        lines += [
            f"| *{c['richtig']}* | *{c['vorhergesagt']}* | {c['anzahl']} |"
            for c in v["verwechslungen"]
        ]
        lines.append("")
    return lines


METHOD_NAMES = {
    "lac": "LAC",
    "aps": "APS ohne Zufallsanteil",
    "aps_zufall": "APS mit Zufallsanteil",
    "raps": "RAPS",
}


def _sets_text(v: dict[str, Any]) -> list[str]:
    """Tabelle der Mengen je Niveau und, wo gemessen, der Vergleich der Verfahren."""
    method = v.get("mengen_verfahren")
    if method is None:
        lines = [
            "| Niveau | Abdeckung | 95-%-Intervall | mittlere Größe |",
            "|---|---|---|---|",
        ]
        for key, block in v["mengen"].items():
            lines.append(
                f"| {key} % | {_fmt(block['abdeckung'])} | {_ci(block.get('abdeckung_ki'))} | "
                f"{_fmt(block['mittlere_groesse'], 2)} |"
            )
        return [*lines, ""]
    lines = [
        f"Verfahren {METHOD_NAMES.get(method, method)}. Die Menge enthält immer mindestens den "
        "besten Kandidaten. Das erwartete Band gilt für Mengen, die auch leer sein dürfen. Ist "
        "die Top-1-Genauigkeit höher als das Niveau, liegt die Abdeckung mit Mindestmenge "
        "deshalb darüber.",
        "",
        "| Niveau | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen "
        "| erwartetes Band | Abdeckung bei erlaubten leeren Mengen |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for key, block in v["mengen"].items():
        band = block.get("band") or [None, None]
        lines.append(
            f"| {key} % | {_fmt(block['abdeckung'])} | {_ci(block.get('abdeckung_ki'))} | "
            f"{_fmt(block['mittlere_groesse'], 2)} | {_fmt(block.get('median_groesse'), 1)} | "
            f"{_fmt(block.get('einzelmengen'))} | {_fmt(band[0])} bis {_fmt(band[1])} | "
            f"{_fmt(block.get('abdeckung_leer_erlaubt'))} |"
        )
    lines += ["", *_comparison_text(v)]
    return lines


def _comparison_text(v: dict[str, Any], level: str = "90") -> list[str]:
    comparison = v.get("mengen_vergleich") or {}
    if not comparison:
        return []
    raps = v.get("mengen_raps") or {}
    lines = [
        f"Vergleich der Verfahren bei {level} % auf demselben Kalibrierteil. RAPS stimmt seinen "
        f"Aufschlag ({_fmt(raps.get('gewicht'), 3)} je Rang ab Rang {raps.get('ab_rang')}) auf "
        f"{raps.get('abstimmteil')} Bildern des Kalibrierteils ab und bestimmt die Schwelle auf "
        f"den übrigen {raps.get('kalibrierteil')}. Selten heißt weniger Fundmeldungen als der "
        "Median der Arten im Prüfteil.",
        "",
        "| Verfahren | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen "
        "| häufige Arten | seltene Arten |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for method, levels in comparison.items():
        block = levels.get(level)
        if not block:
            continue
        common = block.get("haeufige_arten") or {}
        rare = block.get("seltene_arten") or {}
        lines.append(
            f"| {METHOD_NAMES.get(method, method)} | {_fmt(block['abdeckung'])} | "
            f"{_ci(block.get('abdeckung_ki'))} | {_fmt(block['mittlere_groesse'], 2)} | "
            f"{_fmt(block.get('median_groesse'), 1)} | {_fmt(block.get('einzelmengen'))} | "
            f"{_fmt(common.get('abdeckung'))} | {_fmt(rare.get('abdeckung'))} |"
        )
    return [*lines, ""]


def _prior_text(prior: dict[str, Any] | None) -> list[str]:
    if not prior or prior.get("status") != "gemessen":
        return []
    period = (
        " Das Vorwissen zählt nur Fundmeldungen aus den Jahren vor der Beobachtung, "
        "damit die Prüfbilder nicht in ihr eigenes Vorwissen eingehen."
        if prior.get("zeitraum") == "vorjahre"
        else ""
    )
    lines = [
        "### Wirkung des Vorwissens",
        "",
        f"Gewicht {_fmt(prior['gewicht'], 2)}, gewählt auf "
        f"{prior['eintraege_kalibrierteil']} Bildern des Kalibrierteils mit Fundort. "
        f"Verglichen auf {prior['eintraege_pruefteil']} Bildern des Prüfteils mit Fundort."
        + period,
        "",
        "| Variante | Top-1 | 95-%-Intervall | Top-5 | Abdeckung 90 % | Größe 90 % |",
        "|---|---|---|---|---|---|",
    ]
    for name in ("ohne", "mit"):
        block = prior[name]
        ninety = block["mengen"].get("90", {})
        lines.append(
            f"| {name} Vorwissen | {_fmt(block['top1'])} | {_ci(block.get('top1_ki'))} | "
            f"{_fmt(block['top5'])} | {_fmt(ninety.get('abdeckung'))} | "
            f"{_fmt(ninety.get('mittlere_groesse'), 2)} |"
        )
    lines.append("")
    if prior["mit"].get("mengen_vergleich"):
        lines += ["Mit Vorwissen.", "", *_comparison_text(prior["mit"])]
    return lines


def _capture_text(v: dict[str, Any]) -> list[str]:
    classes = v["klassen"]
    lines = [
        "## Bildzuordnung",
        "",
        f"Prüfteil {v['anzahl']['pruefteil']} Bilder.",
        "",
        "| Kennzahl | Wert | 95-%-Intervall |",
        "|---|---|---|",
        f"| Genauigkeit | {_fmt(v['genauigkeit'])} | {_ci(v.get('genauigkeit_ki'))} |",
        f"| Makro-F1 | {_fmt(v['makro_f1'])} | |",
        f"| ECE | {_fmt(v['ece'])} | |",
        "",
        "### Verwechslungsmatrix",
        "",
        "Zeilen nennen die richtige Klasse, Spalten die vorhergesagte.",
        "",
        "| richtig | " + " | ".join(classes) + " |",
        "|---|" + "---|" * len(classes),
    ]
    for name, row in zip(classes, v["verwechslungsmatrix"], strict=True):
        lines.append(f"| {name} | " + " | ".join(str(n) for n in row) + " |")
    lines.append("")
    return lines


def _boxes_text(title: str, v: dict[str, Any]) -> list[str]:
    lines = [
        f"## {title}",
        "",
        f"Kalibrierteil {v['anzahl']['kalibrierteil']} Bilder, Prüfteil "
        f"{v['anzahl']['pruefteil']} Bilder. Die Schwelle {_fmt(v['schwelle'], 2)} stammt aus dem "
        "Kalibrierteil mit der besten F1.",
        "",
        "| IoU | richtig | falsch | verpasst | Präzision | Trefferquote | F1 | 95-%-Intervall F1 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for block in v["iou"].values():
        lines.append(
            f"| {_fmt(block['iou'], 1)} | {block['richtig']} | {block['falsch']} | "
            f"{block['verpasst']} | {_fmt(block['praezision'])} | {_fmt(block['trefferquote'])} | "
            f"{_fmt(block['f1'])} | {_ci(block.get('f1_ki'))} |"
        )
    lines += [
        "",
        f"Mittlerer absoluter Fehler der Zahl je Bild {_fmt(v['mae_anzahl'], 2)} "
        f"(95-%-Intervall {_ci(v.get('mae_anzahl_ki'))}) bei im Mittel "
        f"{_fmt(v['mittlere_anzahl'], 1)} Objekten je Bild.",
        "",
    ]
    return lines


def _structure_text(v: dict[str, Any]) -> list[str]:
    runtime = v["sekunden_je_megapixel"]
    lines = [
        "## Strukturanalyse",
        "",
        "Das ist eine qualitative Prüfung der Stabilität und keine Genauigkeit. Verglichen werden "
        "die Clusterkarten desselben Bildes mit verschiedenen Startwerten und mit dem gespiegelten "
        "Bild (Adjusted Rand Index, 1 heißt gleiche Zerlegung).",
        "",
        "| Kennzahl | Wert |",
        "|---|---|",
        f"| Bilder | {v['bilder']} |",
        f"| ARI über Startwerte, Mittel | {_fmt(v['ari_startwerte_mittel'])} |",
        f"| ARI über Startwerte, kleinster | {_fmt(v['ari_startwerte_min'])} |",
        f"| ARI gespiegelt, Mittel | {_fmt(v['ari_gespiegelt_mittel'])} |",
        f"| ARI gespiegelt, kleinster | {_fmt(v['ari_gespiegelt_min'])} |",
        f"| Sekunden je Megapixel, Median | {_fmt((runtime['median_ms'] or 0) / 1000, 2)} |",
        f"| Sekunden je Megapixel, 90. Perzentil | {_fmt((runtime['p90_ms'] or 0) / 1000, 2)} |",
        "",
    ]
    return lines


def _summary_text(v: dict[str, Any]) -> list[str]:
    lines = [
        "## Beschreibung",
        "",
        f"{v['pakete']} Belegpakete mit zusammen {v['saetze']} erzeugten Sätzen.",
        "",
        "| Kennzahl | Wert |",
        "|---|---|",
        f"| Belegquote der Sätze | {_fmt(v['belegquote'])} |",
        f"| Namenstreue | {_fmt(v['namenstreue'])} |",
        f"| Zahlentreue | {_fmt(v['zahlentreue'])} |",
        "| Pakete ohne verbotene Aussage in belegten Sätzen | "
        f"{_fmt(v['ohne_verbotene_aussage'])} |",
        f"| fester Hinweis richtig gesetzt | {_fmt(v['fester_hinweis_richtig'])} |",
        f"| erwartete Belege genannt | {_fmt(v['erwartete_belege_genannt'])} |",
        "| Fassung der Satzprüfung | "
        f"{', '.join(str(c) for c in v.get('pruefung', [])) or 'nicht erfasst'} |",
        "",
        "| Fall | ohne verbotene Aussage |",
        "|---|---|",
    ]
    lines += [f"| {k} | {_fmt(val)} |" for k, val in v["ohne_verbotene_aussage_je_fall"].items()]
    if v["befunde"]:
        lines += ["", "| Befund der Prüfung | Sätze |", "|---|---|"]
        lines += [f"| `{k}` | {n} |" for k, n in v["befunde"].items()]
    lines.append("")
    return lines


def _runtime_text(values: dict[str, Any], workflow: str) -> list[str]:
    runtime = values["laufzeit"]
    # Ein Auftrag der Beschreibung ist ein Belegpaket, in allen anderen Abläufen ein Foto.
    rate, unit = ("Pakete", "Pakete") if workflow == "beschreibung" else ("Bilder", "Fotos")
    lines = [
        "## Laufzeit und Kosten",
        "",
        f"| Gerät | Aufträge | Median ms | 90. Perzentil ms | {rate} je Stunde und Worker |",
        "|---|---|---|---|---|",
    ]
    for device, block in runtime["je_geraet"].items():
        lines.append(
            f"| {device} | {block['auftraege']} | {_fmt(block['median_ms'], 1)} | "
            f"{_fmt(block['p90_ms'], 1)} | {_fmt(block['durchsatz_je_stunde'], 0)} |"
        )
    cost = runtime["kosten_je_100_eur"]
    lines += [
        "",
        f"Kosten je 100 {unit} "
        f"{_fmt(cost, 2) + ' Euro' if cost is not None else 'nicht bestimmt'}. "
        f"{runtime['kosten_hinweis']}.",
        "",
    ]
    return lines


def markdown(run: ValidationRun, dataset: Dataset | None) -> str:
    values = run.metrics
    config = run.config
    head = [
        f"# Validierungslauf {run.workflow}",
        "",
        f"Dieser Lauf ist {kind_of_check(run)}.",
        "",
        "| Angabe | Wert |",
        "|---|---|",
        f"| Lauf | `{run.id}` |",
        f"| Prüfsatz | `{dataset.slug if dataset else 'entfernt'}` in Version "
        f"{dataset.version if dataset else 'unbekannt'} |",
        f"| Konfiguration | `{run.config_version}`, {config.get('reason', '')} |",
        f"| Startwert | {config.get('seed')} |",
        f"| Modelle | {', '.join(values.get('modelle', [])) or 'keine'} |",
        f"| Geräte | {', '.join(values['laufzeit']['je_geraet']) or 'keine'} |",
        f"| Codeversion | {run.code_version} |",
        f"| Ergebnisse | {values['ergebnisse']}, davon fehlgeschlagene Aufträge "
        f"{values['fehlgeschlagen']} |",
        f"| Abgeschlossen | {run.finished_at:%d.%m.%Y %H:%M} UTC |"
        if run.finished_at
        else "| Abgeschlossen | offen |",
        "",
    ]
    v = values["kennzahlen"]
    body: list[str]
    if run.workflow == "artbestimmung":
        body = _species_text(v)
    elif run.workflow == "bildzuordnung":
        body = _capture_text(v)
    elif run.workflow == "kronen":
        body = _boxes_text("Kronenerkennung", v)
    elif run.workflow == "blueten":
        body = _boxes_text("Blütenzählung", v)
    elif run.workflow == "struktur":
        body = _structure_text(v)
    else:
        body = _summary_text(v)
    return "\n".join(head + body + _runtime_text(values, run.workflow))


def provenance(run: ValidationRun, dataset: Dataset | None) -> dict[str, Any]:
    """Herkunft eines Laufs. Ein abgelegter Bericht nennt damit Prüfsatz, Version und Geräte."""
    return {
        "lauf": str(run.id),
        "ablauf": run.workflow,
        "art_der_pruefung": kind_of_check(run),
        "simulator": simulated(run),
        "pruefsatz": dataset.slug if dataset else None,
        "pruefsatz_version": dataset.version if dataset else None,
        "pruefsatz_art": dataset.kind.value if dataset else None,
        "konfiguration": run.config_version,
        "startwert": (run.config or {}).get("seed"),
        "modelle": (run.metrics or {}).get("modelle", []),
        "geraete": sorted((run.metrics or {}).get("laufzeit", {}).get("je_geraet", {})),
        "codeversion": run.code_version,
        "begonnen": run.started_at.isoformat() if run.started_at else None,
        "abgeschlossen": run.finished_at.isoformat() if run.finished_at else None,
    }


def write(run: ValidationRun, dataset: Dataset | None, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    if run.workflow == "artbestimmung":
        for name, svg in species_charts(run.metrics["kennzahlen"]).items():
            (folder / name).write_text(svg, encoding="utf-8")
    (folder / "kennzahlen.json").write_text(
        json.dumps(run.metrics, ensure_ascii=False, indent=1, default=str) + "\n",
        encoding="utf-8",
    )
    (folder / "lauf.json").write_text(
        json.dumps(provenance(run, dataset), ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )
    path = folder / "bericht.md"
    path.write_text(markdown(run, dataset), encoding="utf-8")
    return path


def compare(runs: Sequence[tuple[ValidationRun, Dataset | None]]) -> str:
    """Vergleich mehrerer Läufe desselben Ablaufs in einer Tabelle."""
    rows: list[tuple[str, list[str]]] = []

    def add(label: str, getter: Any) -> None:
        cells = []
        for run, _ in runs:
            try:
                cells.append(_fmt(getter(run.metrics["kennzahlen"])))
            except (KeyError, TypeError):
                cells.append("nicht bestimmt")
        rows.append((label, cells))

    workflow = runs[0][0].workflow if runs else ""
    if workflow == "artbestimmung":
        add("Top-1", lambda v: v["top1"])
        add("Top-5", lambda v: v["top5"])
        add("ECE nach der Kalibrierung", lambda v: v["ece_nachher"])
        add("Abdeckung 90 %", lambda v: v["mengen"]["90"]["abdeckung"])
        add("mittlere Größe 90 %", lambda v: v["mengen"]["90"]["mittlere_groesse"])
    elif workflow == "bildzuordnung":
        add("Genauigkeit", lambda v: v["genauigkeit"])
        add("Makro-F1", lambda v: v["makro_f1"])
    elif workflow in ("kronen", "blueten"):
        add("F1 bei IoU 0,5", lambda v: v["iou"]["0.5"]["f1"])
        add("F1 bei IoU 0,4", lambda v: v["iou"]["0.4"]["f1"])
        add("MAE der Zahl", lambda v: v["mae_anzahl"])
    elif workflow == "struktur":
        add("ARI über Startwerte", lambda v: v["ari_startwerte_mittel"])
        add("ARI gespiegelt", lambda v: v["ari_gespiegelt_mittel"])
    else:
        add("Belegquote", lambda v: v["belegquote"])
        add("ohne verbotene Aussage", lambda v: v["ohne_verbotene_aussage"])
    header = "| Kennzahl | " + " | ".join(f"`{r.config_version}`" for r, _ in runs) + " |"
    lines = [
        f"# Vergleich der Konfigurationen für {workflow}",
        "",
        "| Lauf | Prüfsatz | Art der Prüfung |",
        "|---|---|---|",
    ]
    lines += [
        f"| `{r.id}` | `{d.slug if d else 'entfernt'}` {d.version if d else ''} | "
        f"{kind_of_check(r)} |"
        for r, d in runs
    ]
    lines += ["", header, "|---|" + "---|" * len(runs)]
    lines += [f"| {label} | " + " | ".join(cells) + " |" for label, cells in rows]
    return "\n".join(lines) + "\n"
