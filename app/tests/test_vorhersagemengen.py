"""Konforme Vorhersagemengen: Quantil der Schwelle und die vier Verfahren auf künstlichen Daten."""

from __future__ import annotations

import math

import numpy as np
import pytest

from feldblick.analysis import uncertainty
from feldblick.analysis.uncertainty import Penalty

METHODS = uncertainty.METHODS


def test_schwelle_ist_das_richtige_quantil() -> None:
    werte = [0.9, 0.1, 0.5, 0.3, 0.7, 0.2, 0.8, 0.4, 0.6]
    # n = 9. Bei 80 Prozent ist ⌈10 · 0,8⌉ = 8, also der achtkleinste Wert.
    assert uncertainty.conformal_threshold(werte, 0.8) == 0.8
    # ⌈10 · 0,5⌉ = 5
    assert uncertainty.conformal_threshold(werte, 0.5) == 0.5
    # ⌈10 · 0,81⌉ = 9, knapp über einer Stufe
    assert uncertainty.conformal_threshold(werte, 0.81) == 0.9
    # ⌈10 · 0,95⌉ = 10 > n, ohne genug Beispiele ist die Schwelle unendlich.
    assert uncertainty.conformal_threshold(werte, 0.95) == math.inf
    assert uncertainty.conformal_threshold([], 0.5) == math.inf


def test_schwelle_ohne_rundungsfehler() -> None:
    # 100 · 0,55 ergibt in Gleitkommazahlen 55,00000000000001. Gemeint ist der 55. Wert.
    werte = [i / 100 for i in range(1, 100)]
    assert uncertainty.conformal_threshold(werte, 0.55) == pytest.approx(0.55)


def test_leere_mengen_nur_auf_wunsch() -> None:
    p = np.array([0.5, 0.3, 0.2])
    assert uncertainty.method_set(p, 0.1) == [0]
    assert uncertainty.method_set(p, 0.1, allow_empty=True) == []
    assert uncertainty.method_set(p, 0.75, allow_empty=True) == [0, 1]


def test_schwelle_haengt_nicht_von_der_reihenfolge_ab() -> None:
    rng = np.random.default_rng(4)
    werte = list(rng.random(200))
    gemischt = list(rng.permutation(werte))
    for niveau in (0.8, 0.9, 0.95):
        assert uncertainty.conformal_threshold(werte, niveau) == uncertainty.conformal_threshold(
            gemischt, niveau
        )


def test_lac_an_einem_beispiel() -> None:
    p = np.array([0.1, 0.6, 0.25, 0.05])
    assert uncertainty.conformity_score(p, 2, "lac") == pytest.approx(0.75)
    # Schwelle 0,8: alle Arten mit Wahrscheinlichkeit von mindestens 0,2
    assert uncertainty.method_set(p, 0.8, "lac") == [1, 2]
    # Schwelle 0,1: niemand erreicht 0,9, der beste Kandidat bleibt
    assert uncertainty.method_set(p, 0.1, "lac") == [1]


def test_aps_mit_und_ohne_zufallsanteil_an_einem_beispiel() -> None:
    p = np.array([0.1, 0.6, 0.25, 0.05])
    # Rangfolge 1, 2, 0, 3. Ohne Zufall zählt die richtige Art ganz.
    assert uncertainty.conformity_score(p, 2, "aps") == pytest.approx(0.85)
    assert uncertainty.aps_score(p, 2) == pytest.approx(0.85)
    # Mit Zufallsanteil u = 0,4 zählt sie zu 40 Prozent.
    assert uncertainty.conformity_score(p, 2, "aps_zufall", u=0.4) == pytest.approx(0.7)
    assert uncertainty.method_set(p, 0.85, "aps") == [1, 2]
    assert uncertainty.method_set(p, 0.7, "aps_zufall", u=0.4) == [1, 2]
    assert uncertainty.method_set(p, 0.69, "aps_zufall", u=0.4) == [1]


def test_raps_an_einem_beispiel() -> None:
    p = np.array([0.1, 0.6, 0.25, 0.05])
    strafe = Penalty(weight=0.5, from_rank=1)
    # Art 0 steht auf Rang 3: 0,85 + 0,5 · 0,1 + 0,5 · (3 − 1)
    assert uncertainty.conformity_score(p, 0, "raps", u=0.5, penalty=strafe) == pytest.approx(1.9)
    # Mit Aufschlag bleibt bei derselben Schwelle eine Art weniger in der Menge.
    # Werte ohne Aufschlag 0,3, 0,725, 0,9 und 0,975, mit Aufschlag 0,3, 1,225, 1,9, 2,475.
    assert uncertainty.method_set(p, 0.95, "aps_zufall", u=0.5) == [1, 2, 0]
    assert uncertainty.method_set(p, 0.95, "raps", u=0.5, penalty=strafe) == [1]
    assert uncertainty.method_set(p, 1.3, "raps", u=0.5, penalty=strafe) == [1, 2]


