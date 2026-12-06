"""Zählung mit Unsicherheit aus den Wahrscheinlichkeiten einzelner Erkennungen.

Jede Erkennung i ist mit Wahrscheinlichkeit p_i ein echtes Objekt. Die Zahl echter
Objekte folgt dann der Poisson-Binomial-Verteilung. Der Erwartungswert ist Σ p_i, das
Intervall reicht vom unteren bis zum oberen Quantil. Die Verteilung wird exakt über
die Faltung der Einzelverteilungen berechnet, ab `EXACT_LIMIT` Erkennungen über die
Normalnäherung mit Stetigkeitskorrektur.

Bestätigte Markierungen zählen mit 1, verworfene mit 0, ergänzte mit 1. So entsteht
die korrigierte Zählung mit derselben Rechnung.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

EXACT_LIMIT = 4000
DEFAULT_LEVEL = 0.9


@dataclass(frozen=True)
class CountEstimate:
    expected: float
    lower: int
    upper: int
    level: float
    n: int
    method: str

    def as_dict(self) -> dict[str, float | int | str]:
        return {
            "expected": round(self.expected, 3),
            "lower": self.lower,
            "upper": self.upper,
            "level": self.level,
            "n": self.n,
            "method": self.method,
        }


def poisson_binomial(probabilities: Sequence[float]) -> np.ndarray:
    """Wahrscheinlichkeiten für 0 bis n echte Objekte, exakt durch Faltung."""
    pmf = np.zeros(len(probabilities) + 1)
    pmf[0] = 1.0
    for i, p in enumerate(probabilities, start=1):
        p = min(max(float(p), 0.0), 1.0)
        pmf[1 : i + 1] = pmf[1 : i + 1] * (1 - p) + pmf[:i] * p
        pmf[0] *= 1 - p
    return pmf


def _normal_quantile(q: float) -> float:
    """Quantil der Standardnormalverteilung (Acklam, relativer Fehler unter 1,2e-9)."""
    a = (
        -39.69683028665376,
        220.9460984245205,
        -275.9285104469687,
        138.3577518672690,
        -30.66479806614716,
        2.506628277459239,
    )
    b = (
        -54.47609879822406,
        161.5858368580409,
        -155.6989798598866,
        66.80131188771972,
        -13.28068155288572,
    )
    c = (
        -0.007784894002430293,
        -0.3223964580411365,
        -2.400758277161838,
        -2.549732539343734,
        4.374664141464968,
        2.938163982698783,
    )
    d = (0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416)
    if q < 0.02425:
        t = math.sqrt(-2 * math.log(q))
        return (((((c[0] * t + c[1]) * t + c[2]) * t + c[3]) * t + c[4]) * t + c[5]) / (
            (((d[0] * t + d[1]) * t + d[2]) * t + d[3]) * t + 1
        )
    if q > 1 - 0.02425:
        return -_normal_quantile(1 - q)
    r = q - 0.5
    s = r * r
    return (
        (((((a[0] * s + a[1]) * s + a[2]) * s + a[3]) * s + a[4]) * s + a[5])
        * r
        / (((((b[0] * s + b[1]) * s + b[2]) * s + b[3]) * s + b[4]) * s + 1)
    )


def estimate(
    probabilities: Sequence[float], fixed: int = 0, level: float = DEFAULT_LEVEL
) -> CountEstimate:
    """Erwartungswert und zentrales Intervall. `fixed` sind sicher gezählte Objekte."""
    tail = (1 - level) / 2
    n = len(probabilities)
    expected = float(sum(probabilities)) + fixed
    if n == 0:
        return CountEstimate(expected, fixed, fixed, level, 0, "exakt")
    if n <= EXACT_LIMIT:
        cdf = np.cumsum(poisson_binomial(probabilities))
        lower = int(np.searchsorted(cdf, tail - 1e-12))
        upper = int(np.searchsorted(cdf, 1 - tail - 1e-12))
        return CountEstimate(expected, lower + fixed, min(upper, n) + fixed, level, n, "exakt")
    mean = float(sum(probabilities))
    sd = math.sqrt(sum(p * (1 - p) for p in probabilities))
    z = _normal_quantile(1 - tail)
    lower = max(0, math.floor(mean - z * sd - 0.5 + 1))
    upper = min(n, math.ceil(mean + z * sd + 0.5 - 1))
    return CountEstimate(expected, lower + fixed, upper + fixed, level, n, "normal")


def platt(score: float, a: float, b: float) -> float:
    """Kalibrierte Wahrscheinlichkeit aus einem Modellwert mit Platt-Skalierung."""
    s = min(max(score, 1e-6), 1 - 1e-6)
    return 1 / (1 + math.exp(-(a * math.log(s / (1 - s)) + b)))


def inside(point: tuple[float, float], polygon: Sequence[Sequence[float]]) -> bool:
    """Punkt im Polygon (Strahlverfahren), Koordinaten in Pixeln."""
    x, y = point
    result = False
    j = len(polygon) - 1
    for i in range(len(polygon)):
        xi, yi = polygon[i][0], polygon[i][1]
        xj, yj = polygon[j][0], polygon[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            result = not result
        j = i
    return result
