import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { anmelden, barrierefrei, fotoHochladen, fremdeAnfragen, konsolenfehler, schnittstelle, tabBis } from "./hilfen";

const DATEN = join(import.meta.dirname, "daten");
const DATEIEN = ["wiese-1.jpg", "wiese-2.jpg", "ohne-ort.jpg", "fall-1.jpg", "fall-2.jpg", "fall-3.jpg"];

interface Foto {
  status: string;
}
interface Bestimmung {
  id: string;
  region: unknown;
}
interface Liste {
  total: number;
  items: { photo_id: string }[];
  pending_second: { id: string }[];
}

async function alleAusgewertet(seite: Page, projekt: string, erhebung: string): Promise<void> {
  // Eine Anfrage je Runde und zwei Sekunden Abstand, damit die Anfragegrenze nicht greift.
  await expect
    .poll(
      async () => {
        const fotos = await schnittstelle<Foto[]>(seite, "GET", `/api/v1/projects/${projekt}/photos?survey_id=${erhebung}&limit=50`);
        return fotos.length === DATEIEN.length && fotos.every((f) => f.status === "ANALYSED" || f.status === "FAILED");
      },
      { timeout: 120_000, intervals: [2000] },
    )
    .toBe(true);
}

/* Wartet, bis der Fall der Adresse geladen ist. Erst dann gelten die Tasten für ihn. */
async function fallGeladen(seite: Page): Promise<void> {
  const fall = new URL(seite.url()).pathname.split("/").pop() ?? "";
  await expect(seite.locator(`.fall-seite[data-fall="${fall}"] input[data-taste='1']`)).toBeVisible();
}

/* Wartet, bis die Ansicht einen anderen Fall zeigt als vorher. */
async function naechsterFall(seite: Page, vorher: string): Promise<void> {
  await expect(seite).not.toHaveURL(vorher);
}

