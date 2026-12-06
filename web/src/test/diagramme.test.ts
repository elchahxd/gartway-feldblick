import { describe, expect, it } from "vitest";
import { mitZahlformat, type Option } from "../diagramme/Diagramm";
import { klassenIntervall, wilson, zuverlaessigkeitOption } from "../qualitaet/diagramme";

type Achse = { type?: string; axisLabel?: { formatter?: (w: number) => string } };

describe("Zahlformat der Diagramme", () => {
  it("formatiert Wertachsen nach der Sprache und lässt Kategorien und eigene Formate stehen", () => {
    const eigen = (w: number) => `${w} Stück`;
    const option = {
      xAxis: { type: "category", data: ["a"] },
      yAxis: [{ type: "value" }, { type: "value", axisLabel: { formatter: eigen } }],
    } as Option;
    const deutsch = new Intl.NumberFormat("de-DE");
    const ergebnis = mitZahlformat(option, (w) => deutsch.format(w)) as { xAxis: Achse; yAxis: Achse[] };
    expect(ergebnis.xAxis.axisLabel).toBeUndefined();
    expect(ergebnis.yAxis[0]?.axisLabel?.formatter?.(0.95)).toBe("0,95");
    expect(ergebnis.yAxis[1]?.axisLabel?.formatter).toBe(eigen);
  });
});

describe("Intervalle im Zuverlässigkeitsdiagramm", () => {
  it("rechnet Wilson wie der Server, auch am Rand", () => {
    // Werte aus app/src/feldblick/validation/metrics.py::wilson.
    const [unten, oben] = wilson(56, 56);
    expect(unten).toBeCloseTo(0.9358, 4);
    expect(oben).toBe(1);
    const [null0, oben0] = wilson(0, 10);
    expect(null0).toBe(0);
    expect(oben0).toBeCloseTo(0.2775, 4);
    const [u, o] = wilson(30, 60);
    expect(u).toBeCloseTo(0.3774, 4);
    expect(o).toBeCloseTo(0.6226, 4);
    expect(klassenIntervall({ wahrscheinlichkeit: 0.6, trefferquote: 0.5, anzahl: 60 })).toEqual(wilson(30, 60));
  });

  it("zeichnet Fehlerbalken nur für Klassen mit mindestens fünf Bildern", () => {
    const punkte = [
      { wahrscheinlichkeit: 0.55, trefferquote: 0.5, anzahl: 60 },
      { wahrscheinlichkeit: 0.95, trefferquote: 1, anzahl: 3 },
    ];
    const option = zuverlaessigkeitOption([{ name: "nachher", farbe: "#D55E00", punkte }], {
      x: "x",
      y: "y",
      anzahl: "n",
      tipp: () => [],
    }) as { series: { name: string; data: number[][] }[] };
    const balken = option.series.find((s) => s.name === "nachher intervall");
    expect(balken?.data).toEqual([[0.55, ...wilson(30, 60)]]);
  });
});
