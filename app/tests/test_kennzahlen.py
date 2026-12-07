"""Kennzahlen der Validierung gegen von Hand gerechnete Kleinstfälle."""

from __future__ import annotations

import math

import numpy as np
import pytest

from feldblick.analysis import uncertainty
from feldblick.validation import evaluate, metrics
from feldblick.validation.evaluate import Row


def test_ece_von_hand() -> None:
    # Klasse 0,9: Trefferquote 0,5 bei mittlerer Wahrscheinlichkeit 0,9, Abstand 0,4, Anteil 1/2.
    # Klasse 0,6: Trefferquote 1,0 bei 0,6, Abstand 0,4, Anteil 1/2. ECE = 0,2 + 0,2 = 0,4.
    ergebnis = metrics.expected_calibration_error(
        [0.9, 0.9, 0.6, 0.6], [True, False, True, True], bins=10
    )
    assert ergebnis.ece == pytest.approx(0.4)
    assert [b["anzahl"] for b in ergebnis.bins] == [2, 2]
    assert ergebnis.bins[0]["trefferquote"] == pytest.approx(1.0)
    assert ergebnis.bins[1]["wahrscheinlichkeit"] == pytest.approx(0.9)
    # Jede Klasse trägt das Wilson-Intervall ihrer Trefferquote, 1 von 2 ergibt 0,095 bis 0,905.
    assert ergebnis.bins[1]["unten"] == pytest.approx(0.0945, abs=1e-4)
    assert ergebnis.bins[1]["oben"] == pytest.approx(0.9055, abs=1e-4)
    assert ergebnis.bins[0]["oben"] == 1.0
    perfekt = metrics.expected_calibration_error([1.0, 1.0, 0.0], [True, True, False], bins=10)
    assert perfekt.ece == pytest.approx(0.0)


def test_aps_abdeckung_von_hand() -> None:
    p = np.array([0.5, 0.3, 0.2])
    # Kumuliert 0,5, 0,8 und 1,0. Richtige Klasse 1 ergibt den Wert 0,8.
    assert uncertainty.aps_score(p, 1) == pytest.approx(0.8)
    assert uncertainty.aps_score(p, 0) == pytest.approx(0.5)
    assert math.isinf(uncertainty.aps_score(p, -1))
    # Neun Kalibrierwerte, Niveau 0,8: Rang ceil(10 · 0,8) = 8, also der achtkleinste Wert.
    werte = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
    assert uncertainty.conformal_threshold(werte, 0.8) == pytest.approx(0.8)
    assert uncertainty.prediction_set(p, 0.8) == [0, 1]
    assert uncertainty.prediction_set(p, 0.4) == [0]
    mengen = [[0, 1], [0], [2, 0, 1]]
    ergebnis = metrics.set_metrics(mengen, [1, 1, -1])
    assert ergebnis == {"abdeckung": pytest.approx(1 / 3), "mittlere_groesse": pytest.approx(2.0)}


def test_f1_bei_iou_von_hand() -> None:
    a = [0.0, 0.0, 10.0, 10.0]
    b = [5.0, 0.0, 15.0, 10.0]
    # Schnitt 50, Vereinigung 150.
    assert metrics.iou(a, b) == pytest.approx(1 / 3)
    assert metrics.match([(b, 0.9)], [a], 0.3) == metrics.Matches(1, 0, 0)
    assert metrics.match([(b, 0.9)], [a], 0.4) == metrics.Matches(0, 1, 1)
    # Zwei Vorhersagen auf denselben Rahmen, nur die bessere Bewertung zählt.
    doppelt = metrics.match([(a, 0.5), (a, 0.9)], [a], 0.5)
    assert doppelt == metrics.Matches(1, 1, 0)
    werte = metrics.precision_recall_f1(tp=3, fp=1, fn=2)
    assert werte["praezision"] == pytest.approx(0.75)
    assert werte["trefferquote"] == pytest.approx(0.6)
    assert werte["f1"] == pytest.approx(2 * 0.75 * 0.6 / 1.35)


