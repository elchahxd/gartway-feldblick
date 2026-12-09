// @vitest-environment node
/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { uebersetzungFuer } from "../i18n";
import {
  GROB_AB_M,
  istGrob,
  kreis,
  kreisUmfang,
  ortshinweis,
  spanne,
  umfangDerOrte,
  umschliesst,
} from "../karte/ortsunsicherheit";

const DE = uebersetzungFuer("de", () => undefined);
const EN = uebersetzungFuer("en", () => undefined);

/* Fotoorte der Demo aus dem Manifest. Dort teilen sich viele Fotos eine verallgemeinerte Koordinate. */
const DEMO = JSON.parse(readFileSync(new URL("../../../daten/demo/manifest.json", import.meta.url), "utf8")) as {
  fotos: { erhebung: string; ort: { lat: number; lon: number; genauigkeit_m?: number } | null }[];
};

/* Entfernung zweier Orte auf der Kugel in Metern. */
function entfernung(a: [number, number], b: [number, number]): number {
  const grad = Math.PI / 180;
  const dLat = (b[1] - a[1]) * grad;
  const dLon = (b[0] - a[0]) * grad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * grad) * Math.cos(b[1] * grad) * Math.sin(dLon / 2) ** 2;
  return 2 * 6_371_008.8 * Math.asin(Math.sqrt(h));
}

describe("Schwelle der großen Ortsunsicherheit", () => {
  it("liegt bei 100 Metern", () => {
    expect(GROB_AB_M).toBe(100);
  });

  it("trennt die Ortung eines Geräts von einem verallgemeinerten Ort", () => {
    expect(istGrob(5)).toBe(false);
    expect(istGrob(30)).toBe(false);
    expect(istGrob(99.9)).toBe(false);
    expect(istGrob(100)).toBe(true);
    expect(istGrob(6000)).toBe(true);
  });

  it("gilt nicht ohne Angabe und nicht für Werte, die keine Zahl sind", () => {
    expect(istGrob(null)).toBe(false);
    expect(istGrob(undefined)).toBe(false);
    expect(istGrob(Number.NaN)).toBe(false);
    expect(istGrob(Number.POSITIVE_INFINITY)).toBe(false);
  });
});

describe("Halbmesser für die Anzeige", () => {
  it.each([
    [100, 100, "m"],
    [104, 100, "m"],
    [150, 150, "m"],
    [994, 990, "m"],
    [996, 1, "km"],
    [1000, 1, "km"],
    [6000, 6, "km"],
    [6400, 6.4, "km"],
    [9960, 10, "km"],
    [10000, 10, "km"],
    [12600, 13, "km"],
  ] as const)("%d m erscheint als %d %s", (meter, wert, einheit) => {
    expect(spanne(meter)).toEqual({ wert, einheit });
  });
});

describe("Hinweis zum Ort", () => {
  it("nennt bei einem verallgemeinerten Ort den Halbmesser in beiden Sprachen", () => {
    expect(ortshinweis(DE, 6000, "IMPORT")).toBe("Ort verallgemeinert, etwa ± 6 km");
    expect(ortshinweis(EN, 6000, "IMPORT")).toBe("Location generalised, about ± 6 km");
    expect(ortshinweis(DE, 10000, "IMPORT")).toBe("Ort verallgemeinert, etwa ± 10 km");
  });

  it("schreibt Nachkommastellen in der Schreibweise der Sprache", () => {
    expect(ortshinweis(DE, 6400, "IMPORT")).toBe("Ort verallgemeinert, etwa ± 6,4 km");
    expect(ortshinweis(EN, 6400, "IMPORT")).toBe("Location generalised, about ± 6.4 km");
  });

  it("nennt eine grobe Ortung ungenau statt verallgemeinert", () => {
    expect(ortshinweis(DE, 250, "EXIF")).toBe("Ort ungenau, etwa ± 250 m");
    expect(ortshinweis(EN, 250, "DEVICE")).toBe("Location imprecise, about ± 250 m");
    expect(ortshinweis(DE, 6000, null)).toBe("Ort ungenau, etwa ± 6 km");
  });

  it("entfällt bei genauer Ortung und ohne Angabe", () => {
    expect(ortshinweis(DE, 5, "EXIF")).toBeNull();
    expect(ortshinweis(DE, 5, "IMPORT")).toBeNull();
    expect(ortshinweis(DE, null, "IMPORT")).toBeNull();
    expect(ortshinweis(DE, undefined, undefined)).toBeNull();
  });
});

