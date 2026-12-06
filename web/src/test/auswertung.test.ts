import { describe, expect, it } from "vitest";
import { alsBearbeitungstext } from "../auswertung/Beschreibung";
import { stellenFuer, zaehlgruppen, type Markierungsklasse } from "../auswertung/typen";

describe("Auswertung", () => {
  it("setzt Belegmarken vor das Satzende und lässt entfernte Sätze weg", () => {
    const text = alsBearbeitungstext([
      { text: "Bellis perennis ist bestätigt.", belege: ["B2", "B4"], befunde: [], status: "belegt" },
      { text: "Erfundener Satz.", belege: ["B9"], befunde: ["unbekannter_beleg"], status: "entfernt" },
      { text: "Ohne Marke", belege: [], befunde: ["ohne_beleg"], status: "markiert" },
    ]);
    expect(text).toBe("Bellis perennis ist bestätigt [B2, B4]. Ohne Marke");
  });

  it("fasst Markierungsklassen zu Zählgruppen zusammen", () => {
    const text = { de: "x", en: "x" };
    const klassen: Markierungsklasse[] = [
      { object_set: "blueten", label: "gelb", group: "bluete", label_text: text, group_text: { de: "Blüten", en: "flowers" } },
      { object_set: "blueten", label: "weiss", group: "bluete", label_text: text, group_text: { de: "Blüten", en: "flowers" } },
      { object_set: "kronen", label: "krone", group: "krone", label_text: text, group_text: { de: "Kronen", en: "crowns" } },
    ];
    expect(zaehlgruppen(klassen).map((g) => `${g.object_set}/${g.group}:${g.text.de}`)).toEqual(["blueten/bluete:Blüten", "kronen/krone:Kronen"]);
  });

  it("wählt Nachkommastellen nach Größenordnung", () => {
    expect([stellenFuer(0.53), stellenFuer(12.4), stellenFuer(250)]).toEqual([2, 1, 0]);
  });
});