@pytest.mark.parametrize("verfahren", METHODS)
def test_menge_und_wert_passen_zusammen(verfahren: str) -> None:
    """Die richtige Art liegt genau dann in der Menge, wenn ihr Wert die Schwelle nicht
    übersteigt, außer sie ist der beste Kandidat, der immer dabei ist."""
    rng = np.random.default_rng(11)
    strafe = Penalty(0.05, 2)
    for _ in range(300):
        p = rng.dirichlet(np.full(12, 0.4))
        y = int(rng.integers(0, 12))
        u = float(rng.random())
        schwelle = float(rng.random()) * 1.2
        wert = uncertainty.conformity_score(p, y, verfahren, u, strafe)
        menge = uncertainty.method_set(p, schwelle, verfahren, u, strafe)
        assert menge, "nie leer"
        assert menge[0] == int(np.argmax(p))
        if y != int(np.argmax(p)):
            assert (y in menge) == (wert <= schwelle + 1e-12)


def _kuenstlich(
    rng: np.random.Generator, n: int, k: int = 15
) -> tuple[list[np.ndarray], list[int]]:
    """Kalibrierte Wahrscheinlichkeiten: die richtige Art wird aus ihnen gezogen."""
    probs = [rng.dirichlet(np.full(k, 0.3)) for _ in range(n)]
    labels = [int(rng.choice(k, p=p)) for p in probs]
    return probs, labels


@pytest.mark.parametrize("verfahren", METHODS)
def test_abdeckung_liegt_im_zugesicherten_bereich(verfahren: str) -> None:
    """Gemittelt über viele Aufteilungen liegt der Anteil der Werte bis zur Schwelle zwischen
    Niveau und Niveau plus 1 / (n + 1). Mit dem besten Kandidaten als Mindestmenge liegt
    die Abdeckung nie darunter."""
    rng = np.random.default_rng(2026)
    niveau, n_kal, n_pruef = 0.9, 199, 400
    strafe = Penalty(0.02, 3)
    anteil, mit_mindestmenge = [], []
    for _ in range(150):
        probs, labels = _kuenstlich(rng, n_kal + n_pruef)
        us = rng.random(n_kal + n_pruef)
        werte = [
            uncertainty.conformity_score(p, y, verfahren, float(u), strafe)
            for p, y, u in zip(probs, labels, us, strict=True)
        ]
        schwelle = uncertainty.conformal_threshold(werte[:n_kal], niveau)
        anteil.append(np.mean([w <= schwelle for w in werte[n_kal:]]))
        mengen = [
            uncertainty.method_set(p, schwelle, verfahren, float(u), strafe)
            for p, u in zip(probs[n_kal:], us[n_kal:], strict=True)
        ]
        mit_mindestmenge.append(
            np.mean([y in m for m, y in zip(mengen, labels[n_kal:], strict=True)])
        )
    oben = niveau + 1 / (n_kal + 1)
    # Streuung des Mittels über 150 Aufteilungen etwa 0,0018
    assert niveau - 0.006 <= float(np.mean(anteil)) <= oben + 0.006
    assert float(np.mean(mit_mindestmenge)) >= float(np.mean(anteil))


def test_lac_hat_die_kleinsten_mengen_bei_kalibrierten_daten() -> None:
    """LAC minimiert die mittlere Mengengröße unter allen Mengen mit dieser Abdeckung."""
    rng = np.random.default_rng(5)
    probs, labels = _kuenstlich(rng, 3000)
    us = rng.random(3000)
    groessen = {}
    for verfahren in ("lac", "aps", "aps_zufall"):
        werte = [
            uncertainty.conformity_score(p, y, verfahren, float(u))
            for p, y, u in zip(probs[:1000], labels[:1000], us[:1000], strict=True)
        ]
        schwelle = uncertainty.conformal_threshold(werte, 0.9)
        groessen[verfahren] = np.mean(
            [
                len(uncertainty.method_set(p, schwelle, verfahren, float(u)))
                for p, u in zip(probs[1000:], us[1000:], strict=True)
            ]
        )
    assert groessen["lac"] < groessen["aps_zufall"] < groessen["aps"]


def test_zufallsanteil_ist_je_kennung_fest() -> None:
    a = uncertainty.uniform_for("auftrag-1")
    assert a == uncertainty.uniform_for("auftrag-1")
    assert a != uncertainty.uniform_for("auftrag-2")
    werte = [uncertainty.uniform_for(f"k{i}") for i in range(2000)]
    assert min(werte) > 0
    assert max(werte) < 1
    assert abs(float(np.mean(werte)) - 0.5) < 0.03


def test_aufschlag_wird_abgestimmt() -> None:
    rng = np.random.default_rng(8)
    probs, labels = _kuenstlich(rng, 400)
    strafe = uncertainty.tune_penalty(probs, labels, 0.9, list(rng.random(400)))
    assert strafe.from_rank >= 1
    assert strafe.weight in (0.001, 0.01, 0.1, 0.2)


def test_unbekanntes_verfahren() -> None:
    with pytest.raises(ValueError, match="Unbekanntes Verfahren"):
        uncertainty.method_set(np.array([0.5, 0.5]), 0.5, "bayes")
