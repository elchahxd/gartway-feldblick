import { devices, expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { anmelden, barrierefrei, fremdeAnfragen, konsolenfehler, schnittstelle } from "./hilfen";

/*
 * Feldmodus auf einem Telefon: Chromium mit Mobil-Emulation (Pixel 7, Touch, 390 px breit) und
 * gestellter Ortung. Die Kamera ersetzt hier eine Datei am Auslöser mit capture="environment".
 */
const DATEN = join(import.meta.dirname, "daten");
const { userAgent, deviceScaleFactor, isMobile, hasTouch } = devices["Pixel 7"];
test.use({ userAgent, deviceScaleFactor, isMobile, hasTouch, viewport: { width: 390, height: 844 }, permissions: ["geolocation"] });

interface Flaeche {
  id: string;
  geometry: { coordinates: number[][][] };
  properties: { code: string; photos: number };
}

interface Foto {
  file_name: string;
  plot_id: string | null;
  location_source: string | null;
  location_accuracy_m: number | null;
}

test("Feldmodus: aufnehmen, ohne Verbindung in die Warteschlange, nach Wiederverbindung hochladen", async ({
  page,
  context,
  browser,
  baseURL,
}) => {
  test.setTimeout(180_000);
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  const fehler = konsolenfehler(page);

  // Vorbereitung am Arbeitsplatz: Projekt, Mitglied mit Erfassung, Erhebung mit Raster.
  const verwaltungKontext = await browser.newContext({ baseURL });
  const verwaltung = await verwaltungKontext.newPage();
  await anmelden(verwaltung, "administration");
  const gebiet = JSON.parse(readFileSync(join(DATEN, "gebiet.geojson"), "utf-8")) as { geometry: unknown };
  const projekt = await schnittstelle<{ id: string }>(verwaltung, "POST", "/api/v1/projects", { name: "Feldtage 2026" });
  await schnittstelle(verwaltung, "POST", `/api/v1/projects/${projekt.id}/members`, { email: "erfassung@feldblick.test" });
  const erhebung = await schnittstelle<{ id: string }>(verwaltung, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Feldtag Juni",
    area: gebiet.geometry,
    method: "QUADRAT",
    sampling_design: "SYSTEMATIC",
  });
  await schnittstelle(verwaltung, "POST", `/api/v1/surveys/${erhebung.id}/plots/generate`, {
    design: "systematisch",
    spacing_m: 50,
    plot_size_m2: 4,
    seed: 7,
  });
  const flaechen = await schnittstelle<{ features: Flaeche[] }>(verwaltung, "GET", `/api/v1/surveys/${erhebung.id}/plots`);
  await verwaltungKontext.close();
  const ziel = flaechen.features[0];
  if (!ziel) throw new Error("Raster ohne Probefläche");
  const ecken = (ziel.geometry.coordinates[0] ?? []).slice(0, 4);
  const mitte = { longitude: ecken.reduce((s, p) => s + (p[0] ?? 0), 0) / 4, latitude: ecken.reduce((s, p) => s + (p[1] ?? 0), 0) / 4 };
  await context.setGeolocation({ ...mitte, accuracy: 5 });

  await anmelden(page, "erfassung");
  await page.goto(`/feld/${erhebung.id}`);
  await expect(page.getByRole("heading", { level: 1, name: "Feldtag Juni" })).toBeVisible();
  await expect(page.getByText("Genauigkeit ± 5,0 m")).toBeVisible();
  await expect(page.getByText(`Sie stehen in Probefläche ${ziel.properties.code}.`)).toBeVisible();
  await expect(page.getByText(`0 von ${flaechen.features.length} Probeflächen haben Fotos.`)).toBeVisible();

  // Installierbar: Manifest des Feldmodus und ein Service Worker, der nur /feld/ betrifft.
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute("href", "/feld.webmanifest");
  expect(await page.evaluate(async () => (await navigator.serviceWorker.ready).scope)).toBe(`${baseURL}/feld/`);
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);

  const ausloeser = page.locator(".feldmodus-ausloeser-leiste input[type=file]");
  await expect(ausloeser).toHaveAttribute("capture", "environment");
  const knopf = page.getByText("Foto aufnehmen");
  const groesse = await knopf.boundingBox();
  expect(groesse?.height ?? 0).toBeGreaterThanOrEqual(64);
  expect(groesse?.width ?? 0).toBeGreaterThan(300);

  // Mit Verbindung geht die Aufnahme sofort zum Server.
  await ausloeser.setInputFiles(join(DATEN, "feld-1.jpg"));
  await expect(page.getByText("Alle Aufnahmen sind hochgeladen.")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".feldmodus-erledigt-zeile", { hasText: "feld-1.jpg" })).toContainText(
    `hochgeladen, Probefläche ${ziel.properties.code}`,
  );
  await expect(page.getByText(`1 von ${flaechen.features.length} Probeflächen haben Fotos.`)).toBeVisible();

  // Ohne Verbindung bleibt die Aufnahme in der Warteschlange im Gerät.
  await context.setOffline(true);
  await expect(page.locator(".feldmodus-netz")).toHaveText("Offline");
  await ausloeser.setInputFiles(join(DATEN, "feld-2.jpg"));
  await expect(page.getByText("Ein Foto wartet auf eine Verbindung.")).toBeVisible();
  const wartend = page.locator(".feldmodus-auftrag", { hasText: "feld-2.jpg" });
  await expect(wartend).toContainText("wartet auf eine Verbindung");
  await expect(wartend).toContainText("Genauigkeit ± 5,0 m");
  await expect(page.locator(".feldmodus-flaeche[data-hier='ja']")).toContainText("1 wartet");
  await barrierefrei(page);

  // Auch nach dem Neuladen ohne Verbindung öffnet der Feldmodus, die Aufnahme liegt noch im Gerät.
  const neu = await page.reload();
  expect(neu?.fromServiceWorker()).toBe(true);
  await expect(page.getByRole("heading", { level: 1, name: "Feldtag Juni" })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/Ohne Verbindung\. Die Angaben stammen vom/)).toBeVisible();
  await expect(page.getByText("Ein Foto wartet auf eine Verbindung.")).toBeVisible();

  // Nach der Wiederverbindung reißt die erste Übertragung ab, nachdem der Server sie schon
  // angenommen hat. Die Wiederholung mit demselben Idempotenzschlüssel erhält die gespeicherte
  // Antwort, es entsteht kein zweites Foto.
  let abgerissen = 0;
  await context.route("**/api/v1/projects/*/photos", async (route) => {
    if (route.request().method() === "POST" && abgerissen === 0) {
      abgerissen += 1;
      await route.fetch();
      await route.abort("connectionreset");
      return;
    }
    await route.fallback();
  });
  const wiederholung = page.waitForResponse(
    (a) => a.request().method() === "POST" && a.url().endsWith("/photos") && a.headers()["idempotent-replayed"] === "true",
    { timeout: 60_000 },
  );
  await context.setOffline(false);
  await expect(page.locator(".feldmodus-netz")).toHaveText("Online");
  const antwort = await wiederholung;
  expect(antwort.status()).toBe(201);
  expect(abgerissen).toBe(1);
  await expect(page.getByText("Alle Aufnahmen sind hochgeladen.")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".feldmodus-erledigt-zeile", { hasText: "feld-2.jpg" })).toContainText(
    `hochgeladen, Probefläche ${ziel.properties.code}`,
  );
  await expect(page.locator(".feldmodus-flaeche[data-hier='ja']")).toContainText("2 Fotos");
  await barrierefrei(page);

  const fotos = await schnittstelle<Foto[]>(page, "GET", `/api/v1/projects/${projekt.id}/photos?survey_id=${erhebung.id}`);
  expect(fotos.map((f) => f.file_name).sort()).toEqual(["feld-1.jpg", "feld-2.jpg"]);
  for (const foto of fotos) {
    expect(foto).toMatchObject({ plot_id: ziel.id, location_source: "DEVICE", location_accuracy_m: 5 });
  }

  // Die übrigen Seiten bleiben ohne Service Worker.
  await page.goto("/projekte");
  await expect(page.getByRole("heading", { level: 1, name: "Projekte" })).toBeVisible();
  expect(await page.evaluate(() => navigator.serviceWorker.controller)).toBeNull();

  expect(fremd).toEqual([]);
  // Ohne Verbindung meldet der Browser fehlgeschlagene Anfragen, Verstöße gegen die CSP nie.
  expect(fehler.filter((f) => /Content Security Policy|Refused to/i.test(f))).toEqual([]);
});
