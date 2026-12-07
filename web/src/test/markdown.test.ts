import { describe, expect, it } from "vitest";
import { zerlegeMarkdown } from "../qualitaet/Markdown";

describe("Markdown der Datenblätter", () => {
  it("nimmt Zeilen mit senkrechtem Strich ohne Tabellenkopf als Absatz", () => {
    expect(zerlegeMarkdown("| a | b |\ntext")).toEqual([{ art: "absatz", text: "| a | b | text" }]);
    expect(zerlegeMarkdown("Absatz\n| kein Tabellenkopf")).toEqual([
      { art: "absatz", text: "Absatz" },
      { art: "absatz", text: "| kein Tabellenkopf" },
    ]);
    expect(zerlegeMarkdown("| a |\n| b |")).toHaveLength(2);
  });

  it("erkennt eine Tabelle mit Trennzeile weiterhin als Tabelle", () => {
    const [tabelle] = zerlegeMarkdown("| a | b |\n|---|--:|\n| 1 | 2 |\n\nDanach");
    expect(tabelle).toEqual({ art: "tabelle", kopf: ["a", "b"], zeilen: [["1", "2"]], rechts: [false, true] });
  });
});
