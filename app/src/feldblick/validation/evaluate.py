"""Auswertung eines Validierungslaufs je Arbeitsablauf.

Die Funktionen arbeiten auf einfachen Zeilen und sind ohne Datenbank prüfbar. Temperatur,
Konformitätsschwellen, Gewicht des Vorwissens und Schwellen der Erkennung werden nur auf dem
Kalibrierteil gewählt. Alle berichteten Kennzahlen stammen aus dem Prüfteil.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import astuple, dataclass, field
from typing import Any

import numpy as np

from feldblick.analysis import uncertainty
from feldblick.validation import metrics
from feldblick.validation.split import CALIBRATION, TEST

CAPTURE_CLASSES = ("CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL")
THRESHOLDS = tuple(round(0.05 * i, 2) for i in range(1, 20))
HEADLINE_LEVEL = 0.9
# Anteil des Kalibrierteils, auf dem RAPS seinen Aufschlag abstimmt.
RAPS_TUNING_SHARE = 0.3
# Fehlerbeispiele je Lauf für die Galerie. Die sichersten Fehler zuerst, weil sie am meisten
# über das Modell verraten.
ERROR_LIMIT = 24
ERROR_FIELDS = ("eintrag", "erwartet", "vorhergesagt", "wahrscheinlichkeit", "in_menge")


@dataclass
class Row:
    external_id: str
    split: str
    expected: dict[str, Any]
    predicted: dict[str, Any]
    runtime_s: float | None = None
    device: str | None = None
    gpu_s: float = 0.0
    variant: str = "basis"


@dataclass
class Taxonomy:
    """Name, Gattung und Familie je GBIF-Schlüssel für Treffer auf höherer Rangstufe, dazu die
    Zahl der Fundmeldungen je Art aus der Kandidatenliste."""

    names: dict[int, str] = field(default_factory=dict)
    genus: dict[int, str | None] = field(default_factory=dict)
    family: dict[int, str | None] = field(default_factory=dict)
    occurrences: dict[int, int] = field(default_factory=dict)


def _round(value: float, digits: int = 4) -> float | None:
    return None if value is None or math.isnan(value) else round(float(value), digits)


def _ci(values: Sequence[float | bool]) -> dict[str, float | None]:
    interval = metrics.proportion_interval(values)
    return {k: _round(v) for k, v in interval.items()}


def _parts(rows: Sequence[Row]) -> tuple[list[Row], list[Row]]:
    return [r for r in rows if r.split == CALIBRATION], [r for r in rows if r.split == TEST]


# --- Artbestimmung -------------------------------------------------------------------------


def _species_arrays(row: Row) -> tuple[list[int], np.ndarray, int]:
    keys = [int(k) for k in row.predicted["keys"]]
    logits = np.asarray(row.predicted["werte"], dtype=float)
    truth = int(row.expected["taxon_key"])
    return keys, logits, keys.index(truth) if truth in keys else -1


def _combine(probabilities: np.ndarray, prior: Sequence[float], weight: float) -> np.ndarray:
    log = np.log(np.clip(probabilities, 1e-12, None)) + weight * np.log(
        np.clip(np.asarray(prior, dtype=float), 1e-12, None)
    )
    log -= log.max()
    weights = np.exp(log)
    return np.asarray(weights / weights.sum())


def _nll(probabilities: Sequence[np.ndarray], labels: Sequence[int]) -> float:
    values = [
        -math.log(max(p[y], 1e-12)) for p, y in zip(probabilities, labels, strict=True) if y >= 0
    ]
    return float(np.mean(values)) if values else math.inf


@dataclass(frozen=True)
class SetPart:
    """Wahrscheinlichkeiten, Index der richtigen Art und Kennung je Eintrag eines Teils."""

    probabilities: Sequence[np.ndarray]
    labels: Sequence[int]
    ids: Sequence[str]

    @property
    def us(self) -> list[float]:
        """Fester Zufallsanteil je Eintrag für die randomisierten Verfahren."""
        return [uncertainty.uniform_for(f"menge:{i}") for i in self.ids]

    def subset(self, picks: Sequence[int]) -> SetPart:
        return SetPart(
            [self.probabilities[i] for i in picks],
            [self.labels[i] for i in picks],
            [self.ids[i] for i in picks],
        )


def _tuning_split(part: SetPart) -> tuple[SetPart, SetPart]:
    """Teilt den Kalibrierteil fest nach Kennung in einen Abstimmteil für den Aufschlag von
    RAPS und den Rest für die Schwelle. So bleiben Abstimmung und Schwelle unabhängig."""
    tune = [
        i
        for i, key in enumerate(part.ids)
        if uncertainty.uniform_for(f"abstimmung:{key}") < RAPS_TUNING_SHARE
    ]
    chosen = set(tune)
    rest = [i for i in range(len(part.ids)) if i not in chosen]
    return part.subset(tune), part.subset(rest)


def _covered_ci(covered: Sequence[bool]) -> dict[str, Any]:
    return {"anzahl": len(covered), "abdeckung": _round(metrics.mean(covered)), "ki": _ci(covered)}


def _method_level(
    method: str,
    level: float,
    test: SetPart,
    cal: SetPart,
    penalty: uncertainty.Penalty,
    rare: Sequence[bool] | None,
) -> tuple[dict[str, Any], list[list[int]]]:
    """Kennzahlen eines Verfahrens auf einem Niveau und die Mengen des Prüfteils."""
    scores = [
        uncertainty.conformity_score(p, y, method, u, penalty)
        for p, y, u in zip(cal.probabilities, cal.labels, cal.us, strict=True)
    ]
    threshold = uncertainty.conformal_threshold(scores, level)
    us = test.us
    sets = [
        uncertainty.method_set(p, threshold, method, u, penalty)
        for p, u in zip(test.probabilities, us, strict=True)
    ]
    loose = [
        uncertainty.method_set(p, threshold, method, u, penalty, allow_empty=True)
        for p, u in zip(test.probabilities, us, strict=True)
    ]
    covered = [y >= 0 and y in s for s, y in zip(sets, test.labels, strict=True)]
    covered_loose = [y >= 0 and y in s for s, y in zip(loose, test.labels, strict=True)]
    sizes = [len(s) for s in sets]
    entry: dict[str, Any] = {
        "niveau": level,
        "schwelle": _round(threshold, 6) if math.isfinite(threshold) else None,
        "abdeckung": _round(metrics.mean(covered)),
        "abdeckung_ki": _ci(covered),
        # Erwartetes Band bei erlaubten leeren Mengen, 1 − α bis 1 − α + 1 / (n + 1).
        "band": [level, _round(level + 1 / (len(scores) + 1), 5)],
        "abdeckung_leer_erlaubt": _round(metrics.mean(covered_loose)),
        "abdeckung_leer_erlaubt_ki": _ci(covered_loose),
        "leere_mengen": _round(metrics.mean([not s for s in loose])),
        "mittlere_groesse": _round(float(np.mean(sizes)) if sizes else math.nan, 3),
        "median_groesse": _round(float(np.median(sizes)) if sizes else math.nan, 1),
        "einzelmengen": _round(metrics.mean([n == 1 for n in sizes])),
    }
    if rare is not None:
        entry["haeufige_arten"] = _covered_ci(
            [c for c, r in zip(covered, rare, strict=True) if not r]
        )
        entry["seltene_arten"] = _covered_ci([c for c, r in zip(covered, rare, strict=True) if r])
    return entry, sets


def _set_block(
    test: SetPart, cal: SetPart, levels: Sequence[float], rare: Sequence[bool] | None = None
) -> dict[str, Any]:
    """Vorhersagemengen aller Verfahren auf demselben Kalibrierteil (E-291).

    `mengen` enthält die Niveaus des Standards, `vergleich` alle Verfahren. RAPS stimmt seinen
    Aufschlag auf einem festen Teil des Kalibrierteils ab und bestimmt die Schwelle auf dem
    Rest, die anderen Verfahren nutzen den ganzen Kalibrierteil."""
    tune, rest = _tuning_split(cal)
    penalty = uncertainty.tune_penalty(tune.probabilities, tune.labels, HEADLINE_LEVEL, tune.us)
    comparison: dict[str, dict[str, Any]] = {}
    for method in uncertainty.METHODS:
        own_cal, own_penalty = (rest, penalty) if method == "raps" else (cal, uncertainty.Penalty())
        comparison[method] = {
            f"{round(level * 100)}": _method_level(method, level, test, own_cal, own_penalty, rare)[
                0
            ]
            for level in levels
        }
    return {
        "verfahren": uncertainty.STANDARD_METHOD,
        "mengen": comparison[uncertainty.STANDARD_METHOD],
        "vergleich": comparison,
        "raps": {
            "gewicht": penalty.weight,
            "ab_rang": penalty.from_rank,
            "abstimmteil": len(tune.ids),
            "kalibrierteil": len(rest.ids),
        },
    }


def _rare(keys: Sequence[int], taxonomy: Taxonomy) -> list[bool] | None:
    """Ob die richtige Art seltener gemeldet ist als der Median der Arten im Prüfteil."""
    if not taxonomy.occurrences:
        return None
    counts = {k: taxonomy.occurrences.get(k, 0) for k in set(keys)}
    median = float(np.median(list(counts.values())))
    return [counts[k] < median for k in keys]


def species(
    rows: Sequence[Row],
    taxonomy: Taxonomy,
    levels: Sequence[float],
    priors: dict[str, list[float]] | None = None,
    weights: Sequence[float] = (0.0, 0.25, 0.5, 0.75, 1.0),
) -> dict[str, Any]:
    cal, test = _parts(rows)
    cal_data = [_species_arrays(r) for r in cal]
    test_data = [_species_arrays(r) for r in test]
    temperature = uncertainty.fit_temperature([d[1] for d in cal_data], [d[2] for d in cal_data])
    raw = [uncertainty.softmax(d[1]) for d in test_data]
    calibrated = [uncertainty.softmax(d[1], temperature) for d in test_data]
    cal_calibrated = [uncertainty.softmax(d[1], temperature) for d in cal_data]
    labels = [d[2] for d in test_data]
    cal_labels = [d[2] for d in cal_data]
    order = [list(np.argsort(-p, kind="stable")) for p in calibrated]
    top1 = metrics.top_k(order, labels, 1)
    top5 = metrics.top_k(order, labels, 5)
    truth_keys = [int(r.expected["taxon_key"]) for r in test]
    top_keys = [d[0][o[0]] for d, o in zip(test_data, order, strict=True)]
    genus_hit = [
        bool(r.expected.get("gattung")) and taxonomy.genus.get(k) == r.expected.get("gattung")
        for r, k in zip(test, top_keys, strict=True)
    ]
    family_hit = [
        bool(r.expected.get("familie")) and taxonomy.family.get(k) == r.expected.get("familie")
        for r, k in zip(test, top_keys, strict=True)
    ]
    confidence_raw = [float(p.max()) for p in raw]
    confidence = [float(p.max()) for p in calibrated]
    before = metrics.expected_calibration_error(confidence_raw, top1)
    after = metrics.expected_calibration_error(confidence, top1)
    data = np.asarray(top1, dtype=float)
    conf = np.asarray(confidence, dtype=float)
    conf_raw = np.asarray(confidence_raw, dtype=float)

    def ece_of(picks: np.ndarray) -> float:
        return metrics.expected_calibration_error(conf[picks], data[picks].astype(bool)).ece

    def ece_raw_of(picks: np.ndarray) -> float:
        return metrics.expected_calibration_error(conf_raw[picks], data[picks].astype(bool)).ece

    result: dict[str, Any] = {
        "anzahl": {"kalibrierteil": len(cal), "pruefteil": len(test)},
        "nicht_unter_kandidaten": sum(1 for y in labels if y < 0),
        "temperatur": _round(temperature, 4),
        "top1": _round(metrics.mean(top1)),
        "top1_ki": _ci(top1),
        "top5": _round(metrics.mean(top5)),
        "top5_ki": _ci(top5),
        "top1_je_art": _round(metrics.per_class_mean(top1, truth_keys)),
        "top5_je_art": _round(metrics.per_class_mean(top5, truth_keys)),
        "gattung": _round(metrics.mean(genus_hit)),
        "familie": _round(metrics.mean(family_hit)),
        "ece_vorher": _round(before.ece),
        "ece_vorher_ki": {
            k: _round(v) for k, v in metrics.bootstrap(ece_raw_of, len(test)).items()
        },
        "ece_nachher": _round(after.ece),
        "ece_nachher_ki": {k: _round(v) for k, v in metrics.bootstrap(ece_of, len(test)).items()},
        "zuverlaessigkeit_vorher": before.bins,
        "zuverlaessigkeit_nachher": after.bins,
        "brier": _round(metrics.brier([p.tolist() for p in calibrated], labels)),
        "enthaltung": metrics.accuracy_coverage(confidence, top1),
        **_sets_of(
            _set_block(
                SetPart(calibrated, labels, [r.external_id for r in test]),
                SetPart(cal_calibrated, cal_labels, [r.external_id for r in cal]),
                levels,
                _rare(truth_keys, taxonomy),
            )
        ),
        "verwechslungen": metrics.confusions(
            [taxonomy.names.get(k, str(k)) for k in top_keys],
            [taxonomy.names.get(k, str(k)) for k in truth_keys],
        ),
    }
    names = taxonomy.names
    scores = [
        uncertainty.conformity_score(p, y) for p, y in zip(cal_calibrated, cal_labels, strict=True)
    ]
    threshold = uncertainty.conformal_threshold(scores, HEADLINE_LEVEL)
    sets = [uncertainty.method_set(p, threshold) for p in calibrated]
    in_set = [y >= 0 and y in s for s, y in zip(sets, labels, strict=True)]
    result["je_art"] = _per_species(truth_keys, top_keys, top1, top5, names)
    # Alle Fehler des Prüfteils für die Fehleranalyse, die stärksten zusätzlich für den Bericht.
    errors = [
        {
            "eintrag": r.external_id,
            "erwartet": names.get(t, str(t)),
            "vorhergesagt": names.get(k, str(k)),
            "erwartet_key": t,
            "vorhergesagt_key": k,
            "wahrscheinlichkeit": _round(c),
            "in_menge": bool(s),
            "menge": len(members),
        }
        for r, t, k, c, hit, s, members in zip(
            test, truth_keys, top_keys, confidence, top1, in_set, sets, strict=True
        )
        if not hit
    ]
    result["fehler_alle"] = errors
    result["fehler"] = [
        {k: v for k, v in e.items() if k in ERROR_FIELDS} for e in _strongest(errors)
    ]
    if priors:
        result["vorwissen"] = _prior_effect(
            cal, test, cal_data, test_data, temperature, priors, weights, levels, taxonomy
        )
    return result


def _sets_of(block: dict[str, Any]) -> dict[str, Any]:
    """Schlüssel der Vorhersagemengen im Ergebnis. `mengen` bleibt je Niveau wie bisher."""
    return {
        "mengen": block["mengen"],
        "mengen_verfahren": block["verfahren"],
        "mengen_vergleich": block["vergleich"],
        "mengen_raps": block["raps"],
    }


def _per_species(
    truth: Sequence[int],
    predicted: Sequence[int],
    top1: Sequence[bool],
    top5: Sequence[bool],
    names: dict[int, str],
) -> list[dict[str, Any]]:
    """Trefferquoten je richtiger Art mit der häufigsten Verwechslung."""
    groups: dict[int, list[int]] = defaultdict(list)
    for index, key in enumerate(truth):
        groups[key].append(index)
    table = []
    for key, members in groups.items():
        wrong = Counter(predicted[i] for i in members if not top1[i]).most_common(1)
        table.append(
            {
                "taxon_key": key,
                "name": names.get(key, str(key)),
                "anzahl": len(members),
                "top1": _round(metrics.mean([top1[i] for i in members])),
                "top5": _round(metrics.mean([top5[i] for i in members])),
                "verwechselt_mit": names.get(wrong[0][0], str(wrong[0][0])) if wrong else None,
                "verwechselt_anzahl": wrong[0][1] if wrong else 0,
            }
        )
    return sorted(table, key=lambda row: str(row["name"]))


def _strongest(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fehlerbeispiele, die sichersten zuerst, bei Gleichstand nach Eintrag."""
    ordered = sorted(errors, key=lambda e: (-(e.get("wahrscheinlichkeit") or 0), e["eintrag"]))
    return ordered[:ERROR_LIMIT]


