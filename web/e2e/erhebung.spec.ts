import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { anmelden, barrierefrei, fremdeAnfragen } from "./hilfen";

const DATEN = join(import.meta.dirname, "daten");

async function ebenenStand(seite: Page): Promise<string> {
  const karte = seite.locator(".karte[data-bereit='ja']").first();
  await expect(karte).toBeVisible();
  return (await karte.getAttribute("data-ebenen")) ?? "";
}

test("Projekt und Erhebung mit Raster anlegen, Fotos hochladen, Ort setzen, Karte und Ebenen", async ({ page, baseURL }) => {
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  await anmelden(page, "administration");

  await page.getByRole("button", { name: "Neues Projekt" }).click();
  const dialog = page.getByRole("dialog", { name: "Neues Projekt" });
  await dialog.getByLabel("Name").fill("Wiesen 2026");
  await dialog.getByLabel("Beschreibung").fill("Blühstreifen und Mähwiesen im Testgebiet");
  await dialog.getByRole("button", { name: "Projekt anlegen" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Wiesen 2026" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Pfad" })).toContainText("Wiesen 2026");

  await page.getByRole("link", { name: "Neue Erhebung" }).first().click();
  await page.getByLabel("Name").fill("Mahd Juni");
  await expect(page.getByLabel("Stichprobenplan")).toHaveValue("SYSTEMATIC");
  await page.getByRole("button", { name: "Weiter" }).click();

  await page.locator("input[type=file]").setInputFiles(join(DATEN, "gebiet.geojson"));
  await expect(page.getByText("Gebiet mit 4 Eckpunkten gesetzt.")).toBeVisible();
  await barrierefrei(page);
  await page.getByRole("button", { name: "Weiter" }).click();

  await page.getByLabel("Abstand der Flächen in m").fill("50");
  await page.getByRole("button", { name: "Vorschau erzeugen" }).click();
  await expect(page.getByText(/Probeflächen erzeugt und gespeichert/)).toBeVisible();
  const flaechen = await page.getByRole("table", { name: "Erzeugte Probeflächen" }).getByRole("row").count();
  expect(flaechen).toBeGreaterThan(4);
  await page.getByRole("button", { name: "Erhebung öffnen" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "Mahd Juni" })).toBeVisible();
  // CC BY verlangt einen Namen. Ohne ihn bleibt das Hochladen gesperrt.
  await expect(page.locator(".upload input[type=file]")).toBeDisabled();
  await page.getByLabel("Urheberin oder Urheber").fill("Erfassungsteam Feldrand");
  await page
    .locator(".upload input[type=file]")
    .setInputFiles(["wiese-1.jpg", "wiese-2.jpg", "ohne-ort.jpg"].map((d) => join(DATEN, d)));
  await expect(page.getByText("3 angenommen, 0 Dubletten, 0 abgelehnt")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("heading", { name: "Fotos ohne Ort (1)" })).toBeVisible();

  await page.getByRole("region", { name: "Karte der Erhebung" }).scrollIntoViewIfNeeded();
  await expect.poll(() => ebenenStand(page)).toMatch(/flaechen:[1-9]/);
  await expect.poll(() => ebenenStand(page)).toMatch(/fotos:[1-9]/);
  await page.getByRole("button", { name: "Auf Karte setzen" }).click();
  await expect(page.getByText("Klicken Sie auf die Karte, um den Ort von ohne-ort.jpg zu setzen.")).toBeVisible();
  const flaeche = page.locator(".karte canvas");
  const box = await flaeche.boundingBox();
  if (!box) throw new Error("Karte ohne Fläche");
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await expect(page.getByRole("heading", { name: /Fotos ohne Ort/ })).toHaveCount(0);

  await page.getByRole("button", { name: "Probeflächen zeigen" }).click();
  await expect.poll(() => ebenenStand(page)).not.toMatch(/(^| )flaechen:/);
  await page.getByRole("button", { name: "Landbedeckung zeigen" }).click();
  await expect.poll(() => ebenenStand(page)).toMatch(/land-punkte:/);
  await barrierefrei(page);

  await page.getByRole("tab", { name: "Liste" }).click();
  const fotos = page.getByRole("table", { name: "Fotos" });
  await expect(fotos.getByRole("row")).toHaveCount(4);
  await expect(fotos.getByText("ohne Ort")).toHaveCount(0);
  await expect(page.getByRole("table", { name: "Probeflächen" }).getByRole("row")).toHaveCount(flaechen);
  await barrierefrei(page);
  expect(fremd).toEqual([]);
});
