"""Kennzahlen der Validierung als reine Funktionen.

Die Definitionen stehen in `docs/validierung/kennzahlen.md`. Alle Funktionen sind
deterministisch, der Bootstrap nutzt einen festen Startwert.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from statistics import NormalDist
from typing import Any

import numpy as np

Box = Sequence[float]
LEVELS = (0.8, 0.9, 0.95)
DEFAULT_BINS = 15
BOOTSTRAP_REPLICATES = 1000
BOOTSTRAP_SEED = 20_261_201


# --- Artbestimmung -------------------------------------------------------------------------


def top_k(ranked: Sequence[Sequence[int]], truth: Sequence[int], k: int) -> list[bool]:
    """Je Beispiel, ob die richtige Klasse unter den ersten k liegt. -1 heißt nicht dabei."""
    return [t >= 0 and t in list(r)[:k] for r, t in zip(ranked, truth, strict=True)]


def mean(values: Sequence[float | bool]) -> float:
    return float(np.mean(values)) if len(values) else math.nan


def per_class_mean(hits: Sequence[bool], classes: Sequence[Any]) -> float:
    """Mittel der Trefferquoten je Klasse, jede Klasse zählt gleich."""
    grouped: dict[Any, list[bool]] = defaultdict(list)
    for hit, label in zip(hits, classes, strict=True):
        grouped[label].append(hit)
    return mean([mean(v) for v in grouped.values()]) if grouped else math.nan


@dataclass(frozen=True)
class Reliability:
    ece: float
    bins: list[dict[str, float]]


def expected_calibration_error(
    confidence: Sequence[float], correct: Sequence[bool], bins: int = DEFAULT_BINS
) -> Reliability:
    """ECE mit gleich breiten Klassen über die Wahrscheinlichkeit des besten Kandidaten.

    ECE = Summe über Klassen von (Anteil der Beispiele) mal |Trefferquote minus mittlere
    Wahrscheinlichkeit|. Die Werte je Klasse ergeben das Zuverlässigkeitsdiagramm, mit einem
    95-%-Intervall nach Wilson für die Trefferquote jeder Klasse."""
    n = len(confidence)
    if n == 0:
        return Reliability(math.nan, [])
    edges = np.linspace(0.0, 1.0, bins + 1)
    conf = np.asarray(confidence, dtype=float)
    hits = np.asarray(correct, dtype=float)
    index = np.clip(np.searchsorted(edges, conf, side="right") - 1, 0, bins - 1)
    total = 0.0
    table: list[dict[str, float]] = []
    for b in range(bins):
        members = index == b
        count = int(members.sum())
        if count == 0:
            continue
        accuracy = float(hits[members].mean())
        average = float(conf[members].mean())
        total += count / n * abs(accuracy - average)
        interval = wilson(int(hits[members].sum()), count)
        table.append(
            {
                "von": float(edges[b]),
                "bis": float(edges[b + 1]),
                "anzahl": count,
                "trefferquote": accuracy,
                "wahrscheinlichkeit": average,
                "unten": interval["unten"],
                "oben": interval["oben"],
            }
        )
    return Reliability(total, table)


def brier(probabilities: Sequence[Sequence[float]], truth: Sequence[int]) -> float:
    """Mittlerer Brier-Score über die Kandidaten. Fehlt die richtige Klasse, zählt sie mit 0."""
    scores = []
    for row, label in zip(probabilities, truth, strict=True):
        p = np.asarray(row, dtype=float)
        target = np.zeros_like(p)
        missing = 0.0
        if label >= 0:
            target[label] = 1.0
        else:
            missing = 1.0
        scores.append(float(((p - target) ** 2).sum()) + missing)
    return mean(scores)


def accuracy_coverage(
    confidence: Sequence[float], correct: Sequence[bool], steps: int = 10
) -> list[dict[str, float]]:
    """Genauigkeit der sichersten Anteile bei Enthaltung, von 10 bis 100 Prozent Abdeckung."""
    order = np.argsort(-np.asarray(confidence, dtype=float), kind="stable")
    hits = np.asarray(correct, dtype=float)[order]
    curve = []
    for step in range(1, steps + 1):
        share = step / steps
        keep = max(1, math.ceil(share * len(hits))) if len(hits) else 0
        curve.append(
            {"abdeckung": share, "genauigkeit": float(hits[:keep].mean()) if keep else math.nan}
        )
    return curve


def set_metrics(sets: Sequence[Sequence[int]], truth: Sequence[int]) -> dict[str, float]:
    """Abdeckung und mittlere Größe der Vorhersagemengen."""
    covered = [t >= 0 and t in s for s, t in zip(sets, truth, strict=True)]
    return {"abdeckung": mean(covered), "mittlere_groesse": mean([len(s) for s in sets])}


def confusions(
    predicted: Sequence[str], truth: Sequence[str], limit: int = 10
) -> list[dict[str, Any]]:
    """Häufigste Verwechslungen als Paare richtig und vorhergesagt."""
    pairs = Counter((t, p) for p, t in zip(predicted, truth, strict=True) if p != t)
    return [
        {"richtig": t, "vorhergesagt": p, "anzahl": n}
        for (t, p), n in sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    ]


# --- Erkennung -------------------------------------------------------------------------------


def iou(a: Box, b: Box) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


@dataclass(frozen=True)
class Matches:
    tp: int
    fp: int
    fn: int


def iou_matrix(predicted: np.ndarray, truth: np.ndarray) -> np.ndarray:
    """IoU aller Paare aus zwei Reihen von Rahmen (x0, y0, x1, y1)."""
    x0 = np.maximum(predicted[:, None, 0], truth[None, :, 0])
    y0 = np.maximum(predicted[:, None, 1], truth[None, :, 1])
    x1 = np.minimum(predicted[:, None, 2], truth[None, :, 2])
    y1 = np.minimum(predicted[:, None, 3], truth[None, :, 3])
    inter = np.clip(x1 - x0, 0, None) * np.clip(y1 - y0, 0, None)
    area_p = (predicted[:, 2] - predicted[:, 0]) * (predicted[:, 3] - predicted[:, 1])
    area_t = (truth[:, 2] - truth[:, 0]) * (truth[:, 3] - truth[:, 1])
    union = area_p[:, None] + area_t[None, :] - inter
    return np.where(union > 0, inter / np.where(union > 0, union, 1.0), 0.0)


def match(
    predicted: Sequence[tuple[Box, float]], truth: Sequence[Box], threshold: float
) -> Matches:
    """Gierige Zuordnung nach absteigender Bewertung, je Rahmen höchstens ein Treffer."""
    if not predicted or not truth:
        return Matches(tp=0, fp=len(predicted), fn=len(truth))
    ordered = sorted(predicted, key=lambda item: -item[1])
    matrix = iou_matrix(
        np.asarray([box[:4] for box, _ in ordered], dtype=float),
        np.asarray([box[:4] for box in truth], dtype=float),
    )
    free = np.ones(len(truth), dtype=bool)
    tp = 0
    for row in matrix:
        candidates = np.where(free & (row >= threshold), row, -1.0)
        best = int(candidates.argmax())
        if candidates[best] >= threshold:
            free[best] = False
            tp += 1
    return Matches(tp=tp, fp=len(predicted) - tp, fn=len(truth) - tp)


def precision_recall_f1(tp: int, fp: int, fn: int) -> dict[str, float]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"praezision": precision, "trefferquote": recall, "f1": f1}


def mean_absolute_error(predicted: Sequence[float], truth: Sequence[float]) -> float:
    return mean([abs(p - t) for p, t in zip(predicted, truth, strict=True)])


# --- Klassifikation ------------------------------------------------------------------------


def confusion_matrix(
    truth: Sequence[str], predicted: Sequence[str], classes: Sequence[str]
) -> list[list[int]]:
    index = {c: i for i, c in enumerate(classes)}
    matrix = [[0] * len(classes) for _ in classes]
    for t, p in zip(truth, predicted, strict=True):
        matrix[index[t]][index[p]] += 1
    return matrix


def macro_f1(truth: Sequence[str], predicted: Sequence[str], classes: Sequence[str]) -> float:
    scores = []
    for c in classes:
        tp = sum(1 for t, p in zip(truth, predicted, strict=True) if t == c and p == c)
        fp = sum(1 for t, p in zip(truth, predicted, strict=True) if t != c and p == c)
        fn = sum(1 for t, p in zip(truth, predicted, strict=True) if t == c and p != c)
        scores.append(precision_recall_f1(tp, fp, fn)["f1"])
    return mean(scores)


def adjusted_rand_index(a: Sequence[int], b: Sequence[int]) -> float:
    """Übereinstimmung zweier Zerlegungen, 1 gleich, um 0 zufällig."""
    n = len(a)
    if n < 2:
        return 1.0
    table = Counter(zip(a, b, strict=True))
    rows, cols = Counter(a), Counter(b)

    def pairs(count: int) -> float:
        return count * (count - 1) / 2

    index = sum(pairs(v) for v in table.values())
    sum_rows = sum(pairs(v) for v in rows.values())
    sum_cols = sum(pairs(v) for v in cols.values())
    expected = sum_rows * sum_cols / pairs(n)
    maximum = (sum_rows + sum_cols) / 2
    if maximum == expected:
        return 1.0
    return (index - expected) / (maximum - expected)


# --- Laufzeit und Intervalle --------------------------------------------------------------


def runtime(values_ms: Sequence[float]) -> dict[str, float]:
    if not values_ms:
        return {"median_ms": math.nan, "p90_ms": math.nan}
    data = np.asarray(values_ms, dtype=float)
    return {"median_ms": float(np.median(data)), "p90_ms": float(np.percentile(data, 90))}


def bootstrap(
    statistic: Callable[[np.ndarray], float],
    n: int,
    *,
    replicates: int = BOOTSTRAP_REPLICATES,
    seed: int = BOOTSTRAP_SEED,
    level: float = 0.95,
) -> dict[str, float]:
    """Perzentilintervall einer Kennzahl. `statistic` erhält die gezogenen Indizes."""
    if n == 0:
        return {"unten": math.nan, "oben": math.nan}
    rng = np.random.default_rng(seed)
    values = [statistic(rng.integers(0, n, size=n)) for _ in range(replicates)]
    alpha = (1 - level) / 2
    return {
        "unten": float(np.quantile(values, alpha)),
        "oben": float(np.quantile(values, 1 - alpha)),
    }


def bootstrap_mean(values: Sequence[float | bool], **kwargs: Any) -> dict[str, float]:
    data = np.asarray(values, dtype=float)
    return bootstrap(lambda picks: float(data[picks].mean()), len(data), **kwargs)


def wilson(successes: int, n: int, level: float = 0.95) -> dict[str, float]:
    """Wilson-Intervall eines Anteils.

    Anders als das Perzentilintervall eines Bootstraps fällt es bei 0 oder n Treffern nicht auf
    einen Punkt. 56 von 56 ergeben etwa 93,6 bis 100 Prozent statt 100 bis 100 Prozent."""
    if n == 0:
        return {"unten": math.nan, "oben": math.nan}
    z = NormalDist().inv_cdf(1 - (1 - level) / 2)
    p = successes / n
    nenner = 1 + z * z / n
    mitte = (p + z * z / (2 * n)) / nenner
    breite = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / nenner
    # Am Rand ist die Grenze genau 0 oder 1, ohne Rundungsrest.
    unten = 0.0 if successes == 0 else max(0.0, mitte - breite)
    oben = 1.0 if successes == n else min(1.0, mitte + breite)
    return {"unten": unten, "oben": oben}


def proportion_interval(values: Sequence[float | bool], level: float = 0.95) -> dict[str, float]:
    """Wilson-Intervall für Werte aus 0 und 1, sonst Bootstrap des Mittelwerts."""
    data = np.asarray(values, dtype=float)
    if data.size and np.isin(data, (0.0, 1.0)).all():
        return wilson(int(data.sum()), int(data.size), level)
    return bootstrap_mean(values, level=level)