def test_bootstrap_mit_festem_startwert() -> None:
    werte = [0, 1] * 50
    erstes = metrics.bootstrap_mean(werte)
    zweites = metrics.bootstrap_mean(werte)
    assert erstes == zweites
    # Standardfehler sqrt(0,25 / 100) = 0,05, also etwa 0,40 bis 0,60.
    assert erstes["unten"] == pytest.approx(0.40, abs=0.02)
    assert erstes["oben"] == pytest.approx(0.60, abs=0.02)
    anderer = metrics.bootstrap_mean(werte, seed=7)
    assert anderer != erstes
    assert metrics.bootstrap_mean([1, 1, 1]) == {"unten": 1.0, "oben": 1.0}


def test_anteile_mit_wilson_ohne_punktintervall() -> None:
    # Von Hand nach Wilson mit z = 1,96: 56 von 56 ergeben 0,9358 bis 1.
    alle = metrics.proportion_interval([True] * 56)
    assert alle["unten"] == pytest.approx(0.9358, abs=1e-4)
    assert alle["oben"] == 1.0
    keiner = metrics.proportion_interval([False] * 20)
    assert keiner["unten"] == 0.0
    assert keiner["oben"] == pytest.approx(0.1611, abs=1e-4)
    # 50 von 100 ergeben 0,4038 bis 0,5962.
    haelfte = metrics.wilson(50, 100)
    assert haelfte["unten"] == pytest.approx(0.4038, abs=1e-4)
    assert haelfte["oben"] == pytest.approx(0.5962, abs=1e-4)
    # Werte außer 0 und 1 gehen weiter in den Bootstrap.
    assert metrics.proportion_interval([0.2, 0.4]) == metrics.bootstrap_mean([0.2, 0.4])


def test_weitere_kennzahlen_von_hand() -> None:
    assert metrics.top_k([[2, 0, 1], [1, 2, 0]], [0, 0], 1) == [False, False]
    assert metrics.top_k([[2, 0, 1], [1, 2, 0]], [0, 0], 2) == [True, False]
    # (0,3² + 0,2² + 0,1²) = 0,14, fehlende Klasse 1 + Summe der Quadrate.
    assert metrics.brier([[0.7, 0.2, 0.1]], [0]) == pytest.approx(0.14)
    assert metrics.brier([[0.5, 0.5]], [-1]) == pytest.approx(1.5)
    assert metrics.adjusted_rand_index([0, 0, 1, 1], [5, 5, 7, 7]) == pytest.approx(1.0)
    assert metrics.adjusted_rand_index([0, 0, 1, 1], [0, 1, 0, 1]) == pytest.approx(-0.5)
    wahr = ["a", "a", "b", "b"]
    vorhergesagt = ["a", "b", "b", "b"]
    assert metrics.confusion_matrix(wahr, vorhergesagt, ["a", "b"]) == [[1, 1], [0, 2]]
    # F1 a = 2/3, F1 b = 0,8.
    assert metrics.macro_f1(wahr, vorhergesagt, ["a", "b"]) == pytest.approx((2 / 3 + 0.8) / 2)
    kurve = metrics.accuracy_coverage([0.9, 0.8, 0.2, 0.1], [True, True, False, True], steps=4)
    assert [p["genauigkeit"] for p in kurve] == pytest.approx([1.0, 1.0, 2 / 3, 0.75])
    assert metrics.per_class_mean([True, False, True], ["x", "x", "y"]) == pytest.approx(0.75)
    assert metrics.runtime([10, 20, 30]) == {"median_ms": 20.0, "p90_ms": pytest.approx(28.0)}


def _art(eid: str, teil: str, wahr: int, schluessel: list[int], werte: list[float]) -> Row:
    return Row(
        external_id=eid,
        split=teil,
        expected={"taxon_key": wahr, "gattung": "G", "familie": "F"},
        predicted={"keys": schluessel, "werte": werte},
    )


