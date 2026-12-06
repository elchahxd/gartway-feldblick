import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { anmelden, barrierefrei, fotoHochladen, fremdeAnfragen, konsolenfehler, schnittstelle, tabBis } from "./hilfen";

const DATEN = join(import.meta.dirname, "daten");

declare global {
  interface Window {
    __verschiebung: number;
  }
}

test("Foto mit Ergebnissen, Ebenen, Vergleich, Ausschnitt und Beleg, ganz mit der Tastatur", async ({ page, baseURL }) => {
  test.setTimeout(150_000);
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  const fehler = konsolenfehler(page);
  await page.addInitScript(() => {
    window.__verschiebung = 0;
    new PerformanceObserver((liste) => {
      for (const eintrag of liste.getEntries() as (PerformanceEntry & { value: number; hadRecentInput: boolean })[]) {
        if (!eintrag.hadRecentInput) window.__verschiebung += eintrag.value;
      }
    }).observe({ type: "layout-shift", buffered: true });
  });
  await anmelden(page, "administration");

  const gebiet = JSON.parse(readFileSync(join(DATEN, "gebiet.geojson"), "utf-8")) as { geometry: unknown };
  const projekt = await schnittstelle<{ id: string }>(page, "POST", "/api/v1/projects", { name: "Fotoansicht", default_license: "CC-BY-4.0" });
  const erhebung = await schnittstelle<{ id: string }>(page, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Juni",
    area: gebiet.geometry,
  });
  const fotoId = await fotoHochladen(page, projekt.id, erhebung.id, join(DATEN, "wiese-1.jpg"));
  await schnittstelle(page, "POST", `/api/v1/photos/${fotoId}/structure`, {});
  await schnittstelle(page, "POST", `/api/v1/photos/${fotoId}/counts`, {});

  // Ergebnisse treffen ein, während die Seite offen ist. Das Layout darf dabei nicht springen.
  await page.goto(`/fotos/${fotoId}`);
  await expect(page.locator(".bildbetrachter[data-bereit]")).toBeVisible();
  await page.evaluate(() => {
    window.__verschiebung = 0;
  });
  const kopf = page.locator(".foto-titel");
  await expect(kopf.getByText("ausgewertet")).toBeVisible({ timeout: 90_000 });
  await expect(page.locator(".foto-laufend")).toHaveText(/^\s*$/);
  const verschiebung = await page.evaluate(() => window.__verschiebung);
  expect(verschiebung).toBeLessThan(0.05);

  // Der Kopf zeigt die Vormerkung zur Prüfung genau dann, wenn das Ergebnis für das ganze Foto
  // sie trägt. Bei unsicheren Bestimmungen nennt das Abzeichen den Grund.
  const arten = await schnittstelle<{ region: unknown; needs_review: boolean }[]>(page, "GET", `/api/v1/photos/${fotoId}/species`);
  const ganzes = arten.find((e) => !e.region);
  expect(ganzes).toBeDefined();
  await expect(kopf.getByText(/^(zur Prüfung|unsicher, .+)$/)).toHaveCount(ganzes?.needs_review ? 1 : 0);
  await barrierefrei(page);

  // Ab hier nur Tastatur: Bildfläche, Ebenen, Vergleich mit Regler, Ausschnitt bestimmen
  await tabBis(page, ".openseadragon-canvas");
  await page.keyboard.press("e");
  await expect(page.getByRole("group", { name: "Ebenen" })).toBeVisible();
  await page.keyboard.press("1");
  await expect(page.locator('img[data-schicht="clusters"]')).toBeVisible();
  await page.keyboard.press("v");
  await expect(page.locator(".bild-trenner")).toBeVisible();
  const regler = page.getByRole("slider", { name: "Lage des Vergleichs" });
  await expect(regler).toHaveValue("50");
  await page.keyboard.press("]");
  await page.keyboard.press("]");
  await expect(regler).toHaveValue("60");
  await page.keyboard.press("v");
  await expect(page.locator(".bild-trenner")).toHaveCount(0);
  await page.keyboard.press("b");
  await expect(page.getByText(/Ausschnitt mit .* Pixeln gewählt/)).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("tab", { name: "Arten", selected: true })).toBeVisible();
  await expect(page.locator(".arten-titel")).toHaveText(/Ausschnitt/, { timeout: 60_000 });
  await expect(page.locator(".ausschnitt-knopf")).toHaveCount(1);

  // Zum Reiter Belege und einen Beleg öffnen
  await tabBis(page, "[role=tab][aria-selected=true]");
  for (let i = 0; i < 4; i += 1) await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: /^Belege/, selected: true })).toBeFocused();
  await tabBis(page, ".beleg button");
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Zitierweise")).toBeVisible();
  await barrierefrei(page);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();

  // Kontext mit Landbedeckung und Schutzgebiet aus den Attrappen
  await page.getByRole("tab", { name: "Kontext" }).click();
  await expect(page.getByText(/Am Aufnahmeort/)).toBeVisible();
  await expect(page.getByText(/laut BfN/).first()).toBeVisible();

  // Erklärung der Unsicherheit
  await page.getByRole("tab", { name: "Arten" }).click();
  await page.getByRole("button", { name: "Zum ganzen Foto" }).click();
  await page.getByRole("link", { name: "Was heißt das?" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Wie Feldblick Unsicherheit zeigt" })).toBeVisible();
  await barrierefrei(page);

  // Schmale Bildschirme: Bild und Reiter untereinander, kein waagerechter Bildlauf
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/fotos/${fotoId}`);
  await expect(page.locator(".bildbetrachter[data-bereit]")).toBeVisible();
  const breite = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(breite).toBeLessThanOrEqual(390);
  const bild = await page.locator(".bildbetrachter").boundingBox();
  const reiter = await page.getByRole("tablist", { name: "Ergebnisse" }).boundingBox();
  expect(bild && reiter && reiter.y > bild.y + bild.height - 1).toBe(true);
  await barrierefrei(page);

  expect(fremd).toEqual([]);
  expect(fehler).toEqual([]);
});