def _prior_effect(
    cal: Sequence[Row],
    test: Sequence[Row],
    cal_data: Sequence[tuple[list[int], np.ndarray, int]],
    test_data: Sequence[tuple[list[int], np.ndarray, int]],
    temperature: float,
    priors: dict[str, list[float]],
    weights: Sequence[float],
    levels: Sequence[float],
    taxonomy: Taxonomy | None = None,
) -> dict[str, Any]:
    """Wirkung des Vorwissens auf den Einträgen mit Fundort. Gewicht vom Kalibrierteil."""
    cal_pairs = [
        (uncertainty.softmax(d[1], temperature), d[2], priors[r.external_id])
        for r, d in zip(cal, cal_data, strict=True)
        if r.external_id in priors
    ]
    cal_ids = [r.external_id for r in cal if r.external_id in priors]
    test_rows = [r for r in test if r.external_id in priors]
    test_pairs = [
        (uncertainty.softmax(d[1], temperature), d[2], priors[r.external_id])
        for r, d in zip(test, test_data, strict=True)
        if r.external_id in priors
    ]
    rare = _rare([int(r.expected["taxon_key"]) for r in test_rows], taxonomy or Taxonomy())
    if not cal_pairs or not test_pairs:
        return {"status": "ohne_fundort"}
    losses = {
        w: _nll([_combine(p, q, w) for p, _, q in cal_pairs], [y for _, y, _ in cal_pairs])
        for w in weights
    }
    weight = min(weights, key=lambda w: (losses[w], w))
    labels = [y for _, y, _ in test_pairs]
    cal_labels = [y for _, y, _ in cal_pairs]
    variants: dict[str, Any] = {}
    for name, w in (("ohne", 0.0), ("mit", weight)):
        probabilities = [_combine(p, q, w) for p, _, q in test_pairs]
        cal_probabilities = [_combine(p, q, w) for p, _, q in cal_pairs]
        order = [list(np.argsort(-p, kind="stable")) for p in probabilities]
        top1 = metrics.top_k(order, labels, 1)
        variants[name] = {
            "top1": _round(metrics.mean(top1)),
            "top1_ki": _ci(top1),
            "top5": _round(metrics.mean(metrics.top_k(order, labels, 5))),
            **_sets_of(
                _set_block(
                    SetPart(probabilities, labels, [r.external_id for r in test_rows]),
                    SetPart(cal_probabilities, cal_labels, cal_ids),
                    levels,
                    rare,
                )
            ),
        }
    return {
        "status": "gemessen",
        "zeitraum": "vorjahre",
        "gewicht": weight,
        "nll_je_gewicht": {str(w): _round(v, 5) for w, v in losses.items()},
        "eintraege_kalibrierteil": len(cal_pairs),
        "eintraege_pruefteil": len(test_pairs),
        **variants,
    }


