"""Kalibrierung und konforme Vorhersagemengen der Artbestimmung.

- Temperature Scaling: Die Rohwerte werden durch eine Temperatur geteilt, bevor die
  Softmax-Funktion Wahrscheinlichkeiten bildet. Die Temperatur wird auf dem
  Kalibrierteil eines Prüfsatzes durch Minimieren der negativen Log-Likelihood
  bestimmt. Die Rangfolge ändert sich dadurch nicht.
- Split Conformal: Jedes Beispiel des Kalibrierteils erhält einen Konformitätswert, der
  umso größer ist, je schlechter die richtige Art abschneidet. Die Schwelle ist das
  ⌈(n + 1) · Niveau⌉-te kleinste dieser Werte. Die Menge enthält jede Art, deren Wert die
  Schwelle nicht übersteigt. Bei austauschbaren Daten liegt die richtige Art dann im Mittel
  mindestens mit dem eingestellten Niveau in der Menge und höchstens mit Niveau plus
  1 / (n + 1), solange leere Mengen erlaubt sind.

Vier Konformitätswerte stehen zur Wahl (E-291):

- `lac` (Least Ambiguous set-valued Classifier, Sadinle, Lei und Wasserman 2019): eins minus
  die Wahrscheinlichkeit der richtigen Art. Die Menge enthält alle Arten mit einer
  Wahrscheinlichkeit von mindestens eins minus Schwelle. Standard.
- `aps` (Adaptive Prediction Sets, Romano, Sesia und Candès 2020) ohne Zufallsanteil: die
  Summe der Wahrscheinlichkeiten aller Arten bis einschließlich der richtigen.
- `aps_zufall`: wie `aps`, die richtige Art zählt aber nur mit einem gleichverteilten Anteil
  u ihrer Wahrscheinlichkeit.
- `raps` (Angelopoulos und andere 2021): wie `aps_zufall` mit einem Aufschlag für jeden
  Rang hinter `from_rank`.

Feldblick zeigt immer mindestens den besten Kandidaten. Ist die Top-1-Genauigkeit höher als
das Niveau, liegt die Abdeckung deshalb über der Obergrenze.

Wahrscheinlichkeiten beziehen sich auf die gelieferten besten Kandidaten (bis 20).
Liegt die richtige Art nicht darunter, zählt der Konformitätswert als unendlich.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

TEMPERATURE_BOUNDS = (0.05, 20.0)
METHODS = ("lac", "aps", "aps_zufall", "raps")
STANDARD_METHOD = "lac"
# Ältere Fassungen der Kalibrierung nennen kein Verfahren und rechneten mit APS.
LEGACY_METHOD = "aps"
RANDOMIZED = frozenset({"aps_zufall", "raps"})


@dataclass(frozen=True)
class Penalty:
    """Aufschlag von RAPS: `weight` für jeden Rang hinter `from_rank`."""

    weight: float = 0.0
    from_rank: int = 0


def softmax(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    scaled = np.asarray(logits, dtype=np.float64) / temperature
    scaled = scaled - scaled.max()
    weights = np.exp(scaled)
    return np.asarray(weights / weights.sum())


def negative_log_likelihood(
    logits: Sequence[np.ndarray], labels: Sequence[int], temperature: float
) -> float:
    """Mittlere negative Log-Likelihood der richtigen Art. Fehlt sie (-1), zählt sie nicht."""
    total = 0.0
    count = 0
    for row, label in zip(logits, labels, strict=True):
        if label < 0:
            continue
        scaled = np.asarray(row, dtype=np.float64) / temperature
        top = scaled.max()
        total += float(top + math.log(np.exp(scaled - top).sum()) - scaled[label])
        count += 1
    return total / count if count else 0.0


def fit_temperature(
    logits: Sequence[np.ndarray], labels: Sequence[int], *, rounds: int = 80
) -> float:
    """Temperatur mit kleinster negativer Log-Likelihood, Goldener Schnitt auf log(T)."""
    if not any(label >= 0 for label in labels):
        return 1.0
    low, high = (math.log(b) for b in TEMPERATURE_BOUNDS)
    ratio = (math.sqrt(5) - 1) / 2

    def loss(log_t: float) -> float:
        return negative_log_likelihood(logits, labels, math.exp(log_t))

    a = high - ratio * (high - low)
    b = low + ratio * (high - low)
    fa, fb = loss(a), loss(b)
    for _ in range(rounds):
        if fa <= fb:
            high, b, fb = b, a, fa
            a = high - ratio * (high - low)
            fa = loss(a)
        else:
            low, a, fa = a, b, fb
            b = low + ratio * (high - low)
            fb = loss(b)
    return float(math.exp((low + high) / 2))


def _ordered_values(
    probabilities: np.ndarray, method: str, u: float, penalty: Penalty
) -> tuple[np.ndarray, np.ndarray]:
    """Kandidaten in absteigender Wahrscheinlichkeit und ihr Wert nach dem Verfahren. Der
    Wert steigt mit dem Rang, die Menge ist deshalb immer ein Anfang der Rangfolge."""
    if method not in METHODS:
        raise ValueError(f"Unbekanntes Verfahren {method}.")
    probabilities = np.asarray(probabilities, dtype=np.float64)
    order = np.argsort(-probabilities, kind="stable")
    ranked = probabilities[order]
    if method == "lac":
        return order, 1.0 - ranked
    share = 1.0 if method == "aps" else u
    values = np.cumsum(ranked) - ranked + share * ranked
    if method == "raps":
        ranks = np.arange(1, len(ranked) + 1)
        values = values + penalty.weight * np.maximum(0, ranks - penalty.from_rank)
    return order, values


def conformity_score(
    probabilities: np.ndarray,
    label: int,
    method: str = STANDARD_METHOD,
    u: float = 1.0,
    penalty: Penalty = Penalty(),
) -> float:
    """Konformitätswert der richtigen Art. Fehlt sie (-1), ist er unendlich."""
    if label < 0:
        return math.inf
    order, values = _ordered_values(probabilities, method, u, penalty)
    return float(values[int(np.where(order == label)[0][0])])


def method_set(
    probabilities: np.ndarray,
    threshold: float,
    method: str = STANDARD_METHOD,
    u: float = 1.0,
    penalty: Penalty = Penalty(),
    *,
    allow_empty: bool = False,
) -> list[int]:
    """Indizes der Menge in absteigender Wahrscheinlichkeit, mindestens der beste Kandidat.
    `allow_empty` lässt leere Mengen zu, so wie die Theorie sie annimmt. Die Validierung
    nutzt das, um die Abdeckung mit dem erwarteten Band zu vergleichen."""
    order, values = _ordered_values(probabilities, method, u, penalty)
    members = [int(i) for i, v in zip(order, values, strict=True) if v <= threshold + 1e-12]
    if allow_empty:
        return members
    return members or [int(order[0])]


def uniform_for(text: str) -> float:
    """Gleichverteilter Anteil aus einer Kennung, etwa der eines Auftrags. Dieselbe Kennung
    ergibt immer dieselbe Menge."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return (int.from_bytes(digest[:8], "big") + 0.5) / 2**64


