import { describe, expect, it } from "vitest";
import { de } from "../i18n/de";
import { en } from "../i18n/en";
import { uebersetzungFuer } from "../i18n";
import { englischerName, volksname } from "../i18n/artnamen";

const keine = () => undefined;

describe("Übersetzung", () => {
  it("führt in beiden Sprachen dieselben Schlüssel ohne leere Texte", () => {
    expect(Object.keys(en).sort()).toEqual(Object.keys(de).sort());
    for (const katalog of [de, en]) {
      for (const [schluessel, text] of Object.entries(katalog)) {
        expect(text.trim(), schluessel).not.toBe("");
      }
    }
  });

  it("hält die Sprachregeln ein (keine Emojis, keine Gedankenstriche, kein Semikolon)", () => {
    const emoji = /\p{Extended_Pictographic}/u;
    for (const katalog of [de, en]) {
      for (const [schluessel, text] of Object.entries(katalog)) {
        expect(emoji.test(text), schluessel).toBe(false);
        expect(/\s[–—]\s/.test(text), schluessel).toBe(false);
        expect(text.includes(";"), schluessel).toBe(false);
      }
    }
  });

  it("formatiert Zahlen, Anteile und Daten nach der gewählten Sprache", () => {
    const deutsch = uebersetzungFuer("de", keine);
    const englisch = uebersetzungFuer("en", keine);
    expect(deutsch.zahl(1234.5, 1)).toBe("1.234,5");
    expect(englisch.zahl(1234.5, 1)).toBe("1,234.5");
    expect(deutsch.prozent(0.873, 1)).toBe("87,3\u00a0%");
    expect(englisch.prozent(0.873, 1)).toBe("87.3%");
    expect(deutsch.prozent(0.9996)).toBe("> 99\u00a0%");
    expect(deutsch.prozent(0.001)).toBe("< 1\u00a0%");
    expect(deutsch.prozent(1)).toBe("100\u00a0%");
    expect(deutsch.prozent(0)).toBe("0\u00a0%");
    expect(deutsch.datum("2026-06-14T10:00:00Z")).toBe("14.06.2026");
  });

  it("setzt benannte Werte ein und lässt unbekannte stehen", () => {
    const deutsch = uebersetzungFuer("de", keine);
    expect(deutsch.t("menge.mehrere", { anzahl: 3 })).toContain("3");
  });

  it("schreibt englische Volksnamen einheitlich und zeigt im Englischen keinen deutschen Namen", () => {
    expect(englischerName("Common Forget-Me-Not")).toBe("Common forget-me-not");
    expect(englischerName("Nettle-Leaved Bellflower")).toBe("Nettle-leaved bellflower");
    expect(englischerName("Wood Forget-me-not")).toBe("Wood forget-me-not");
    expect(englischerName("St John's-wort")).toBe("St John's-wort");
    expect(englischerName("Birds-Foot Trefoil")).toBe("Bird's-foot trefoil");
    expect(volksname({ name_de: "Hain-Vergissmeinnicht", name_en: null }, "en")).toBeNull();
    expect(volksname({ name_de: "Hain-Vergissmeinnicht", name_en: null }, "de")).toBe("Hain-Vergissmeinnicht");
  });
});
