/*
 * Beispiele für die Entwicklerseite. Sie nutzen die Adresse der Instanz und ein echtes Projekt,
 * damit sie sich ohne Änderung ausführen lassen. Der Schlüssel kommt immer aus der Umgebung.
 */

import type { Schluessel } from "../i18n";

export type Codesprache = "curl" | "python";

export interface Schritt {
  id: "anmelden" | "hochladen" | "anfordern" | "abfragen" | "lesen";
  code: Record<Codesprache, string>;
}

export const SCHRITT_IDS = ["anmelden", "hochladen", "anfordern", "abfragen", "lesen"] as const;

export function titelVon(id: Schritt["id"]): Schluessel {
  return `entwickler.schritt_${id}`;
}

export function schritte(basis: string, projekt: string): Schritt[] {
  return [
    {
      id: "anmelden",
      code: {
        curl: `export FELDBLICK_SCHLUESSEL="fbk_…"

curl -s "${basis}/api/v1/projects" \\
  -H "X-API-Key: $FELDBLICK_SCHLUESSEL"`,
        python: `import os
import httpx

api = httpx.Client(
    base_url="${basis}",
    headers={"X-API-Key": os.environ["FELDBLICK_SCHLUESSEL"]},
    timeout=60,
)
projekte = api.get("/api/v1/projects").json()`,
      },
    },
    {
      id: "hochladen",
      code: {
        curl: `curl -s "${basis}/api/v1/projects/${projekt}/photos" \\
  -H "X-API-Key: $FELDBLICK_SCHLUESSEL" \\
  -H "Idempotency-Key: wiese-nord-0001" \\
  -F "files=@wiese-nord-0001.jpg"`,
        python: `with open("wiese-nord-0001.jpg", "rb") as datei:
    antwort = api.post(
        "/api/v1/projects/${projekt}/photos",
        files={"files": datei},
        headers={"Idempotency-Key": "wiese-nord-0001"},
    )
foto = antwort.json()["results"][0]["photo_id"]`,
      },
    },
    {
      id: "anfordern",
      code: {
        curl: `curl -s -X POST "${basis}/api/v1/photos/$FOTO/species" \\
  -H "X-API-Key: $FELDBLICK_SCHLUESSEL" \\
  -H "Idempotency-Key: art-$FOTO" \\
  -H "Content-Type: application/json" \\
  -d '{}'`,
        python: `auftrag = api.post(
    f"/api/v1/photos/{foto}/species",
    json={},
    headers={"Idempotency-Key": f"art-{foto}"},
).json()["job_id"]`,
      },
    },
    {
      id: "abfragen",
      code: {
        curl: `curl -s -i "${basis}/api/v1/jobs/$AUFTRAG" \\
  -H "X-API-Key: $FELDBLICK_SCHLUESSEL" \\
  -H "If-None-Match: $ETAG"`,
        python: `import time

etag = None
while True:
    kopf = {"If-None-Match": etag} if etag else {}
    antwort = api.get(f"/api/v1/jobs/{auftrag}", headers=kopf)
    if antwort.status_code == 200:
        etag = antwort.headers["etag"]
        if antwort.json()["status"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
    time.sleep(2)`,
      },
    },
    {
      id: "lesen",
      code: {
        curl: `curl -s "${basis}/api/v1/photos/$FOTO/species" \\
  -H "X-API-Key: $FELDBLICK_SCHLUESSEL"`,
        python: `vorschlag = api.get(f"/api/v1/photos/{foto}/species").json()[0]
for kandidat in vorschlag["candidates"][:5]:
    print(kandidat["scientific_name"], round(kandidat["probability"], 3))
print([k["scientific_name"] for k in vorschlag["prediction_set"]])
print(vorschlag["model"], vorschlag["model_revision"])`,
      },
    },
  ];
}

export function skriptAufruf(basis: string, projekt: string): string {
  return `FELDBLICK_SCHLUESSEL="fbk_…" python3 deploy/beispiele/api-beispiel.py \\
  --basis ${basis} --projekt ${projekt} wiese-nord-0001.jpg`;
}

export const SIGNATUR_PRUEFEN = `import hashlib
import hmac
import time


def pruefen(
    geheimnis: str, kopf: str, inhalt: bytes
) -> bool:
    teile = dict(
        t.split("=", 1) for t in kopf.split(",") if "=" in t
    )
    zeit = int(teile.get("t", "0"))
    if abs(time.time() - zeit) > 300:
        return False
    nachricht = f"{zeit}.".encode() + inhalt
    erwartet = hmac.new(
        geheimnis.encode(), nachricht, hashlib.sha256
    ).hexdigest()
    signatur = teile.get("v1", "")
    return hmac.compare_digest(erwartet, signatur)`;

export const FEHLER_BEISPIEL = `{
  "error": {
    "code": "eingabe_ungueltig",
    "message": { "de": "…", "en": "…" },
    "request_id": "8fe…",
    "fields": ["url"]
  }
}`;

/* Einfache Hervorhebung ohne fremde Bibliothek. Sie färbt nur Zeichenketten, Optionen,
   Variablen, Schlüsselwörter und Kommentare. */
export type Zeichenart = "text" | "zeichenkette" | "option" | "variable" | "wort" | "kommentar" | "zahl";

const WORTE = new Set([
  "import",
  "from",
  "with",
  "as",
  "def",
  "return",
  "if",
  "else",
  "while",
  "for",
  "in",
  "not",
  "and",
  "or",
  "True",
  "False",
  "None",
  "break",
  "export",
  "curl",
  "python3",
]);

const MUSTER =
  /(#[^\n]*)|("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|(\$[A-Z_]+)|(\s-{1,2}[a-zA-Z][\w-]*)|((?<![\w.:-])\d+(?:\.\d+)?(?![\w.:-]))|([A-Za-z_][\w]*)/g;

export function zerlegen(code: string): { art: Zeichenart; text: string }[] {
  const teile: { art: Zeichenart; text: string }[] = [];
  let stelle = 0;
  for (const treffer of code.matchAll(MUSTER)) {
    const index = treffer.index ?? 0;
    if (index > stelle) teile.push({ art: "text", text: code.slice(stelle, index) });
    const [ganz, kommentar, zeichenkette, variable, option, zahl] = treffer;
    let art: Zeichenart = "text";
    if (kommentar) art = "kommentar";
    else if (zeichenkette) art = "zeichenkette";
    else if (variable) art = "variable";
    else if (option) art = "option";
    else if (zahl) art = "zahl";
    else if (WORTE.has(ganz)) art = "wort";
    teile.push({ art, text: ganz });
    stelle = index + ganz.length;
  }
  if (stelle < code.length) teile.push({ art: "text", text: code.slice(stelle) });
  return teile;
}
