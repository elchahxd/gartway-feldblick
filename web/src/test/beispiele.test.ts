// @vitest-environment node
import { describe, expect, it } from "vitest";
import { schritte, skriptAufruf, zerlegen } from "../entwickler/beispiele";

function arten(code: string, art: string): string[] {
  return zerlegen(code)
    .filter((t) => t.art === art)
    .map((t) => t.text.trim());
}

describe("Beispiele der Entwicklerseite", () => {
  it("setzen Adresse und Projekt ein und lassen den Schlüssel in der Umgebung", () => {
    const liste = schritte("https://feldblick.example.org", "p-1");
    expect(liste.map((s) => s.id)).toEqual(["anmelden", "hochladen", "anfordern", "abfragen", "lesen"]);
    for (const schritt of liste) {
      for (const code of Object.values(schritt.code)) {
        expect(code).not.toMatch(/fbk_[A-Za-z0-9]/);
      }
    }
    expect(liste[1]?.code.curl).toContain("https://feldblick.example.org/api/v1/projects/p-1/photos");
    expect(liste[1]?.code.python).toContain('"Idempotency-Key": "wiese-nord-0001"');
    expect(skriptAufruf("https://f.example.org", "p-1")).toContain("--projekt p-1");
  });

  it("hebt Zeichenketten, Optionen und Variablen hervor, aber keine Ziffern in Adressen", () => {
    const code = 'curl -s "http://x/api" \\\n  -H "X-API-Key: $K" --basis http://127.0.0.1:8480 wiese-0001.jpg\nsleep 2';
    expect(arten(code, "zeichenkette")).toEqual(['"http://x/api"', '"X-API-Key: $K"']);
    expect(arten(code, "option")).toEqual(["-s", "-H", "--basis"]);
    expect(arten(code, "zahl")).toEqual(["2"]);
    expect(arten("export A=$FELDBLICK_SCHLUESSEL", "variable")).toEqual(["$FELDBLICK_SCHLUESSEL"]);
    expect(arten("# Hinweis\nimport os", "kommentar")).toEqual(["# Hinweis"]);
    expect(arten("# Hinweis\nimport os", "wort")).toEqual(["import"]);
    expect(zerlegen(code).map((t) => t.text).join("")).toBe(code);
  });
});