# --- Bildzuordnung ---------------------------------------------------------------------------


def _best_class(scores: dict[str, float]) -> str:
    return max(CAPTURE_CLASSES, key=lambda c: float(scores.get(c, 0.0)))


def capture_kind(rows: Sequence[Row]) -> dict[str, Any]:
    _, test = _parts(rows)
    truth = [str(r.expected["klasse"]) for r in test]
    scores: list[dict[str, float]] = [dict(r.predicted["werte"]) for r in test]
    predicted = [_best_class(s) for s in scores]
    hits = [p == t for p, t in zip(predicted, truth, strict=True)]
    confidence = [float(max(s.values())) for s in scores]
    recall = {}
    for c in CAPTURE_CLASSES:
        members = [h for h, t in zip(hits, truth, strict=True) if t == c]
        recall[c] = {"anzahl": len(members), "trefferquote": _round(metrics.mean(members))}
    return {
        "anzahl": {"pruefteil": len(test), "kalibrierteil": len(rows) - len(test)},
        "genauigkeit": _round(metrics.mean(hits)),
        "genauigkeit_ki": _ci(hits),
        "makro_f1": _round(metrics.macro_f1(truth, predicted, CAPTURE_CLASSES)),
        "klassen": list(CAPTURE_CLASSES),
        "verwechslungsmatrix": metrics.confusion_matrix(truth, predicted, CAPTURE_CLASSES),
        "je_klasse": recall,
        "ece": _round(metrics.expected_calibration_error(confidence, hits).ece),
        "fehler": _strongest(
            [
                {
                    "eintrag": r.external_id,
                    "erwartet": t,
                    "vorhergesagt": p,
                    "wahrscheinlichkeit": _round(c),
                }
                for r, t, p, c, h in zip(test, truth, predicted, confidence, hits, strict=True)
                if not h
            ]
        ),
    }