describe("Kreis der Ortsunsicherheit", () => {
  const ort: [number, number] = [12.35, 51.25];

  it("ist ein geschlossener Ring, dessen Punkte den Halbmesser vom Ort entfernt liegen", () => {
    const flaeche = kreis(ort[0], ort[1], 6000);
    const ring = flaeche.geometry.coordinates[0] ?? [];
    expect(ring).toHaveLength(73);
    expect(ring[0]).toEqual(ring[72]);
    for (const punkt of ring) {
      expect(Math.abs(entfernung(ort, punkt as [number, number]) - 6000)).toBeLessThan(1);
    }
    expect(flaeche.properties).toEqual({ radius_m: 6000 });
  });

  it("hat in hohen Breiten denselben Halbmesser am Boden", () => {
    const hoch: [number, number] = [18.95, 69.65];
    const ring = kreis(hoch[0], hoch[1], 10000).geometry.coordinates[0] ?? [];
    for (const punkt of ring) {
      expect(Math.abs(entfernung(hoch, punkt as [number, number]) - 10000)).toBeLessThan(1);
    }
  });

  it("liegt ganz in seinem Umfang, und der Umfang berührt ihn an allen vier Seiten", () => {
    const umfang = kreisUmfang(ort[0], ort[1], 6000);
    const ring = kreis(ort[0], ort[1], 6000).geometry.coordinates[0] ?? [];
    for (const [lon = 0, lat = 0] of ring) {
      expect(lon).toBeGreaterThanOrEqual(umfang[0] - 1e-9);
      expect(lat).toBeGreaterThanOrEqual(umfang[1] - 1e-9);
      expect(lon).toBeLessThanOrEqual(umfang[2] + 1e-9);
      expect(lat).toBeLessThanOrEqual(umfang[3] + 1e-9);
    }
    expect(entfernung(ort, [ort[0], umfang[3]])).toBeCloseTo(6000, 0);
    expect(entfernung(ort, [ort[0], umfang[1]])).toBeCloseTo(6000, 0);
    expect(entfernung(ort, [umfang[2], ort[1]])).toBeCloseTo(6000, -1);
    expect(entfernung(ort, [umfang[0], ort[1]])).toBeCloseTo(6000, -1);
  });
});

describe("Umfang der Fotoorte", () => {
  it("ist ohne Orte leer", () => {
    expect(umfangDerOrte([])).toBeNull();
  });

  it("umschließt genaue Orte ohne Zugabe", () => {
    expect(
      umfangDerOrte([
        { lon: 12.3, lat: 51.2, genauigkeit: 5 },
        { lon: 12.4, lat: 51.3, genauigkeit: null },
      ]),
    ).toEqual([12.3, 51.2, 12.4, 51.3]);
  });

  it("nimmt einen groben Ort mit seinem ganzen Kreis auf", () => {
    const umfang = umfangDerOrte([
      { lon: 12.3, lat: 51.2, genauigkeit: 5 },
      { lon: 12.35, lat: 51.25, genauigkeit: 6000 },
    ]);
    expect(umfang).not.toBeNull();
    expect(umfang && umschliesst(umfang, kreisUmfang(12.35, 51.25, 6000))).toBe(true);
    expect(umfang && umschliesst(umfang, [12.3, 51.2, 12.3, 51.2])).toBe(true);
  });

  it("gibt den Fotos der Demo bei Eindhoven einen Ausschnitt, obwohl alle dieselbe Koordinate tragen", () => {
    const orte = DEMO.fotos
      .filter((f) => f.erhebung === "bluehflaeche" && f.ort)
      .map((f) => ({ lon: f.ort?.lon ?? 0, lat: f.ort?.lat ?? 0, genauigkeit: f.ort?.genauigkeit_m }));
    expect(orte.length).toBeGreaterThan(1);
    expect(new Set(orte.map((o) => `${o.lon} ${o.lat}`)).size).toBe(1);
    const umfang = umfangDerOrte(orte);
    expect(umfang).not.toBeNull();
    if (!umfang) return;
    const mitte: [number, number] = [orte[0]?.lon ?? 0, orte[0]?.lat ?? 0];
    expect(entfernung(mitte, [mitte[0], umfang[3]])).toBeCloseTo(10000, 0);
    expect(umfang[2] - umfang[0]).toBeGreaterThan(0.2);
  });
});

describe("Umschließen", () => {
  it("verlangt den inneren Umfang ganz im äußeren", () => {
    expect(umschliesst([0, 0, 10, 10], [1, 1, 9, 9])).toBe(true);
    expect(umschliesst([0, 0, 10, 10], [0, 0, 10, 10])).toBe(true);
    expect(umschliesst([0, 0, 10, 10], [-1, 1, 9, 9])).toBe(false);
    expect(umschliesst([0, 0, 10, 10], [1, 1, 9, 11])).toBe(false);
  });
});
