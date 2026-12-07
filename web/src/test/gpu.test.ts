import { describe, expect, it } from "vitest";
import { tagesreihe, tagSchluessel } from "../betrieb/gpuTage";

/* Der GPU-Verlauf zählt nach Tagen in Europe/Berlin, gleich in welcher Zeitzone der Browser läuft. */

describe("Tage des GPU-Verlaufs", () => {
  it("ordnen Sitzungen dem Tag in Europe/Berlin zu", () => {
    const jetzt = "2026-12-06T10:00:00Z";
    const sitzungen = [
      // 09:30 in Berlin, 03:30 in New York
      { requested_at: "2026-12-06T08:30:00Z", stopped_at: "2026-12-06T09:30:00Z", cost_eur: 2 },
      // 00:30 in Berlin am 6., in UTC noch der 5.
      { requested_at: "2026-12-05T23:30:00Z", stopped_at: "2026-12-06T00:00:00Z", cost_eur: 1 },
      // 23:30 in Berlin am 4.
      { requested_at: "2026-12-04T22:30:00Z", stopped_at: "2026-12-04T23:00:00Z", cost_eur: 0.5 },
    ];
    const reihe = tagesreihe(sitzungen, jetzt);
    expect(reihe).toHaveLength(90);
    expect(reihe.at(-1)?.[0]).toBe("2026-12-06");
    expect(reihe.at(0)?.[0]).toBe("2026-09-08");
    const tag = new Map(reihe);
    expect(tag.get("2026-12-06")).toEqual({ stunden: 1.5, kosten: 3, sitzungen: 2 });
    expect(tag.get("2026-12-05")).toEqual({ stunden: 0, kosten: 0, sitzungen: 0 });
    expect(tag.get("2026-12-04")).toEqual({ stunden: 0.5, kosten: 0.5, sitzungen: 1 });
  });

  it("kennen Sommerzeit und Jahreswechsel", () => {
    expect(tagSchluessel(Date.parse("2026-06-30T22:30:00Z"))).toBe("2026-07-01");
    expect(tagSchluessel(Date.parse("2026-06-30T21:30:00Z"))).toBe("2026-06-30");
    expect(tagSchluessel(Date.parse("2026-12-31T23:30:00Z"))).toBe("2027-01-01");
    const reihe = tagesreihe([], "2027-01-01T00:30:00+01:00", 3);
    expect(reihe.map(([d]) => d)).toEqual(["2026-12-30", "2026-12-31", "2027-01-01"]);
  });
});