def tune_penalty(
    probabilities: Sequence[np.ndarray],
    labels: Sequence[int],
    level: float,
    us: Sequence[float],
    weights: Sequence[float] = (0.001, 0.01, 0.1, 0.2),
) -> Penalty:
    """Aufschlag von RAPS mit der kleinsten mittleren Menge auf einem Abstimmteil.
    `from_rank` ist das Niveau-Quantil des Rangs der richtigen Art."""
    ranks = [
        int(np.where(np.argsort(-p, kind="stable") == y)[0][0]) + 1 if y >= 0 else len(p) + 1
        for p, y in zip(probabilities, labels, strict=True)
    ]
    if not ranks:
        return Penalty()
    from_rank = math.ceil(float(np.quantile(ranks, level)))
    best: tuple[float, Penalty] | None = None
    for weight in weights:
        penalty = Penalty(weight, from_rank)
        scores = [
            conformity_score(p, y, "raps", u, penalty)
            for p, y, u in zip(probabilities, labels, us, strict=True)
        ]
        threshold = conformal_threshold(scores, level)
        size = float(
            np.mean(
                [
                    len(method_set(p, threshold, "raps", u, penalty))
                    for p, u in zip(probabilities, us, strict=True)
                ]
            )
        )
        if best is None or size < best[0]:
            best = (size, penalty)
    return best[1] if best else Penalty()


def aps_score(probabilities: np.ndarray, label: int) -> float:
    """Konformitätswert nach APS ohne Zufallsanteil, für ältere Fassungen."""
    return conformity_score(probabilities, label, "aps")


def conformal_threshold(scores: Sequence[float], level: float) -> float:
    """⌈(n + 1) · Niveau⌉-ter kleinster Wert. Reicht n nicht, ist die Schwelle unendlich."""
    n = len(scores)
    # Der kleine Abzug fängt Rundungsfehler ab, etwa 100 · 0,55 = 55,00000000000001.
    rank = math.ceil((n + 1) * level - 1e-9)
    if n == 0 or rank > n:
        return math.inf
    return float(sorted(scores)[rank - 1])


def prediction_set(probabilities: np.ndarray, threshold: float) -> list[int]:
    """Menge nach APS ohne Zufallsanteil, für ältere Fassungen."""
    return method_set(probabilities, threshold, "aps")


def mass_set(probabilities: np.ndarray, level: float) -> list[int]:
    """Ohne Kalibrierung die kleinste Menge der besten Kandidaten, deren Werte zusammen
    mindestens `level` erreichen. Eine Abdeckung sichert das nicht zu."""
    order = np.argsort(-probabilities, kind="stable")
    cumulative = np.cumsum(probabilities[order])
    count = int(np.searchsorted(cumulative, level - 1e-12)) + 1
    return [int(i) for i in order[: min(count, len(order))]]


def group_probabilities(
    probabilities: np.ndarray, groups: Sequence[str | None]
) -> dict[str, float]:
    """Summe der Wahrscheinlichkeiten je Gattung oder Familie."""
    sums: dict[str, float] = {}
    for probability, group in zip(probabilities, groups, strict=True):
        if group:
            sums[group] = sums.get(group, 0.0) + float(probability)
    return sums
