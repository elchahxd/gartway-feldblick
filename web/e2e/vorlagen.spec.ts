import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { anmelden, barrierefrei, fotoHochladen, fremdeAnfragen, konsolenfehler, schnittstelle } from "./hilfen";

const DATEN = join(import.meta.dirname, "daten");

// Zwei rosa Blüten im Foto fall-2, als Anteile von Breite und Höhe mit etwas Rand.
const BEISPIELE: [number, number, number, number][] = [
  [0.81, 0.629, 0.857, 0.69],
  [0.42, 0.214, 0.46, 0.265],
];

interface Zaehlung {
  object_set: string;
  group: string;
  calibrated: boolean;
  automatic: { detections: number };
}

test("Vorlage nach Beispielen vom Markieren bis zur Zählung in der Erhebung", async ({ page, browser, baseURL }) => {
  test.setTimeout(180_000);
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  const fehler = konsolenfehler(page);

  // Die Verwaltung legt Projekt und Erhebung an und nimmt die Begutachtung auf.
  const verwaltungKontext = await browser.newContext({ baseURL });
  const verwaltung = await verwaltungKontext.newPage();
  await anmelden(verwaltung, "administration");
  const gebiet = JSON.parse(readFileSync(join(DATEN, "gebiet.geojson"), "utf-8")) as { geometry: unknown };
  const projekt = await schnittstelle<{ id: string }>(verwaltung, "POST", "/api/v1/projects", {
    name: "Zählen nach Beispielen",
    default_license: "CC-BY-4.0",
  });
  await schnittstelle(verwaltung, "POST", `/api/v1/projects/${projekt.id}/members`, { email: "begutachtung@feldblick.test" });
  const erhebung = await schnittstelle<{ id: string }>(verwaltung, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Mai",
    area: gebiet.geometry,
  });
  const quelle = await fotoHochladen(verwaltung, projekt.id, erhebung.id, join(DATEN, "fall-2.jpg"));
  const weiteres = await fotoHochladen(verwaltung, projekt.id, erhebung.id, join(DATEN, "wiese-1.jpg"));
  await verwaltungKontext.close();

  await anmelden(page, "begutachtung");
  await page.goto(`/fotos/${quelle}`);
  await expect(page.locator(".bildbetrachter[data-bereit]")).toBeVisible();
  await page.getByRole("tab", { name: "Zählung" }).click();
  await expect(page.getByRole("heading", { name: "Zählen nach Beispielen" })).toBeVisible();
  await expect(page.getByText("Im Projekt gibt es noch keine Vorlage.")).toBeVisible();

  // Zwei Beispiele im Betrachter markieren. Die Auswahl bleibt nach jedem Beispiel offen.
  await page.getByRole("button", { name: "Beispiele markieren" }).click();
  const bild = await page.locator(".bild-marken").boundingBox();
  expect(bild).not.toBeNull();
  if (!bild) return;
  for (const [x0, y0, x1, y1] of BEISPIELE) {
    await page.mouse.move(bild.x + x0 * bild.width, bild.y + y0 * bild.height);
    await page.mouse.down();
    await page.mouse.move(bild.x + x1 * bild.width, bild.y + y1 * bild.height, { steps: 6 });
    await page.mouse.up();
    await page.getByRole("button", { name: "Als Beispiel übernehmen" }).click();
  }
  await expect(page.getByText(/^Markiert sind 2 von höchstens 5 Beispielen/)).toBeVisible();
  await expect(page.locator('.bild-marken g[data-marken="beispiele"] > *')).not.toHaveCount(0);
  await page.getByRole("button", { name: "Markieren beenden" }).click();

  // Als Vorlage speichern und auf die ganze Erhebung anwenden.
  await page.getByLabel("Name der Vorlage").fill("Rosa Blüte");
  await page.getByRole("button", { name: "Vorlage speichern" }).click();
  await expect(page.getByText("Die Vorlage „Rosa Blüte“ ist gespeichert.")).toBeVisible();
  await expect(page.getByText("2 Beispiele")).toBeVisible();
  await expect(page.locator('.bild-marken g[data-marken="beispiele"]')).toHaveCount(0);
  await page.getByRole("button", { name: "Auf die Erhebung anwenden" }).click();
  await expect(page.getByText("2 Aufträge sind eingereiht.", { exact: false })).toBeVisible();

  // Die Zählung erscheint als eigene Gruppe ohne Kalibrierung, die Rahmen liegen im Foto.
  await expect(page.getByRole("heading", { name: "Rosa Blüte" })).toBeVisible({ timeout: 120_000 });
  const zaehlungen = await schnittstelle<Zaehlung[]>(page, "GET", `/api/v1/photos/${quelle}/counts`);
  const vorlage = zaehlungen.find((z) => z.object_set.startsWith("vorlage:"));
  expect(vorlage?.group).toBe("Rosa Blüte");
  expect(vorlage?.calibrated).toBe(false);
  expect(vorlage?.automatic.detections ?? 0).toBeGreaterThanOrEqual(2);
  await expect(page.locator(".betrachter-legende").getByText("Rosa Blüte")).toBeVisible();

  // Das zweite Foto der Erhebung ist mit derselben Vorlage gezählt.
  await expect
    .poll(
      async () =>
        (await schnittstelle<Zaehlung[]>(page, "GET", `/api/v1/photos/${weiteres}/counts`)).some(
          (z) => z.object_set === vorlage?.object_set && z.automatic.detections > 0,
        ),
      { timeout: 60_000, intervals: [2000] },
    )
    .toBe(true);

  await barrierefrei(page);
  expect(fremd).toEqual([]);
  expect(fehler).toEqual([]);
});
