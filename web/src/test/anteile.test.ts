import { describe, expect, it } from "vitest";

import { ausschnitt, kleineDerMenge } from "../components/Daten";
import { ganzeProzente } from "../foto/anteile";

describe("ganzeProzente", () => {
  it("gleicht gerundete Anteile auf 100 ab", () => {
    const werte = ganzeProzente([
      ["a", 0.517],
      ["b", 0.386],
      ["c", 0.097],
    ]);
    // Einzeln gerundet ergäben sich 52, 39 und 10, zusammen 101.
    expect([...werte.values()]).toEqual([52, 38, 10]);
  });

  it("behält eine unvollständige Aufteilung bei", () => {
    const werte = ganzeProzente([
      [1, 0.333],
      [2, 0.333],
      [3, 0.234],
    ]);
    expect([...werte.values()].reduce((s, w) => s + w, 0)).toBe(90);
  });
});

describe("kleineDerMenge", () => {
  const liste = [0.9, 0.05, 0.004, 0.003, 0.002, 0.002, 0.001, 0.2].map((w, i) => ({ i, w, inMenge: i < 7 }));
  const klein = kleineDerMenge(liste, (k) => k.inMenge, (k) => k.w);

  it("sammelt Arten der Menge unter 1 % ab der vierten Zeile", () => {
    expect(klein.map((k) => k.i)).toEqual([3, 4, 5, 6]);
  });

  it("sammelt nichts, wenn es weniger als drei wären", () => {
    expect(kleineDerMenge(liste.slice(0, 5), (k) => k.inMenge, (k) => k.w)).toEqual([]);
  });
});

describe("ausschnitt", () => {
  it("legt die Achse eng und rund um schmale Intervalle", () => {
    expect(ausschnitt(50.1, 45, 55)).toEqual([30, 70, 10]);
    expect(ausschnitt(3.14, 2.82, 3.45)).toEqual([2, 4.5, 0.5]);
  });

  it("geht nie unter null und trägt auch ein Intervall ohne Breite", () => {
    expect(ausschnitt(2, 0, 6)[0]).toBe(0);
    const [links, rechts] = ausschnitt(12, 12, 12);
    expect(links).toBeLessThan(12);
    expect(rechts).toBeGreaterThan(12);
  });
});
