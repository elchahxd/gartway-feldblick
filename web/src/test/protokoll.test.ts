import { describe, expect, it } from "vitest";
import { folgetag } from "../betrieb/Protokoll";
import { inZonen } from "./zonen";

describe("Filter des Protokolls", () => {
  it("endet „bis“ um Mitternacht nach dem Tag, auch an Tagen der Zeitumstellung", () => {
    inZonen((zone) => {
      for (const [tag, erwartet] of [
        ["2026-10-25", [2026, 9, 26]],
        ["2026-03-29", [2026, 2, 30]],
        ["2026-11-01", [2026, 10, 2]],
        ["2026-03-08", [2026, 2, 9]],
        ["2026-12-31", [2027, 0, 1]],
      ] as const) {
        const ende = folgetag(tag);
        const lokal = [ende.getFullYear(), ende.getMonth(), ende.getDate(), ende.getHours(), ende.getMinutes()];
        expect(lokal, `${zone} ${tag}`).toEqual([...erwartet, 0, 0]);
      }
    });
  });
});
