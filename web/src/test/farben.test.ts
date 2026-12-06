// @vitest-environment node
/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { kontrast } from "../api/sitzung";

const QUELLE = readFileSync(new URL("../styles/tokens.css", import.meta.url), "utf8");
const quelle = (pfad: string) => readFileSync(new URL(pfad, import.meta.url), "utf8");

/* Löst eine Variable aus tokens.css bis zum Hexwert auf. */
function farbe(name: string): string {
  const treffer = new RegExp(`--${name}:\\s*([^;]+);`).exec(QUELLE);
  if (!treffer?.[1]) throw new Error(`Variable --${name} fehlt`);
  const wert = treffer[1].trim();
  const verweis = /^var\(--([\w-]+)\)$/.exec(wert);
  if (verweis?.[1]) return farbe(verweis[1]);
  if (!/^#[0-9a-f]{6}$/i.test(wert)) throw new Error(`--${name} ist kein Hexwert: ${wert}`);
  return wert;
}

const PAARE: [string, string][] = [
  ["text", "grund"],
  ["text", "flaeche"],
  ["text", "flaeche-zwei"],
  ["text-zwei", "grund"],
  ["text-zwei", "flaeche-zwei"],
  ["text-leise", "grund"],
  ["text-leise", "flaeche"],
  ["text-leise", "flaeche-zwei"],
  ["akzent-text", "akzent"],
  ["text-auf-dunkel", "lichttisch"],
  ["text-auf-dunkel-zwei", "lichttisch"],
  ["erfolg", "erfolg-flaeche"],
  ["warnung", "warnung-flaeche"],
  ["fehler", "fehler-flaeche"],
  ["hinweis", "hinweis-flaeche"],
  ["unsicher", "unsicher-flaeche"],
];

describe("Farben", () => {
  it("berechnet den Kontrast nach WCAG", () => {
    expect(kontrast("#000000", "#ffffff")).toBeCloseTo(21, 5);
    expect(kontrast("#777777", "#ffffff")).toBeCloseTo(4.48, 2);
  });

  it.each(PAARE)("%s auf %s erreicht mindestens 4,5 zu 1", (vorne, hinten) => {
    expect(kontrast(farbe(vorne), farbe(hinten))).toBeGreaterThanOrEqual(4.5);
  });

  it("führt die Datenfarben nach Okabe-Ito in fester Reihenfolge", () => {
    const reihe = [1, 2, 3, 4, 5, 6, 7, 8].map((i) => farbe(`daten-${i}`));
    expect(reihe).toEqual(["#0072b2", "#e69f00", "#009e73", "#cc79a7", "#56b4e9", "#d55e00", "#f0e442", "#000000"]);
  });
});

/*
 * Statusfarben stehen als Text in Abzeichen und Meldungen auf ihrer eigenen Fläche und als Symbol
 * mit Text auf jeder hellen Fläche der Oberfläche. Text braucht 4,5 zu 1 (WCAG 1.4.3).
 */
const STATUS = ["erfolg", "warnung", "fehler", "hinweis", "unsicher"];
const HELLE_FLAECHEN = ["flaeche", "grund", "flaeche-zwei"];

describe("Statusfarben", () => {
  const paare = STATUS.flatMap((status) => [...HELLE_FLAECHEN, `${status}-flaeche`].map((flaeche) => [status, flaeche]));
  it.each(paare)("%s als Text auf %s erreicht mindestens 4,5 zu 1", (status, flaeche) => {
    expect(kontrast(farbe(status), farbe(flaeche))).toBeGreaterThanOrEqual(4.5);
  });
});

/*
 * Linien und Punkte der Diagramme tragen ihre Aussage allein durch die Farbe auf der Fläche der
 * Tafel und brauchen deshalb 3 zu 1 gegen sie (WCAG 1.4.11). Welche Datenfarben das sind, steht
 * in den Diagrammen selbst. Der Test liest sie dort, damit eine neue Reihe nicht unbemerkt bleibt.
 */
function linienfarben(): number[] {
  const reihe = /REIHE = \{([^}]+)\}/.exec(quelle("../qualitaet/diagramme.ts"))?.[1] ?? "";
  const ausReihe = [...reihe.matchAll(/\w+: (\d)/g)].map((t) => Number(t[1]));
  const direkt = ["../qualitaet/Vergleich.tsx", "../qualitaet/Beobachtung.tsx"].flatMap((pfad) =>
    [...quelle(pfad).matchAll(/f\.daten\[(\d)\]/g)].map((t) => Number(t[1])),
  );
  return [...new Set([...ausReihe, ...direkt])].sort();
}

describe("Datenfarben", () => {
  it("findet die Reihen der Diagramme", () => {
    expect(linienfarben()).toEqual([0, 2, 3, 5]);
  });

  it.each(linienfarben().map((i) => [`daten-${i + 1}`]))("%s als Linie und Punkt erreicht 3 zu 1 auf der Tafel", (name) => {
    expect(kontrast(farbe(name), farbe("flaeche"))).toBeGreaterThanOrEqual(3);
  });

  it("führt Balken und Flächen im Akzent mit mindestens 3 zu 1", () => {
    for (const flaeche of HELLE_FLAECHEN) expect(kontrast(farbe("akzent"), farbe(flaeche))).toBeGreaterThanOrEqual(3);
  });

  /* Helle Okabe-Ito-Farben erscheinen nur flächig mit Legende und gleichwertiger Tabelle oder Liste. */
  it("kennt die Datenfarben unter 3 zu 1 auf der Tafel", () => {
    const schwach = [1, 2, 3, 4, 5, 6, 7, 8].map((i) => `daten-${i}`).filter((n) => kontrast(farbe(n), farbe("flaeche")) < 3);
    expect(schwach).toEqual(["daten-2", "daten-5", "daten-7"]);
    expect(linienfarben().map((i) => `daten-${i + 1}`).filter((n) => schwach.includes(n))).toEqual([]);
  });

  it("ordnet viridis nach Helligkeit, die Skala bleibt in Graustufen lesbar", () => {
    const stufen = Array.from({ length: 9 }, (_, i) => farbe(`viridis-${i}`));
    for (let i = 1; i < stufen.length; i += 1) {
      expect(kontrast(stufen[i] as string, "#000000")).toBeGreaterThan(kontrast(stufen[i - 1] as string, "#000000"));
    }
    expect(kontrast(stufen[0] as string, stufen[8] as string)).toBeGreaterThanOrEqual(10);
  });
});

describe("Regel für die Akzentfarbe", () => {
  /* Dieselbe Regel wie feldblick.colors.check_accent auf dem Server. */
  function reicht(farbwert: string): boolean {
    const flaeche = Math.min(kontrast(farbwert, "#ffffff"), kontrast(farbwert, "#f7f8f7"));
    const schrift = Math.max(kontrast(farbwert, "#ffffff"), kontrast(farbwert, "#161a18"));
    return flaeche >= 4.5 && schrift >= 4.5;
  }

  it("lässt den Standardakzent und dunkle Töne zu", () => {
    expect(reicht(farbe("akzent"))).toBe(true);
    expect(reicht("#1d5c4a")).toBe(true);
  });

  it("weist helle und mittlere Töne ab", () => {
    expect(reicht("#f0e442")).toBe(false);
    expect(reicht("#56b4e9")).toBe(false);
    expect(reicht("#777777")).toBe(false);
  });
});