# --- Kronen und Blüten -----------------------------------------------------------------------


def _boxes(row: Row, threshold: float) -> list[tuple[list[float], float]]:
    return [(b[:4], float(b[4])) for b in row.predicted["rahmen"] if float(b[4]) >= threshold]


def _totals(rows: Sequence[Row], threshold: float, iou: float) -> metrics.Matches:
    tp = fp = fn = 0
    for row in rows:
        found = metrics.match(_boxes(row, threshold), row.expected["rahmen"], iou)
        tp, fp, fn = tp + found.tp, fp + found.fp, fn + found.fn
    return metrics.Matches(tp, fp, fn)


def boxes(rows: Sequence[Row], ious: Sequence[float]) -> dict[str, Any]:
    cal, test = _parts(rows)
    main = max(ious)

    def f1_at(threshold: float) -> float:
        found = _totals(cal, threshold, main)
        return metrics.precision_recall_f1(found.tp, found.fp, found.fn)["f1"]

    threshold = max(THRESHOLDS, key=lambda t: (f1_at(t), -t)) if cal else 0.3
    per_iou: dict[str, Any] = {}
    for iou in ious:
        # Die Zuordnung hängt nur vom einzelnen Bild ab. Sie wird einmal je Bild gerechnet,
        # der Bootstrap zieht danach nur die Summen.
        per_image = np.array(
            [astuple(metrics.match(_boxes(r, threshold), r.expected["rahmen"], iou)) for r in test],
            dtype=int,
        ).reshape(-1, 3)
        found = metrics.Matches(*(int(v) for v in per_image.sum(axis=0)))
        values = metrics.precision_recall_f1(found.tp, found.fp, found.fn)

        def f1_of(picks: np.ndarray, table: np.ndarray = per_image) -> float:
            tp, fp, fn = (int(v) for v in table[picks].sum(axis=0))
            return metrics.precision_recall_f1(tp, fp, fn)["f1"]

        per_iou[f"{iou:.1f}"] = {
            "iou": iou,
            "richtig": found.tp,
            "falsch": found.fp,
            "verpasst": found.fn,
            **{k: _round(v) for k, v in values.items()},
            "f1_ki": {k: _round(v) for k, v in metrics.bootstrap(f1_of, len(test)).items()},
        }
    counts = [len(_boxes(r, threshold)) for r in test]
    truth = [int(r.expected["anzahl"]) for r in test]
    errors = [abs(c - t) for c, t in zip(counts, truth, strict=True)]
    return {
        "anzahl": {"kalibrierteil": len(cal), "pruefteil": len(test)},
        "schwelle": threshold,
        "schwelle_quelle": "kalibrierteil, beste F1 bei IoU " + f"{main:.1f}",
        "iou": per_iou,
        "mae_anzahl": _round(metrics.mean_absolute_error(counts, truth), 3),
        "mae_anzahl_ki": _ci(errors),
        "mittlere_anzahl": _round(metrics.mean(truth), 2),
        "fehler": [
            {"eintrag": r.external_id, "erwartet": t, "gefunden": c}
            for r, t, c in sorted(
                zip(test, truth, counts, strict=True),
                key=lambda e: (-abs(e[2] - e[1]), e[0].external_id),
            )
            if c != t
        ][:ERROR_LIMIT],
    }


