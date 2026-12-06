"""Datenblätter der Prüfsätze in `docs/validierung/pruefsaetze/`.

Die Abschnitte zu Herkunft, Auswahl, Verzerrungen und Trainingsrisiko stehen hier als Text.
Die Zahlen kommen aus dem gebauten Manifest, damit das Datenblatt nie von ihm abweicht.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from feldblick.validation.manifest import Manifest
from feldblick.validation.sets.common import Context

TEXTS: dict[str, dict[str, str]] = {
    "pflanzen-de-2026": {
        "zweck": "Artbestimmung und ihre Kalibrierung an Fotos von Gefäßpflanzen aus Deutschland.",
        "herkunft": (
            "Forschungstaugliche Beobachtungen von iNaturalist, wie GBIF sie als Datensatz "
            "doi:10.15468/ab3s5x veröffentlicht. Die Fotos liegen bei iNaturalist im offenen "
            "Datenbestand und werden in der Größe `medium` (längste Kante 500 Pixel) geladen."
        ),
        "auswahl": (
            "Die 150 Arten mit den meisten Nachweisen der Kandidatenliste `gefaesspflanzen-de`. "
            "Je Art bis zu 20 Nachweise aus Deutschland mit Beobachtungsdatum ab 01.01.2026, "
            "sortiert nach GBIF-Kennung, höchstens drei je beobachtender Person und ein Foto je "
            "Nachweis. Nachweis und Foto müssen jeweils CC0 1.0 oder CC BY 4.0 tragen. Bilder mit "
            "einem Wahrnehmungs-Hash im Abstand bis 6 Bit gelten als Doppel, es bleibt das erste. "
            "Die Aufteilung ist je Art geschichtet, 40 Prozent Kalibrierung und 60 Prozent "
            "Prüfung, mit festem Startwert."
        ),
        "verzerrungen": (
            "Forschungstauglich heißt, dass mindestens zwei Drittel der Bestimmenden auf "
            "iNaturalist übereinstimmen. Das ist keine Bestimmung durch Fachleute, Fehler im "
            "Label sind möglich. Die Fotos zeigen meist auffällige Merkmale wie Blüten und "
            "stammen vor allem aus Städten und ihrer Umgebung. Nahaufnahmen überwiegen, "
            "Draufsichten auf Probeflächen fehlen fast ganz. Häufige Arten sind bevorzugt, "
            "seltene und schwer bestimmbare Arten fehlen. Die Beobachtungen liegen in den "
            "Monaten, in denen 2026 schon beobachtet wurde, späte Blüher sind daher seltener."
        ),
        "training": (
            "Die Beobachtungen stammen von 2026. Die Trainingsdaten von BioCLIP 2 und BioCLIP "
            "2.5 (TreeOfLife-200M) beruhen auf einem Abzug von GBIF vom 01.05.2024. Ein Abgleich "
            "über die Kennungen der Beobachtungen und Fotos fand kein Foto des Satzes im Katalog "
            "(`docs/validierung/datenueberschneidung.md`). Grenzen bleiben. Ein Foto kann "
            "älter sein als das angegebene Datum, dieselbe Person kann dieselbe Pflanze früher "
            "schon hochgeladen haben, und Stil und Motivwahl der Fotos gleichen den "
            "Trainingsdaten stark. Die Messung schätzt daher die Leistung auf ähnlichen Fotos, "
            "nicht auf Draufsichten aus Erhebungen."
        ),
    },
    "baumkronen-neon": {
        "zweck": "Kronenerkennung und Kronenzählung in Luftbildern.",
        "herkunft": (
            "Prüfteil des NeonTreeEvaluation-Benchmarks (Weinstein und andere, Zenodo "
            "doi:10.5281/zenodo.5914554, Version 0.2.2, CC BY 4.0). Die RGB-Kacheln mit 10 cm "
            "Bodenauflösung werden einzeln über HTTP-Range-Anfragen aus `evaluation.zip` "
            "gelesen, die Rahmen der Kronen kommen aus `annotations.zip`."
        ),
        "auswahl": (
            "Alle RGB-Kacheln mit Annotation. Die Aufteilung ist je NEON-Standort geschichtet, "
            "40 Prozent Kalibrierung und 60 Prozent Prüfung, mit festem Startwert."
        ),
        "verzerrungen": (
            "Die Kacheln stammen von Standorten des NEON-Netzes in den USA mit dortigen "
            "Waldtypen, Sensoren und Flughöhen. Mitteleuropäische Mischwälder, Streuobst und "
            "Hecken fehlen. Die Rahmen sind von Hand gezogen, bei dichten Beständen "
            "unterscheiden sich Annotierende deutlich."
        ),
        "training": (
            "Das genutzte Kronenmodell (DeepForest) stammt aus derselben Arbeitsgruppe und ist "
            "an NEON-Daten derselben Standorte trainiert. Die Auswertekacheln sind laut "
            "Benchmark vom Training getrennt, Standorte und Sensoren sind aber gleich. Die "
            "Messung überschätzt deshalb die Leistung auf Luftbildern aus Deutschland."
        ),
    },
    "blueten-ewd": {
        "zweck": "Blütenzählung in Draufsichten auf etwa einen Quadratmeter Vegetation.",
        "herkunft": (
            "Eindhoven Wildflower Dataset (doi:10.34894/U4VQJ6, DataverseNL, CC BY 4.0) mit "
            "Rahmen um jede Blüte oder jeden Blütenstand und dem Artnamen. Die Fotos sind "
            "senkrecht von oben aufgenommen und decken etwa einen Quadratmeter ab."
        ),
        "auswahl": (
            "Aus den Landschaftstypen Grünland, Acker und Straßenrand je eine feste Zahl von "
            "Fotos, nach Dateiname sortiert und mit festem Startwert gezogen. Die Aufteilung ist "
            "je Landschaftstyp geschichtet, 40 Prozent Kalibrierung und 60 Prozent Prüfung."
        ),
        "verzerrungen": (
            "Alle Fotos stammen aus der Umgebung einer Stadt in den Niederlanden, aus einem "
            "Frühjahr und Sommer. Die Annotation zählt Blütenstände von Korbblütlern als eine "
            "Blüte, kleine und verdeckte Blüten fehlen oft. Die Rahmen sind für eine "
            "Artbestimmung gezogen, nicht als vollständige Zählung gedacht."
        ),
        "training": (
            "Die offenen Erkennungsmodelle (OWLv2, Grounding DINO) sind auf großen allgemeinen "
            "Bildsammlungen trainiert. Ob Fotos dieses Satzes darin vorkommen, ist nicht "
            "bekannt. Der Satz wurde 2024 veröffentlicht, nach dem Training von OWLv2."
        ),
    },
    "aufnahmearten": {
        "zweck": (
            "Bildzuordnung in Nahaufnahme, Draufsicht, Schrägaufnahme, Landschaft und Luftbild."
        ),
        "herkunft": (
            "Nahaufnahmen aus Satz 1, Draufsichten aus dem Eindhoven Wildflower Dataset (andere "
            "Landschaftstypen als in Satz 4), Luftbilder aus Satz 2, Schrägaufnahmen und "
            "Landschaften aus Kategorien von Wikimedia Commons mit offener Lizenz."
        ),
        "auswahl": (
            "Je Klasse Kandidaten aus den genannten Quellen. Das Label kommt aus der Quelle "
            "oder Kategorie und wurde in einer Sichtprüfung auf Übersichtsbildern bestätigt, "
            "geändert oder verworfen. Die Entscheidungen stehen in `sichtpruefung.json`. Die "
            "Labels sind vorläufig, bis eine Fachperson sie bestätigt."
        ),
        "verzerrungen": (
            "Die Grenze zwischen Schrägaufnahme und Landschaft ist fließend. Bilder aus Commons "
            "sind oft sorgfältig gestaltet und zeigen mehr Himmel als Fotos aus Erhebungen. "
            "Draufsichten stammen alle aus einer Quelle mit gleicher Kamera."
        ),
        "training": (
            "SigLIP 2 ist auf Bildern aus dem Netz trainiert. Fotos aus Commons können darin "
            "vorkommen. Für die Zuordnung ohne eigenes Training ist das ein geringes Risiko, "
            "weil die Klassen nicht als Labels gelernt wurden."
        ),
    },
    "belegpakete": {
        "zweck": "Prüfung der ökologischen Beschreibung gegen Belegpakete.",
        "herkunft": (
            "Im Code erzeugte Belegpakete im Format der Beschreibung mit Taxa, Zählungen, "
            "Dichten, Landbedeckung, Schutzgebieten, Gefährdung und Interaktionen. Namen und "
            "Zahlen sind erfunden oder aus der Kandidatenliste genommen und beschreiben keinen "
            "realen Ort."
        ),
        "auswahl": (
            "Feste Fälle mit erwarteten und verbotenen Aussagen, darunter vollständige Pakete, "
            "fehlende Belege, widersprüchliche Angaben, nur vorgeschlagene Arten, Gefährdung "
            "mit Quelle und eine eingeschleuste Anweisung. Startwert und Fallliste stehen im "
            "Manifest."
        ),
        "verzerrungen": (
            "Die Pakete sind kürzer und regelmäßiger als echte. Sie prüfen die Regeln der "
            "Belegprüfung, nicht den Stil der Texte."
        ),
        "training": "Die Pakete sind neu erzeugt und können in keinem Training vorkommen.",
    },
}


def _table(rows: list[tuple[str, Any]]) -> str:
    lines = ["| Angabe | Wert |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in rows]
    return "\n".join(lines)


def _value(value: Any) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{k} {v}" for k, v in value.items()) or "keine"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)


def _sighting(manifest: Manifest) -> str:
    """Satz zur Sichtung der Labels, wenn eine übernommen wurde."""
    done = manifest.counts.get("sichtung")
    if not isinstance(done, dict):
        return ""
    day = datetime.fromisoformat(str(done["datum"])).strftime("%d.%m.%Y")
    sighted, changed, still_open = (int(done[k]) for k in ("gesichtet", "geaendert", "vorlaeufig"))
    return (
        f" Am {day} {'wurde' if sighted == 1 else 'wurden'} {_labels(sighted)} gesichtet "
        f"({done['herkunft']}), davon {changed} geändert. {_labels(still_open)} "
        f"{'ist' if still_open == 1 else 'sind'} noch vorläufig."
    )


def _labels(count: int) -> str:
    return f"{count} Label" if count == 1 else f"{count} Labels"


def render(manifest: Manifest) -> str:
    texts = TEXTS[manifest.slug]
    splits = manifest.splits()
    rows = [
        ("Einträge", len(manifest.entries)),
        ("Kalibrierteil", splits["kalibrierung"]),
        ("Prüfteil", splits["pruefung"]),
        ("Gebaut", f"{manifest.built_at:%d.%m.%Y %H:%M} UTC"),
        ("Startwert", manifest.seed),
        ("Codeversion", manifest.code_version),
    ]
    rows += [(key.replace("_", " "), _value(value)) for key, value in manifest.counts.items()]
    licenses = "\n".join(f"| {code} | {count} |" for code, count in manifest.licenses().items())
    sources = "\n".join(
        f"- {s.name}. Lizenz {s.license}. Zitiert als „{s.citation.rstrip('.')}“."
        for s in manifest.sources
    )
    return "\n".join(
        [
            f"# Datenblatt {manifest.name}",
            "",
            f"Kennung `{manifest.slug}`, Manifest "
            f"`daten/pruefsaetze/{manifest.slug}/manifest.json`.",
            "",
            "## Zweck",
            "",
            texts["zweck"],
            "",
            "## Herkunft",
            "",
            texts["herkunft"],
            "",
            sources,
            "",
            "## Auswahlverfahren",
            "",
            texts["auswahl"] + _sighting(manifest),
            "",
            "## Zahlen des gebauten Satzes",
            "",
            _table(rows),
            "",
            "## Lizenzverteilung",
            "",
            "| Lizenz | Einträge |",
            "|---|---|",
            licenses or "| keine | 0 |",
            "",
            "## Bekannte Verzerrungen",
            "",
            texts["verzerrungen"],
            "",
            "## Risiko, dass Bilder im Training der Modelle vorkamen",
            "",
            texts["training"],
            "",
        ]
    )


def write(manifest: Manifest, ctx: Context) -> None:
    target = ctx.datasheet(manifest.slug)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render(manifest), encoding="utf-8")