def test_kalibrierung_nur_aus_dem_kalibrierteil() -> None:
    rng = np.random.default_rng(3)
    kalibrierung = []
    for i in range(60):
        werte = list(rng.normal(0, 1, 5) * 4)
        kalibrierung.append(_art(f"k{i}", "kalibrierung", 1, [1, 2, 3, 4, 5], werte))
    pruefung = [_art("p0", "pruefung", 1, [1, 2, 3, 4, 5], [5.0, 1.0, 0.0, 0.0, 0.0])]
    andere = [_art("p0", "pruefung", 2, [1, 2, 3, 4, 5], [0.0, 5.0, 1.0, 0.0, 0.0])]
    taxa = evaluate.Taxonomy(genus={1: "G", 2: "G"}, family={1: "F", 2: "F"})
    eins = evaluate.species(kalibrierung + pruefung, taxa, (0.8, 0.9))
    zwei = evaluate.species(kalibrierung + andere, taxa, (0.8, 0.9))
    assert eins["temperatur"] == zwei["temperatur"]
    assert eins["mengen"]["90"]["schwelle"] == zwei["mengen"]["90"]["schwelle"]
    assert eins["anzahl"] == {"kalibrierteil": 60, "pruefteil": 1}
    assert eins["top1"] == 1.0
    assert eins["gattung"] == 1.0


def test_mengen_aller_verfahren_im_vergleich() -> None:
    """Die Auswertung vergleicht alle Verfahren, `mengen` bleibt der Standard je Niveau."""
    rng = np.random.default_rng(5)
    zeilen = []
    for i in range(400):
        teil = "kalibrierung" if i < 200 else "pruefung"
        wahr = 1 + i % 4
        werte = list(rng.normal(0, 1, 4))
        werte[wahr - 1] += 2.0
        zeilen.append(_art(f"e{i}", teil, wahr, [1, 2, 3, 4], werte))
    taxa = evaluate.Taxonomy(occurrences={1: 1000, 2: 800, 3: 5, 4: 2})
    ergebnis = evaluate.species(zeilen, taxa, (0.8, 0.9))
    assert ergebnis["mengen_verfahren"] == "lac"
    assert set(ergebnis["mengen_vergleich"]) == {"lac", "aps", "aps_zufall", "raps"}
    assert ergebnis["mengen"] == ergebnis["mengen_vergleich"]["lac"]
    stufe = ergebnis["mengen"]["90"]
    assert stufe["band"] == [0.9, pytest.approx(0.9 + 1 / 201, abs=1e-5)]
    assert stufe["haeufige_arten"]["anzahl"] == stufe["seltene_arten"]["anzahl"] == 100
    assert 0 <= stufe["einzelmengen"] <= 1
    assert stufe["median_groesse"] >= 1
    raps = ergebnis["mengen_raps"]
    assert raps["abstimmteil"] + raps["kalibrierteil"] == 200
    # LAC hat bei denselben Daten keine größeren Mengen als APS ohne Zufallsanteil.
    vergleich = ergebnis["mengen_vergleich"]
    assert vergleich["lac"]["90"]["mittlere_groesse"] <= vergleich["aps"]["90"]["mittlere_groesse"]


def test_vorwissen_gewicht_aus_dem_kalibrierteil() -> None:
    zeilen = []
    vorwissen = {}
    for i in range(40):
        teil = "kalibrierung" if i < 20 else "pruefung"
        wahr = 1 + i % 2
        # Das Bild trennt die beiden Arten nicht, das Vorwissen schon.
        zeilen.append(_art(f"e{i}", teil, wahr, [1, 2, 3], [1.0, 1.0, 0.0]))
        vorwissen[f"e{i}"] = [0.8, 0.1, 0.1] if wahr == 1 else [0.1, 0.8, 0.1]
    ergebnis = evaluate.species(zeilen, evaluate.Taxonomy(), (0.9,), vorwissen, (0.0, 0.5, 1.0))
    wirkung = ergebnis["vorwissen"]
    assert wirkung["gewicht"] == 1.0
    assert wirkung["mit"]["top1"] == 1.0
    assert wirkung["ohne"]["top1"] == 0.5


def test_vorwissen_ohne_das_jahr_der_beobachtung() -> None:
    """Einträge der Prüfsätze sind Beobachtungen aus GBIF und zählen nicht in ihr Vorwissen."""
    from feldblick.validation.prior import prior_years

    assert prior_years("2026-04-12", 25) == (2001, 2025)
    assert prior_years("2019", 10) == (2009, 2018)
    assert prior_years("", 25) == (2001, 2025)


