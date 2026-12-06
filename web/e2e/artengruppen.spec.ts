import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { anmelden, barrierefrei, fotoHochladen, fremdeAnfragen, konsolenfehler, schnittstelle } from "./hilfen";

const DATEN = join(import.meta.dirname, "daten");

interface Zaehlung {
  object_set: string;
}

test("Insekt auf Blüte mit der Liste der Bestäuber bestimmen und Liste je Projekt festlegen", async ({ page, baseURL }) => {
  test.setTimeout(150_000);
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  const fehler = konsolenfehler(page);
  await anmelden(page, "administration");
  const projekt = await schnittstelle<{ id: string }>(page, "POST", "/api/v1/projects", { name: "Bestäuber", default_license: "CC-BY-4.0" });
  const gebiet = JSON.parse(readFileSync(join(DATEN, "gebiet.geojson"), "utf-8")) as { geometry: unknown };
  const erhebung = await schnittstelle<{ id: string }>(page, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Juli",
    area: gebiet.geometry,
  });
  const fotoId = await fotoHochladen(page, projekt.id, erhebung.id, join(DATEN, "wiese-1.jpg"));
  await schnittstelle(page, "POST", `/api/v1/photos/${fotoId}/counts`, {});
  await expect
    .poll(async () => (await schnittstelle<Zaehlung[]>(page, "GET", `/api/v1/photos/${fotoId}/counts`)).length, {
      timeout: 90_000,
      intervals: [2000],
    })
    .toBeGreaterThan(0);
  // Der Simulator erkennt keine Insekten. Eine Fachperson ergänzt die Markierung.
  await schnittstelle(page, "POST", `/api/v1/photos/${fotoId}/detections`, {
    object_set: "blueten",
    label: "insekt",
    bbox: [400, 300, 460, 350],
  });

  await page.goto(`/fotos/${fotoId}`);
  await page.getByRole("tab", { name: "Zählung" }).click();
  await page.getByRole("button", { name: "Art im Rahmen der Markierung Insekt auf Blüte bestimmen" }).click();
  await expect(page.getByRole("tab", { name: "Arten" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByText("Kandidatenliste Bestäuber Deutschland, gewählt nach der Markierung, aus der der Ausschnitt stammt.")).toBeVisible({
    timeout: 90_000,
  });
  await expect(page.locator(".arten-titel")).toHaveText(/Ausschnitt/);
  await expect(page.getByText(/Für diese Artengruppe gibt es keinen Prüfsatz/)).toBeVisible();
  await barrierefrei(page);

  // Die Projektleitung legt die Liste der Großpilze fest und gibt die Wahl danach zurück.
  await page.goto(`/projekte/${projekt.id}`);
  await page.getByRole("tab", { name: "Artbestimmung" }).click();
  const auswahl = page.getByLabel("Kandidatenliste der Artbestimmung");
  await expect(auswahl).toHaveValue("");
  await auswahl.selectOption("grosspilze-de");
  await page.getByRole("button", { name: "Liste übernehmen" }).click();
  await expect(page.getByText("Die Liste gilt für neue Bestimmungen.", { exact: false })).toBeVisible();
  const gesetzt = await schnittstelle<{ candidate_list: string | null }>(page, "GET", `/api/v1/projects/${projekt.id}`);
  expect(gesetzt.candidate_list).toBe("grosspilze-de");
  await barrierefrei(page);
  await auswahl.selectOption("");
  await page.getByRole("button", { name: "Liste übernehmen" }).click();
  await expect
    .poll(async () => (await schnittstelle<{ candidate_list: string | null }>(page, "GET", `/api/v1/projects/${projekt.id}`)).candidate_list)
    .toBeNull();

  expect(fremd).toEqual([]);
  expect(fehler).toEqual([]);
});
