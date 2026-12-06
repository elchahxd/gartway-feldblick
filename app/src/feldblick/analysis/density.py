"""Dichte je Probefläche, Schätzung je Erhebung und Hochrechnung mit Annahmen.

Je Probefläche ist die Dichte die Zählung geteilt durch die erfasste Fläche. Je
Erhebung schätzt die Anwendung den Mittelwert der Dichten mit Standardfehler und
95-Prozent-Konfidenzintervall per Bootstrap über die Probeflächen, mit festem
Startwert. Bei nur einer Probefläche gilt das exakte Poisson-Intervall der Zählung.

Hochgerechnet wird nur bei zufälligem oder systematischem Stichprobenplan und
bekannter Gesamtfläche. Die Korrektur um die gemessene Erkennungsleistung ist eine
Modellannahme und nur auf Anforderung aktiv.

Jede Schätzung trägt einen Abschnitt mit Annahmen, den dieselbe Funktion für
Oberfläche, Export und Beschreibung erzeugt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np

DEFAULT_REPLICATES = 2000
MIN_REPLICATES = 200
MAX_REPLICATES = 20_000
DEFAULT_SEED = 20_261_201
LEVEL = 0.95
PLANNED = ("RANDOM", "SYSTEMATIC")

Source = Literal["rahmen", "probeflaeche"]


# --- Intervalle -----------------------------------------------------------------------


def poisson_cdf(k: int, mu: float) -> float:
    """P(X ≤ k) für X ~ Poisson(mu), summiert im Logarithmus."""
    if k < 0:
        return 0.0
    if mu <= 0:
        return 1.0
    log_term = -mu
    total = math.exp(log_term)
    for i in range(1, k + 1):
        log_term += math.log(mu) - math.log(i)
        total += math.exp(log_term)
    return min(total, 1.0)


def _solve(target: float, k: int, upper_side: bool) -> float:
    """Sucht mu mit P(X ≤ k) = target (obere Grenze) oder P(X ≥ k) = target (untere)."""
    low, high = 0.0, max(10.0, 2.0 * k + 20.0)

    def value(mu: float) -> float:
        return poisson_cdf(k, mu) if upper_side else 1.0 - poisson_cdf(k - 1, mu)

    while upper_side and value(high) > target:
        high *= 2
    for _ in range(200):
        middle = (low + high) / 2
        current = value(middle)
        # Die Verteilungsfunktion fällt in mu, die Gegenwahrscheinlichkeit steigt.
        if (current > target) == upper_side:
            low = middle
        else:
            high = middle
        if high - low < 1e-10 * max(1.0, high):
            break
    return (low + high) / 2


def poisson_interval(k: int, level: float = LEVEL) -> tuple[float, float]:
    """Exaktes Intervall nach Garwood für den Erwartungswert einer Poisson-Zählung."""
    alpha = 1.0 - level
    lower = 0.0 if k == 0 else _solve(alpha / 2, k, upper_side=False)
    upper = _solve(alpha / 2, k, upper_side=True)
    return lower, upper


@dataclass(frozen=True)
class Detection:
    """Gemessene Erkennungsleistung aus einem gespeicherten Validierungslauf."""

    true_positives: int
    false_positives: int
    false_negatives: int
    source: dict[str, Any] = field(default_factory=dict)

    @property
    def precision(self) -> float:
        return self.true_positives / max(self.true_positives + self.false_positives, 1)

    @property
    def recall(self) -> float:
        return self.true_positives / max(self.true_positives + self.false_negatives, 1)


@dataclass(frozen=True)
class Bootstrap:
    mean: float
    se: float
    lower: float
    upper: float
    replicates: int
    seed: int
    corrected: tuple[float, float, float] | None = None


def bootstrap_mean(
    values: list[float],
    replicates: int = DEFAULT_REPLICATES,
    seed: int = DEFAULT_SEED,
    level: float = LEVEL,
    detection: Detection | None = None,
) -> Bootstrap:
    """Mittelwert mit Standardfehler und Perzentilintervall aus Ziehen mit Zurücklegen.

    Mit Erkennungsleistung wird in jeder Wiederholung zusätzlich Präzision und
    Trefferquote aus Beta-Verteilungen gezogen (Gleichverteilung als Vorwissen) und
    der Mittelwert mit Präzision / Trefferquote korrigiert."""
    data = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, data.size, size=(replicates, data.size))
    means = data[picks].mean(axis=1)
    alpha = (1 - level) / 2
    se = float(data.std(ddof=1) / math.sqrt(data.size)) if data.size > 1 else 0.0
    corrected = None
    if detection is not None:
        tp, fp, fn = (
            detection.true_positives,
            detection.false_positives,
            detection.false_negatives,
        )
        precision = rng.beta(tp + 1, fp + 1, size=replicates)
        recall = rng.beta(tp + 1, fn + 1, size=replicates)
        adjusted = means * precision / recall
        corrected = (
            float(data.mean() * detection.precision / max(detection.recall, 1e-9)),
            float(np.quantile(adjusted, alpha)),
            float(np.quantile(adjusted, 1 - alpha)),
        )
    return Bootstrap(
        mean=float(data.mean()),
        se=se,
        lower=float(np.quantile(means, alpha)),
        upper=float(np.quantile(means, 1 - alpha)),
        replicates=replicates,
        seed=seed,
        corrected=corrected,
    )


# --- Annahmen -------------------------------------------------------------------------


def _de(value: float, digits: int) -> str:
    """Zahl mit deutschem Dezimalkomma und Punkt als Tausendertrennzeichen."""
    text = f"{value:,.{digits}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def _text(topic: str, de: str, en: str) -> dict[str, str]:
    return {"topic": topic, "de": de, "en": en}


DESIGN_TEXT = {
    "RANDOM": (
        "Die Probeflächen wurden zufällig im Gebiet verteilt. Der Mittelwert ist "
        "erwartungstreu für das Gebiet.",
        "The plots were placed at random in the area. The mean is unbiased for the area.",
    ),
    "SYSTEMATIC": (
        "Die Probeflächen liegen in einem regelmäßigen Raster. Der Mittelwert gilt für das "
        "Gebiet, das Intervall nimmt Unabhängigkeit der Probeflächen an und ist bei "
        "räumlichen Mustern eher zu breit.",
        "The plots lie on a regular grid. The mean applies to the area, the interval assumes "
        "independent plots and tends to be too wide for spatial patterns.",
    ),
    "OPPORTUNISTIC": (
        "Die Fotos wurden ohne Stichprobenplan aufgenommen. Die Werte beschreiben nur die "
        "fotografierten Stellen und lassen sich nicht auf das Gebiet übertragen.",
        "The photos were taken without a sampling plan. The values describe only the "
        "photographed spots and cannot be transferred to the area.",
    ),
}


def assumptions(
    design: str,
    sources: set[str],
    plots: int,
    total_area_m2: float | None,
    detection: Detection | None,
    calibrated: bool,
) -> list[dict[str, str]]:
    """Abschnitt „Annahmen“ mit Stichprobenplan, Erfassungsbereich, Rändern,
    Erkennungswahrscheinlichkeit und Unsicherheit."""
    de, en = DESIGN_TEXT.get(design, DESIGN_TEXT["OPPORTUNISTIC"])
    items = [_text("stichprobenplan", de, en)]
    coverage_de, coverage_en = [], []
    if "rahmen" in sources:
        coverage_de.append(
            "Wo ein Zählrahmen markiert ist, gilt die Fläche des Rahmens aus seiner Kantenlänge."
        )
        coverage_en.append(
            "Where a counting frame is marked, its area from the edge length applies."
        )
    if "probeflaeche" in sources:
        prefix_de, prefix_en = (
            ("Ohne Zählrahmen", "Without a counting frame")
            if ("rahmen" in sources)
            else ("Für jede Draufsicht", "For every top-down photo")
        )
        coverage_de.append(
            f"{prefix_de} gilt die Annahme, dass das Foto genau die Probefläche zeigt, und "
            "es gilt deren angegebene Fläche."
        )
        coverage_en.append(
            f"{prefix_en} the assumption is that the photo shows exactly the plot, and its "
            "stated area applies."
        )
    items.append(_text("erfassungsbereich", " ".join(coverage_de), " ".join(coverage_en)))
    edges_de = (
        "Am Rahmen zählen Objekte, deren Mitte im Rahmen liegt. " if "rahmen" in sources else ""
    ) + "Objekte, die über den Bildrand hinausragen, zählen, wenn sie im Bild erkannt wurden."
    edges_en = (
        "At the frame, objects whose centre lies inside are counted. "
        if "rahmen" in sources
        else ""
    ) + "Objects crossing the image border count if they were detected in the image."
    items.append(_text("raender", edges_de, edges_en))
    if detection is not None:
        items.append(
            _text(
                "erkennung",
                "Als Modellannahme ist die Zahl um die gemessene Erkennungsleistung korrigiert "
                f"(Präzision {_de(detection.precision, 2)}, Trefferquote "
                f"{_de(detection.recall, 2)}). "
                "Die Korrektur setzt voraus, dass die Leistung im Prüfsatz auf diese Fotos "
                "übertragbar ist.",
                "As a model assumption the count is corrected for the measured detection "
                "performance "
                f"(precision {detection.precision:.2f}, recall {detection.recall:.2f}). This "
                "assumes the performance on the test set carries over to these photos.",
            )
        )
    else:
        items.append(
            _text(
                "erkennung",
                "Die Zählung nimmt die Wahrscheinlichkeiten der Markierungen als "
                "Trefferwahrscheinlichkeit"
                + ("" if calibrated else ", die noch nicht kalibriert sind")
                + ". Verdeckte und nicht erkannte Objekte fehlen, die Dichte ist eine "
                "Untergrenze für sichtbare Objekte.",
                "The count takes the probabilities of the markings as hit probabilities"
                + ("" if calibrated else ", which are not calibrated yet")
                + ". Hidden and undetected objects are missing, the density is a lower bound "
                "for visible objects.",
            )
        )
    if plots == 1:
        uncertainty = (
            "Mit nur einer Probefläche ist das Intervall das exakte Poisson-Intervall der "
            "Zählung. Es enthält keine Unterschiede zwischen Stellen im Gebiet.",
            "With a single plot the interval is the exact Poisson interval of the count. It "
            "does not contain differences between places in the area.",
        )
    else:
        uncertainty = (
            f"Das 95-Prozent-Intervall stammt aus einem Bootstrap über {plots} Probeflächen "
            "mit festem Startwert. Bei wenigen Probeflächen ist es eher zu schmal.",
            f"The 95 percent interval comes from a bootstrap over {plots} plots with a fixed "
            "seed. With few plots it tends to be too narrow.",
        )
    items.append(_text("unsicherheit", *uncertainty))
    if design in PLANNED and total_area_m2:
        items.append(
            _text(
                "hochrechnung",
                f"Hochgerechnet auf die Gesamtfläche von {_de(total_area_m2, 0)} m² als "
                "mittlere Dichte mal Fläche.",
                f"Extrapolated to the total area of {total_area_m2:,.0f} m² as mean density "
                "times area.",
            )
        )
    return items


# --- Schätzung --------------------------------------------------------------------------


@dataclass(frozen=True)
class PlotDensity:
    plot_id: str
    code: str
    area_m2: float
    count: float
    density: float
    photos: int
    source: Source
    corrected: bool
    # Grenzen des 95-Prozent-Intervalls je Quadratmeter. Bei mehreren Draufsichten die Summe
    # der Grenzen je Foto und damit eher zu weit.
    lower: float | None = None
    upper: float | None = None


def estimate(
    plots: list[PlotDensity],
    design: str,
    total_area_m2: float | None,
    *,
    replicates: int = DEFAULT_REPLICATES,
    seed: int = DEFAULT_SEED,
    detection: Detection | None = None,
    calibrated: bool = False,
) -> dict[str, Any]:
    """Schätzung der Erhebung mit Intervall, optionaler Korrektur und Hochrechnung."""
    hints: list[dict[str, Any]] = []
    result: dict[str, Any] = {
        "n_plots": len(plots),
        "density": None,
        "detection_correction": None,
        "extrapolation": None,
        "hints": hints,
        "assumptions": assumptions(
            design,
            {p.source for p in plots},
            len(plots),
            total_area_m2,
            detection,
            calibrated,
        ),
    }
    if not plots:
        hints.append({"code": "keine_probeflaechen_mit_zaehlung"})
        return result
    if len(plots) == 1:
        plot = plots[0]
        k = round(plot.count)
        low, high = poisson_interval(k)
        result["density"] = {
            "mean": round(plot.density, 6),
            "se": round(math.sqrt(max(k, 0)) / plot.area_m2, 6),
            "lower": round(low / plot.area_m2, 6),
            "upper": round(high / plot.area_m2, 6),
            "level": LEVEL,
            "method": "poisson",
            "count": k,
        }
        center, lower, upper = plot.density, low / plot.area_m2, high / plot.area_m2
        if detection is not None:
            factor = detection.precision / max(detection.recall, 1e-9)
            result["detection_correction"] = {
                "precision": round(detection.precision, 4),
                "recall": round(detection.recall, 4),
                "mean": round(center * factor, 6),
                "lower": round(lower * factor, 6),
                "upper": round(upper * factor, 6),
                "source": detection.source,
                "note": "modellannahme",
            }
            hints.append({"code": "korrektur_ohne_unsicherheit_der_leistung"})
    else:
        boot = bootstrap_mean([p.density for p in plots], replicates, seed, LEVEL, detection)
        result["density"] = {
            "mean": round(boot.mean, 6),
            "se": round(boot.se, 6),
            "lower": round(boot.lower, 6),
            "upper": round(boot.upper, 6),
            "level": LEVEL,
            "method": "bootstrap",
            "replicates": boot.replicates,
            "seed": boot.seed,
        }
        center, lower, upper = boot.mean, boot.lower, boot.upper
        if detection is not None and boot.corrected is not None:
            result["detection_correction"] = {
                "precision": round(detection.precision, 4),
                "recall": round(detection.recall, 4),
                "mean": round(boot.corrected[0], 6),
                "lower": round(boot.corrected[1], 6),
                "upper": round(boot.corrected[2], 6),
                "source": detection.source,
                "note": "modellannahme",
            }
        if len(plots) < 5:
            hints.append({"code": "wenige_probeflaechen", "anzahl": len(plots)})
    if design not in PLANNED:
        hints.append({"code": "keine_hochrechnung_ohne_plan"})
        return result
    if not total_area_m2:
        hints.append({"code": "gesamtflaeche_fehlt"})
        return result
    correction = result["detection_correction"]
    base = correction or {"mean": center, "lower": lower, "upper": upper}
    result["extrapolation"] = {
        "total_area_m2": total_area_m2,
        "total": round(float(base["mean"]) * total_area_m2, 1),
        "lower": round(float(base["lower"]) * total_area_m2, 1),
        "upper": round(float(base["upper"]) * total_area_m2, 1),
        "level": LEVEL,
        "corrected": correction is not None,
    }
    return result