async def test_vorwissen_je_bundesland_gilt_nur_fuer_seinen_zeitraum(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Zwei Beobachtungen aus verschiedenen Jahren im selben Bundesland fragen zwei Zeiträume ab.

    Das Vorwissen eines Eintrags hängt nicht davon ab, welche Einträge vor ihm stehen."""
    from types import SimpleNamespace
    from typing import Any

    from feldblick.analysis import species
    from feldblick.analysis.prior import Counts
    from feldblick.instance import InstanceSettings
    from feldblick.validation import prior as vprior

    abfragen: list[tuple[str, tuple[int, int]]] = []

    def facette(werte: dict[int, int]) -> SimpleNamespace:
        counts = [{"name": str(k), "count": v} for k, v in werte.items()]
        return SimpleNamespace(content={"facets": [{"counts": counts}]})

    class Gbif:
        def __init__(self, *_a: Any, **_k: Any) -> None:
            pass

        async def region_of(self, _cell: Any) -> SimpleNamespace:
            return SimpleNamespace(content=[{"type": "GADM1", "id": "DEU.3_1", "title": "Berlin"}])

        async def species_in_region(self, gid: str, years: tuple[int, int]) -> SimpleNamespace:
            abfragen.append((gid, years))
            # Art 111 hat je Jahr von 2010 bis 2024 eine Meldung im Bundesland.
            treffer = sum(1 for jahr in range(years[0], years[1] + 1) if 2010 <= jahr <= 2024)
            return facette({111: treffer, 222: 50})

        async def species_near(self, _cell: Any, _radius: float, _years: Any) -> SimpleNamespace:
            return facette({222: 5})

    async def einstellungen(_db: Any) -> InstanceSettings:
        return InstanceSettings()

    async def deutschland(_db: Any, _list_id: Any) -> tuple[Counts, int]:
        return Counts({111: 1000, 222: 1000}, 2000), 100

    class Datenbank:
        async def scalar(self, *_a: Any, **_k: Any) -> None:
            return None

    monkeypatch.setattr(species, "instance_settings", einstellungen)
    monkeypatch.setattr(vprior, "_national", deutschland)
    monkeypatch.setattr(vprior, "Gbif", Gbif)

    def eintrag(nummer: int, jahr: int, breite: float) -> Row:
        return Row(
            f"e{nummer}",
            "test",
            {"zelle": {"lat": breite, "lon": 13.4}, "beobachtet": f"{jahr}-06-01"},
            {"keys": [111, 222]},
        )

    eintraege = [eintrag(1, 2025, 52.52), eintrag(2, 2015, 52.45)]
    gemeinsam = await vprior.priors_for(Datenbank(), None, eintraege, "liste")  # type: ignore[arg-type]
    assert abfragen == [("DEU.3_1", (2000, 2024)), ("DEU.3_1", (1990, 2014))]
    abfragen.clear()
    allein = await vprior.priors_for(Datenbank(), None, eintraege[1:], "liste")  # type: ignore[arg-type]
    assert abfragen == [("DEU.3_1", (1990, 2014))]
    assert gemeinsam["e2"] == pytest.approx(allein["e2"])


def test_bericht_nennt_den_zeitraum_des_vorwissens() -> None:
    """Nur eine Auswertung mit Vorwissen aus den Vorjahren trägt den Satz im Bericht."""
    from feldblick.validation.report import _prior_text

    block = {"top1": 0.9, "top1_ki": None, "top5": 1.0, "mengen": {}}
    vorwissen = {
        "status": "gemessen",
        "gewicht": 0.75,
        "eintraege_kalibrierteil": 10,
        "eintraege_pruefteil": 20,
        "ohne": block,
        "mit": block,
    }
    satz = "nur Fundmeldungen aus den Jahren vor der Beobachtung"
    assert satz not in "\n".join(_prior_text(vorwissen))
    assert satz in "\n".join(_prior_text({**vorwissen, "zeitraum": "vorjahre"}))
    assert _prior_text({"status": "zu_wenig"}) == []


def _rahmen(eid: str, teil: str, wahr: list[list[float]], vorhergesagt: list[list[float]]) -> Row:
    return Row(
        external_id=eid,
        split=teil,
        expected={"rahmen": wahr, "anzahl": len(wahr)},
        predicted={"rahmen": vorhergesagt},
    )


def test_schwelle_der_erkennung_aus_dem_kalibrierteil() -> None:
    box = [0.0, 0.0, 10.0, 10.0]
    falsch = [50.0, 50.0, 60.0, 60.0]
    # Im Kalibrierteil sind alle Treffer sicher und alle Fehlalarme unsicher.
    kalibrierung = [_rahmen("k", "kalibrierung", [box], [[*box, 0.9], [*falsch, 0.2]])]
    pruefung = [_rahmen("p", "pruefung", [box], [[*box, 0.95], [*falsch, 0.1]])]
    ergebnis = evaluate.boxes(kalibrierung + pruefung, (0.4, 0.5))
    assert 0.2 < ergebnis["schwelle"] <= 0.9
    assert ergebnis["iou"]["0.5"]["f1"] == 1.0
    assert ergebnis["mae_anzahl"] == 0.0


def test_bildzuordnung_genauigkeit_und_matrix() -> None:
    klassen = evaluate.CAPTURE_CLASSES
    zeilen = []
    for i, wahr in enumerate(["CLOSEUP", "CLOSEUP", "AERIAL", "TOPDOWN"]):
        vorhersage = "CLOSEUP" if i < 3 else "TOPDOWN"
        werte = {c: (0.6 if c == vorhersage else 0.1) for c in klassen}
        zeilen.append(Row(f"b{i}", "pruefung", {"klasse": wahr}, {"werte": werte}))
    ergebnis = evaluate.capture_kind(zeilen)
    assert ergebnis["genauigkeit"] == 0.75
    matrix = ergebnis["verwechslungsmatrix"]
    assert matrix[klassen.index("AERIAL")][klassen.index("CLOSEUP")] == 1
    assert matrix[klassen.index("CLOSEUP")][klassen.index("CLOSEUP")] == 2


def test_je_art_und_fehlerbeispiele() -> None:
    kalibrierung = [
        _art(
            f"k{i}",
            "kalibrierung",
            1 + i % 3,
            [1, 2, 3],
            [3.0 if j == i % 3 else 0.0 for j in range(3)],
        )
        for i in range(30)
    ]
    pruefung = [
        _art("p0", "pruefung", 1, [1, 2, 3], [4.0, 0.0, 0.0]),
        _art("p1", "pruefung", 1, [1, 2, 3], [0.0, 5.0, 0.0]),
        _art("p2", "pruefung", 2, [1, 2, 3], [0.0, 4.0, 0.0]),
        _art("p3", "pruefung", 3, [1, 2, 3], [0.0, 2.0, 1.0]),
    ]
    taxa = evaluate.Taxonomy(names={1: "Achillea", 2: "Bellis", 3: "Centaurea"})
    ergebnis = evaluate.species(kalibrierung + pruefung, taxa, (0.9,))
    je_art = {z["name"]: z for z in ergebnis["je_art"]}
    assert list(je_art) == ["Achillea", "Bellis", "Centaurea"]
    assert je_art["Achillea"]["anzahl"] == 2
    assert je_art["Achillea"]["top1"] == 0.5
    assert je_art["Achillea"]["verwechselt_mit"] == "Bellis"
    assert je_art["Bellis"]["verwechselt_mit"] is None
    assert je_art["Centaurea"]["verwechselt_anzahl"] == 1
    fehler = ergebnis["fehler"]
    assert [f["eintrag"] for f in fehler] == ["p1", "p3"]
    assert fehler[0]["erwartet"] == "Achillea"
    assert fehler[0]["vorhergesagt"] == "Bellis"
    assert fehler[0]["wahrscheinlichkeit"] >= fehler[1]["wahrscheinlichkeit"]
    assert all(isinstance(f["in_menge"], bool) for f in fehler)