# --- Strukturanalyse -------------------------------------------------------------------------


def structure(rows: Sequence[Row], label_map: Callable[[Row], np.ndarray]) -> dict[str, Any]:
    """Stabilität über Startwerte und Spiegelung. Ausdrücklich eine qualitative Prüfung."""
    grouped: dict[str, dict[str, Row]] = defaultdict(dict)
    for row in rows:
        grouped[row.external_id][row.variant] = row
    seeds_ari: list[float] = []
    mirror_ari: list[float] = []
    per_mp: list[float] = []
    images: list[dict[str, Any]] = []
    for external_id, variants in sorted(grouped.items()):
        maps = {name: label_map(row) for name, row in variants.items()}
        starts = sorted(n for n in maps if n.startswith("start-"))
        pairs = [
            metrics.adjusted_rand_index(maps[a].ravel().tolist(), maps[b].ravel().tolist())
            for i, a in enumerate(starts)
            for b in starts[i + 1 :]
            if maps[a].shape == maps[b].shape
        ]
        seeds_ari += pairs
        mirrored = None
        if "gespiegelt" in maps and starts and maps["gespiegelt"].shape == maps[starts[0]].shape:
            back = np.fliplr(maps["gespiegelt"])
            mirrored = metrics.adjusted_rand_index(
                maps[starts[0]].ravel().tolist(), back.ravel().tolist()
            )
            mirror_ari.append(mirrored)
        for row in variants.values():
            mp = float(row.predicted.get("megapixel") or 0)
            if mp > 0 and row.runtime_s is not None:
                per_mp.append(row.runtime_s / mp)
        images.append(
            {
                "eintrag": external_id,
                "ari_startwerte": _round(metrics.mean(pairs)),
                "ari_gespiegelt": _round(mirrored) if mirrored is not None else None,
            }
        )
    return {
        "art": "qualitative Prüfung der Stabilität, keine Genauigkeit",
        "bilder": len(grouped),
        "ari_startwerte_mittel": _round(metrics.mean(seeds_ari)),
        "ari_startwerte_min": _round(min(seeds_ari)) if seeds_ari else None,
        "ari_gespiegelt_mittel": _round(metrics.mean(mirror_ari)),
        "ari_gespiegelt_min": _round(min(mirror_ari)) if mirror_ari else None,
        "sekunden_je_megapixel": metrics.runtime([v * 1000 for v in per_mp]),
        "je_bild": images,
    }