test("Fünf Fälle nur mit der Tastatur begutachten, mit Korrektur, Markierung und Vier-Augen-Prüfung", async ({
  page,
  browser,
  baseURL,
}) => {
  test.setTimeout(240_000);
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  const fehler = konsolenfehler(page);

  // Die Verwaltung arbeitet in einem eigenen Browserkontext.
  const verwaltungKontext = await browser.newContext({ baseURL });
  const verwaltung = await verwaltungKontext.newPage();
  await anmelden(verwaltung, "administration");
  // Strenge Schwelle, damit jede Bestimmung in die Prüfliste kommt.
  await schnittstelle(verwaltung, "PATCH", "/api/v1/admin/settings", { review: { min_probability: 0.99, four_eyes: false } });
  const gebiet = JSON.parse(readFileSync(join(DATEN, "gebiet.geojson"), "utf-8")) as { geometry: unknown };
  const projekt = await schnittstelle<{ id: string }>(verwaltung, "POST", "/api/v1/projects", {
    name: "Begutachtung im Juni",
    default_license: "CC-BY-4.0",
  });
  await schnittstelle(verwaltung, "POST", `/api/v1/projects/${projekt.id}/members`, { email: "begutachtung@feldblick.test" });
  const erhebung = await schnittstelle<{ id: string }>(verwaltung, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Juni",
    area: gebiet.geometry,
  });
  const fotos: string[] = [];
  for (const datei of DATEIEN) fotos.push(await fotoHochladen(verwaltung, projekt.id, erhebung.id, join(DATEN, datei)));
  await alleAusgewertet(verwaltung, projekt.id, erhebung.id);
  // Fotos ohne Artbestimmung (andere Aufnahmeart) erhalten eine. Das erste Foto erhält Markierungen.
  for (const id of fotos) {
    const arten = await schnittstelle<Bestimmung[]>(verwaltung, "GET", `/api/v1/photos/${id}/species`);
    if (!arten.some((a) => !a.region)) await schnittstelle(verwaltung, "POST", `/api/v1/photos/${id}/species`, {});
  }
  await alleAusgewertet(verwaltung, projekt.id, erhebung.id);
  const pfad = `/api/v1/projects/${projekt.id}/review/species?limit=200`;
  await expect
    .poll(async () => (await schnittstelle<Liste>(verwaltung, "GET", pfad)).total, { timeout: 60_000, intervals: [2000] })
    .toBe(6);
  // Der erste Fall der Prüfliste erhält Markierungen aus der Blütenzählung.
  const erstesFoto = (await schnittstelle<Liste>(verwaltung, "GET", pfad)).items[0]?.photo_id as string;
  await schnittstelle(verwaltung, "POST", `/api/v1/photos/${erstesFoto}/counts`, {});
  await alleAusgewertet(verwaltung, projekt.id, erhebung.id);

  // Begutachtung ab hier nur mit der Tastatur
  await anmelden(page, "begutachtung");
  await page.goto("/begutachtung");
  await expect(page.getByRole("heading", { level: 1, name: "Begutachtung" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Prüfliste" }).getByRole("row")).toHaveCount(7);
  await barrierefrei(page);
  await tabBis(page, "a.knopf[data-art='haupt']");
  await page.keyboard.press("Enter");

  const entscheidungen = ["a", "2", "a", "x", "a"];
  for (let fall = 0; fall < 5; fall += 1) {
    await expect(page.getByRole("group", { name: "Entscheidung" })).toBeVisible();
    await fallGeladen(page);
    const adresse = page.url();
    if (fall === 0) {
      // Markierung verwerfen, mit Kommentar
      await tabBis(page, "[role='tab'][aria-selected='true']");
      await page.keyboard.press("ArrowRight");
      await expect(page.getByRole("tab", { name: "Markierungen" })).toHaveAttribute("aria-selected", "true");
      await tabBis(page, "input[name='markierung']");
      await page.keyboard.press("Space");
      await tabBis(page, "textarea");
      await page.keyboard.type("Schatten, keine Blüte.");
      await tabBis(page, "[aria-label='Gewählte Markierung ändern'] .knopf[data-art='gefahr']");
      await page.keyboard.press("Enter");
      await expect(page.getByText(/ist jetzt verworfen/)).toBeAttached();
      await tabBis(page, "[role='tab'][aria-selected='true']");
      await page.keyboard.press("ArrowLeft");
      await expect(page.getByRole("tab", { name: "Art", exact: true })).toHaveAttribute("aria-selected", "true");
    }
    const taste = entscheidungen[fall] as string;
    if (taste === "2") {
      // Korrektur: zweiter Kandidat mit Kommentar
      await page.keyboard.press("2");
      await expect(page.locator("input[data-taste='2']")).toBeChecked();
      await page.keyboard.press("k");
      await page.keyboard.type("Behaarung am Stängel spricht für die zweite Art.");
      await page.keyboard.press("Tab");
      await page.keyboard.press("a");
    } else if (taste === "a") {
      // Unsichere Fälle beginnen ohne Auswahl. Die Taste 1 wählt den ersten Kandidaten.
      await page.keyboard.press("1");
      await expect(page.locator("input[data-taste='1']")).toBeChecked();
      await page.keyboard.press("a");
    } else {
      await page.keyboard.press(taste);
    }
    await naechsterFall(page, adresse);
  }

  // Arbeitsansicht ab 390 px
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator(".bildbetrachter[data-bereit]")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  // Die untere Navigation liegt fest über dem Inhalt. Am Ende der Seite hält der Abstand des
  // Inhalts sie frei, so prüft axe-core die Zielgrößen ohne zufällig überdeckte Felder.
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await barrierefrei(page);
  await page.setViewportSize({ width: 1440, height: 900 });

  // Verlauf der Begutachtung über die Schnittstelle
  const verlauf = await schnittstelle<{ target: string; action: string; comment: string }[]>(
    verwaltung,
    "GET",
    `/api/v1/photos/${erstesFoto}/reviews`,
  );
  expect(verlauf.some((r) => r.target === "DETECTION" && r.action === "verwerfen" && r.comment === "Schatten, keine Blüte.")).toBe(true);
  const rest = await schnittstelle<Liste>(verwaltung, "GET", pfad);
  expect(rest.total).toBe(1);

  // Vier-Augen-Prüfung: erste Entscheidung durch die Begutachtung, Zustimmung durch die Verwaltung
  await schnittstelle(verwaltung, "PATCH", "/api/v1/admin/settings", { review: { four_eyes: true } });
  await page.goto(`/begutachtung?projekt=${projekt.id}`);
  await expect(page.locator("dt:has-text('In dieser Sitzung begutachtet') + dd")).toHaveText("5");
  await tabBis(page, "a.knopf[data-art='haupt']");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Vier-Augen-Prüfung ist eingeschaltet.", { exact: false })).toBeVisible();
  await fallGeladen(page);
  await page.keyboard.press("1");
  await page.keyboard.press("a");
  await expect(page.getByRole("heading", { level: 2, name: /Zweitprüfung offen/ })).toBeVisible();
  await expect(page.getByText("wartet auf zweite Person")).toBeVisible();
  await expect(page.getByRole("region", { name: /Zweitprüfung offen/ }).locator(".art")).not.toBeEmpty();

  await verwaltung.goto(`/begutachtung?projekt=${projekt.id}`);
  await expect(verwaltung.getByRole("link", { name: "Zweitprüfung öffnen" })).toBeVisible();
  await tabBis(verwaltung, "a[href*='pruefung=']");
  await verwaltung.keyboard.press("Enter");
  await expect(verwaltung.getByRole("heading", { level: 2, name: "Erste Entscheidung" })).toBeVisible();
  await barrierefrei(verwaltung);
  await verwaltung.keyboard.press("a");
  await expect(verwaltung.getByText("Der Entscheidung ist zugestimmt.")).toBeVisible();
  await expect(verwaltung.getByRole("heading", { level: 2, name: /Zweitprüfung offen/ })).toHaveCount(0);
  const schluss = await schnittstelle<Liste>(verwaltung, "GET", pfad);
  expect(schluss.total).toBe(0);
  expect(schluss.pending_second).toHaveLength(0);

  await schnittstelle(verwaltung, "PATCH", "/api/v1/admin/settings", { review: { min_probability: 0.6, four_eyes: false } });
  await verwaltungKontext.close();
  expect(fremd).toEqual([]);
  expect(fehler).toEqual([]);
});
