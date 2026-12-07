"""CSV-Tabellen und GeoJSON-Ebenen eines Exports.

CSV-Dateien sind mit Komma getrennt, in UTF-8, mit Kopfzeile und Anführungszeichen nach
RFC 4180. Texte schreibt `feldblick.spreadsheet.cell`, Zahlen bleiben Zahlen. Die Zahl der
Datensätze einer Tabelle ist die Zahl der geschriebenen Zeilen, Umbrüche in einer Zelle zählen
nicht mit. GeoJSON-Dateien sind FeatureCollections in WGS84. Bei verallgemeinerten
Koordinaten stehen Probeflächen als Punkt in der Rasterzelle, Erkennungen und Kronen ohne
Geometrie.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any, NamedTuple

from feldblick import spreadsheet
from feldblick.db.models import DetectionKind
from feldblick.export.collect import Data, iso


class CsvTable(NamedTuple):
    body: bytes
    rows: int


def _csv(header: list[str], rows: list[list[Any]]) -> CsvTable:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow(spreadsheet.row(row))
    return CsvTable(buffer.getvalue().encode("utf-8"), len(rows))


def _place(place: Any) -> list[Any]:
    if place is None:
        return [None, None, None, False]
    return [
        round(place.lon, 6),
        round(place.lat, 6),
        round(place.uncertainty_m, 1) if place.uncertainty_m else None,
        place.generalized,
    ]


def photos_csv(data: Data, photo_files: dict[Any, str]) -> CsvTable:
    codes = {p.plot.id: p.plot.code for p in data.plots}
    rows = []
    for item in data.photos:
        photo = item.photo
        rows.append(
            [
                photo.id,
                photo.sha256,
                photo.file_name,
                iso(photo.captured_at),
                *_place(item.place),
                photo.survey_id,
                photo.plot_id,
                codes.get(photo.plot_id) if photo.plot_id else None,
                photo.capture_kind.value if photo.capture_kind else None,
                photo.capture_kind_source.value if photo.capture_kind_source else None,
                photo.license,
                photo.creator,
                photo.status.value,
                photo_files.get(photo.id),
            ]
        )
    return _csv(
        [
            "foto_id",
            "sha256",
            "dateiname",
            "aufnahmezeit",
            "laenge",
            "breite",
            "unsicherheit_m",
            "verallgemeinert",
            "erhebung_id",
            "probeflaeche_id",
            "probeflaeche",
            "aufnahmeart",
            "aufnahmeart_quelle",
            "lizenz",
            "urheber",
            "status",
            "datei",
        ],
        rows,
    )


def identifications_csv(data: Data) -> CsvTable:
    rows = []
    for entry in data.identifications:
        row, taxon = entry.row, entry.taxon
        members = set(row.prediction_set)
        names = [c.get("name", "") for c in row.candidates if c.get("taxon_key") in members]
        review = entry.review
        rows.append(
            [
                row.id,
                row.photo_id,
                row.status.value,
                entry.confirmed,
                taxon.scientific_name if taxon else None,
                taxon.rank if taxon else None,
                taxon.gbif_key if taxon else None,
                taxon.name_de if taxon else None,
                row.top_probability,
                " | ".join(names),
                row.set_level,
                row.prior_used,
                row.model,
                row.model_revision,
                row.code_version,
                row.seed,
                " | ".join(str(r) for r in row.review_reasons),
                iso(review.second_at or review.created_at) if review else None,
                iso(row.created_at),
            ]
        )
    return _csv(
        [
            "bestimmung_id",
            "foto_id",
            "status",
            "bestaetigt",
            "taxon",
            "rang",
            "gbif_key",
            "name_de",
            "wahrscheinlichkeit",
            "vorhersagemenge",
            "niveau",
            "vorwissen",
            "modell",
            "revision",
            "codeversion",
            "startwert",
            "pruefgruende",
            "begutachtet_am",
            "erzeugt_am",
        ],
        rows,
    )


def counts_csv(data: Data) -> CsvTable:
    from feldblick.server.routes.counts import group_texts

    rows = [
        [
            row.id,
            row.photo_id,
            row.object_set,
            row.group_name,
            group_texts(row.object_set, row.group_name)["de"],
            row.detections,
            round(row.expected, 4),
            row.lower,
            row.upper,
            row.level,
            row.method,
            row.calibrated,
            row.display_threshold,
            row.model,
            row.model_revision,
            row.code_version,
            row.seed,
            iso(row.created_at),
        ]
        for row in data.counts
    ]
    return _csv(
        [
            "zaehlung_id",
            "foto_id",
            "objektsatz",
            "gruppe",
            "bezeichnung",
            "erkennungen",
            "erwartung",
            "untergrenze",
            "obergrenze",
            "niveau",
            "verfahren",
            "kalibriert",
            "anzeigeschwelle",
            "modell",
            "revision",
            "codeversion",
            "startwert",
            "erzeugt_am",
        ],
        rows,
    )


def densities_csv(data: Data) -> CsvTable:
    codes = {p.plot.id: p.plot.code for p in data.plots}
    rows = []
    for entry in data.densities:
        base = [
            "probeflaeche" if entry["level"] == "plot" else "erhebung",
            entry["survey_id"],
            codes.get(entry["plot_id"]) if entry["plot_id"] else None,
            entry["object_set"],
            entry["group"],
            entry["label"]["de"],
        ]
        if entry["level"] == "plot":
            rows.append(
                [
                    *base,
                    entry["count"],
                    entry["area_m2"],
                    entry["density"],
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    " | ".join(entry["models"]),
                ]
            )
            continue
        estimate = entry["density"] or {}
        total = entry["extrapolation"] or {}
        rows.append(
            [
                *base,
                None,
                None,
                estimate.get("mean"),
                estimate.get("lower"),
                estimate.get("upper"),
                estimate.get("level"),
                estimate.get("method"),
                total.get("total"),
                total.get("lower"),
                total.get("upper"),
                " ".join(a["de"] for a in entry["assumptions"]),
                " | ".join(entry["models"]),
            ]
        )
    return _csv(
        [
            "ebene",
            "erhebung_id",
            "probeflaeche",
            "objektsatz",
            "gruppe",
            "bezeichnung",
            "anzahl",
            "flaeche_m2",
            "dichte_je_m2",
            "untergrenze",
            "obergrenze",
            "niveau",
            "verfahren",
            "hochrechnung",
            "hochrechnung_unten",
            "hochrechnung_oben",
            "annahmen",
            "modelle",
        ],
        rows,
    )


def cover_csv(data: Data) -> CsvTable:
    codes = {p.plot.id: p.plot.code for p in data.plots}
    rows = [
        [
            codes.get(entry["plot_id"]),
            entry["key"],
            entry["label"]["de"],
            entry["scientific_name"],
            round(entry["share"] * 100, 4),
            entry["photos"],
        ]
        for entry in data.cover
    ]
    return _csv(
        ["probeflaeche", "klasse", "bezeichnung", "wissenschaftlicher_name", "prozent", "fotos"],
        rows,
    )


def csv_files(data: Data, photo_files: dict[Any, str]) -> list[tuple[str, CsvTable]]:
    return [
        ("fotos.csv", photos_csv(data, photo_files)),
        ("bestimmungen.csv", identifications_csv(data)),
        ("zaehlungen.csv", counts_csv(data)),
        ("dichten.csv", densities_csv(data)),
        ("deckung.csv", cover_csv(data)),
    ]


# --- GeoJSON ----------------------------------------------------------------------------


def _collection(features: list[dict[str, Any]]) -> bytes:
    body = {"type": "FeatureCollection", "features": features}
    return (json.dumps(body, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode()


def _point(place: Any) -> dict[str, Any] | None:
    if place is None:
        return None
    return {"type": "Point", "coordinates": [round(place.lon, 6), round(place.lat, 6)]}


def plots_geojson(data: Data) -> bytes:
    features = [
        {
            "type": "Feature",
            "id": str(item.plot.id),
            "geometry": item.geojson or _point(item.place),
            "properties": {
                "erhebung_id": str(item.plot.survey_id),
                "code": item.plot.code,
                "flaeche_m2": round(item.plot.area_m2, 4),
                "herkunft": item.plot.origin.value,
                "verallgemeinert": item.place.generalized,
                "unsicherheit_m": item.place.uncertainty_m if item.place.generalized else None,
            },
        }
        for item in data.plots
    ]
    return _collection(features)


def photos_geojson(data: Data) -> bytes:
    features = [
        {
            "type": "Feature",
            "id": str(item.photo.id),
            "geometry": _point(item.place),
            "properties": {
                "aufnahmezeit": iso(item.photo.captured_at),
                "aufnahmeart": (item.photo.capture_kind.value if item.photo.capture_kind else None),
                "probeflaeche_id": str(item.photo.plot_id) if item.photo.plot_id else None,
                "lizenz": item.photo.license,
                "urheber": item.photo.creator,
                "unsicherheit_m": item.place.uncertainty_m if item.place else None,
                "verallgemeinert": bool(item.place and item.place.generalized),
            },
        }
        for item in data.photos
        if item.place is not None
    ]
    return _collection(features)


def _shapes(data: Data, crowns: bool) -> bytes:
    features = []
    for shape in data.shapes:
        detection = shape.detection
        if (detection.kind is DetectionKind.CROWN) != crowns:
            continue
        features.append(
            {
                "type": "Feature",
                "id": str(detection.id),
                "geometry": shape.geojson,
                "properties": {
                    "foto_id": str(detection.photo_id),
                    "art": detection.kind.value,
                    "bezeichnung": detection.label,
                    "objektsatz": detection.object_set,
                    "gruppe": detection.group_name,
                    "wahrscheinlichkeit": detection.probability,
                    "bewertung": detection.score,
                    "flaeche_m2": detection.area_m2,
                    "herkunft": detection.origin.value,
                    "status": detection.status.value,
                    "modell": detection.model,
                    "revision": detection.model_revision,
                    "bildrahmen": detection.bbox,
                },
            }
        )
    return _collection(features)


def geojson_files(data: Data) -> list[tuple[str, bytes]]:
    return [
        ("probeflaechen.geojson", plots_geojson(data)),
        ("fotos.geojson", photos_geojson(data)),
        ("erkennungen.geojson", _shapes(data, crowns=False)),
        ("kronen.geojson", _shapes(data, crowns=True)),
    ]