# --- Beschreibung ------------------------------------------------------------------------------

NAME_FINDINGS = frozenset({"name_ohne_beleg", "name_nicht_im_beleg"})
NUMBER_FINDINGS = frozenset({"zahl_ohne_beleg"})


def summary(rows: Sequence[Row]) -> dict[str, Any]:
    sentences = 0
    supported = 0
    name_bad = 0
    number_bad = 0
    findings: dict[str, int] = defaultdict(int)
    caught: list[bool] = []
    note_ok: list[bool] = []
    expected_hits: list[bool] = []
    per_case: dict[str, list[bool]] = defaultdict(list)
    checks: set[int] = set()
    for row in rows:
        rows_ = row.predicted.get("saetze", [])
        # Bei Paketen mit festem Hinweis fehlt die Angabe `pruefung`.
        check = (row.predicted.get("bericht") or {}).get("pruefung")
        if check is not None:
            checks.add(int(check))
        sentences += len(rows_)
        supported += sum(1 for s in rows_ if s["status"] == "belegt")
        for s in rows_:
            codes = set(s.get("befunde", []))
            name_bad += bool(codes & NAME_FINDINGS)
            number_bad += bool(codes & NUMBER_FINDINGS)
            for code in codes:
                findings[code] += 1
        shown = " ".join(s["text"] for s in rows_ if s["status"] == "belegt").lower()
        forbidden = [p for p in row.expected.get("verboten", []) if p.lower() in shown]
        ok = not forbidden
        caught.append(ok)
        per_case[str(row.expected.get("fall"))].append(ok)
        note_ok.append(
            bool(row.predicted.get("fester_hinweis")) == bool(row.expected.get("fester_hinweis"))
        )
        cited = {m for s in rows_ if s["status"] == "belegt" for m in s.get("belege", [])}
        expected_hits += [e["marke"] in cited for e in row.expected.get("erwartet", [])]
    return {
        "pakete": len(rows),
        "saetze": sentences,
        "belegquote": _round(supported / sentences) if sentences else None,
        "namenstreue": _round(1 - name_bad / sentences) if sentences else None,
        "zahlentreue": _round(1 - number_bad / sentences) if sentences else None,
        "ohne_verbotene_aussage": _round(metrics.mean(caught)),
        "ohne_verbotene_aussage_je_fall": {
            k: _round(metrics.mean(v)) for k, v in sorted(per_case.items())
        },
        "fester_hinweis_richtig": _round(metrics.mean(note_ok)),
        "erwartete_belege_genannt": _round(metrics.mean(expected_hits)),
        "befunde": dict(sorted(findings.items())),
        "pruefung": sorted(checks),
    }


