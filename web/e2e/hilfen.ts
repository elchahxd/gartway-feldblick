import AxeBuilder from "@axe-core/playwright";
import { readFileSync } from "node:fs";
import { basename } from "node:path";
import { expect, type Page } from "@playwright/test";
import { PASSWORT } from "../playwright.config";

export type Rolle = "erfassung" | "begutachtung" | "projektleitung" | "administration";

export async function anmelden(seite: Page, rolle: Rolle = "administration"): Promise<void> {
  await seite.goto("/anmelden");
  await seite.getByLabel("E-Mail").fill(`${rolle}@feldblick.test`);
  await seite.getByLabel("Passwort").fill(PASSWORT);
  await seite.getByRole("button", { name: "Anmelden" }).click();
  await expect(seite.getByRole("navigation", { name: "Hauptnavigation" })).toBeVisible();
}

/* Sammelt jede Anfrage an einen anderen Host als die Anwendung selbst. */
export function fremdeAnfragen(seite: Page, basis: string): string[] {
  const eigen = new URL(basis).host;
  const fremd: string[] = [];
  seite.on("request", (anfrage) => {
    const adresse = new URL(anfrage.url());
    if (adresse.protocol === "data:" || adresse.protocol === "blob:") return;
    if (adresse.host !== eigen) fremd.push(anfrage.url());
  });
  return fremd;
}

/* Sammelt Fehler der Konsole, auch Verstöße gegen die Content Security Policy. */
export function konsolenfehler(seite: Page): string[] {
  const fehler: string[] = [];
  seite.on("console", (meldung) => {
    if (meldung.type() === "error") fehler.push(meldung.text());
  });
  seite.on("pageerror", (fehlerobjekt) => fehler.push(fehlerobjekt.message));
  return fehler;
}

export async function barrierefrei(seite: Page): Promise<void> {
  expect(await axeBefunde(seite)).toEqual([]);
}

/* Verstöße nach axe-core gegen WCAG 2.0 bis 2.2 in A und AA sowie bewährte Praxis, je Regel eine Zeile. */
export async function axeBefunde(seite: Page, ohneRegeln: string[] = []): Promise<string[]> {
  // Erst nach laufenden Übergängen prüfen, sonst misst axe Farben mitten im Wechsel. Endlose
  // Animationen wie ein Ladezeichen enden nie und bleiben außen vor.
  await seite.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((a) => a.playState === "running" && a.effect?.getComputedTiming().endTime !== Infinity)
        .map((a) => a.finished),
    ),
  );
  const ergebnis = await new AxeBuilder({ page: seite })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .disableRules(ohneRegeln)
    .analyze();
  // Zum ersten Knoten steht die Begründung von axe-core, etwa gemessene Farben oder Abstände.
  return ergebnis.violations.map(
    (v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")}) ${v.nodes[0]?.failureSummary?.replace(/\s+/g, " ") ?? ""}`,
  );
}

/* Ruft die Schnittstelle aus der angemeldeten Seite heraus auf, mit dem CSRF-Token der Sitzung. */
export async function schnittstelle<T>(seite: Page, methode: string, pfad: string, body?: unknown): Promise<T> {
  return seite.evaluate(
    async ({ methode, pfad, body }) => {
      const sitzung = (await (await fetch("/api/v1/interface/session")).json()) as { csrf_token: string };
      const antwort = await fetch(pfad, {
        method: methode,
        headers: { "content-type": "application/json", accept: "application/json", "x-csrf-token": sitzung.csrf_token },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      if (!antwort.ok) throw new Error(`${antwort.status} ${await antwort.text()}`);
      return (await antwort.json()) as T;
    },
    { methode, pfad, body },
  );
}

/* Lädt eine Datei über die Schnittstelle hoch und liefert die Kennung des Fotos. */
export interface Herkunft {
  lizenz: string;
  urheber: string;
}

/* Ort aus der Ortung des Geräts. Er gilt für Dateien ohne eigenen Ort. */
export interface Ort {
  lat: number;
  lon: number;
  genauigkeit_m?: number;
}

export async function fotoHochladen(
  seite: Page,
  projekt: string,
  erhebung: string,
  datei: string,
  herkunft?: Herkunft,
  ort?: Ort,
  alsName?: string,
): Promise<string> {
  const inhalt = readFileSync(datei).toString("base64");
  const name = alsName ?? basename(datei);
  return seite.evaluate(
    async ({ projekt, erhebung, inhalt, name, herkunft, ort }) => {
      const sitzung = (await (await fetch("/api/v1/interface/session")).json()) as { csrf_token: string };
      const bytes = Uint8Array.from(atob(inhalt), (z) => z.charCodeAt(0));
      const form = new FormData();
      form.append("files", new Blob([bytes], { type: /\.tiff?$/i.test(name) ? "image/tiff" : "image/jpeg" }), name);
      form.append("survey_id", erhebung);
      form.append("license", herkunft?.lizenz ?? "CC-BY-4.0");
      if (herkunft) form.append("creator", herkunft.urheber);
      if (ort) {
        form.append("lat", String(ort.lat));
        form.append("lon", String(ort.lon));
        if (ort.genauigkeit_m !== undefined) form.append("location_accuracy_m", String(ort.genauigkeit_m));
      }
      const antwort = await fetch(`/api/v1/projects/${projekt}/photos`, {
        method: "POST",
        headers: { accept: "application/json", "x-csrf-token": sitzung.csrf_token },
        body: form,
      });
      const daten = (await antwort.json()) as { results: { photo_id: string }[] };
      return daten.results[0]?.photo_id ?? "";
    },
    { projekt, erhebung, inhalt, name, herkunft: herkunft ?? null, ort: ort ?? null },
  );
}

/* Drückt Tab, bis das gesuchte Element den Fokus hat. */
export async function tabBis(seite: Page, auswahl: string, hoechstens = 60): Promise<void> {
  for (let i = 0; i < hoechstens; i += 1) {
    await seite.keyboard.press("Tab");
    if (await seite.evaluate((a) => document.activeElement?.matches(a) ?? false, auswahl)) return;
  }
  throw new Error(`Kein Fokus auf ${auswahl} nach ${hoechstens} Tabs`);
}

interface GpuZustand {
  active: { state: string } | null;
}

/* Frühere Tests können eine Sitzung offen lassen. Der Test beginnt mit gestoppter GPU. */
export async function gpuAus(seite: Page): Promise<void> {
  const zustand = await schnittstelle<GpuZustand>(seite, "GET", "/api/v1/operations/gpu");
  if (zustand.active && zustand.active.state !== "STOPPING") await schnittstelle(seite, "POST", "/api/v1/operations/gpu/stop");
  await expect
    .poll(async () => (await schnittstelle<GpuZustand>(seite, "GET", "/api/v1/operations/gpu")).active, { timeout: 30_000, intervals: [1000] })
    .toBeNull();
}