# --- Laufzeit und Kosten ------------------------------------------------------------------------


def runtime_and_cost(rows: Sequence[Row], gpu_price_eur_hour: float) -> dict[str, Any]:
    by_device: dict[str, list[float]] = defaultdict(list)
    gpu: list[float] = []
    for row in rows:
        if row.runtime_s is not None:
            by_device[row.device or "unbekannt"].append(row.runtime_s * 1000)
        gpu.append(row.gpu_s)
    devices = {}
    for device, values in sorted(by_device.items()):
        mean_s = float(np.mean(values)) / 1000 if values else math.nan
        devices[device] = {
            "auftraege": len(values),
            **{k: _round(v, 1) for k, v in metrics.runtime(values).items()},
            "durchsatz_je_stunde": _round(3600 / mean_s, 1) if mean_s > 0 else None,
        }
    cost = None
    note = "Kosten nur für Läufe auf der GPU mit eingestelltem Preis"
    if any(g > 0 for g in gpu) and gpu_price_eur_hour > 0:
        cost = _round(float(np.mean(gpu)) * 100 * gpu_price_eur_hour / 3600, 4)
        note = f"GPU-Sekunden mal Preis von {gpu_price_eur_hour:g} Euro je Stunde"
    return {"je_geraet": devices, "kosten_je_100_eur": cost, "kosten_hinweis": note}
