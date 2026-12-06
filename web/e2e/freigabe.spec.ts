import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { anmelden, barrierefrei, fotoHochladen, fremdeAnfragen, konsolenfehler, schnittstelle } from "./hilfen";

const DATEN = join(import.meta.dirname, "daten");

interface Bestimmung {
  region: unknown;
  top: { taxon_key: number; name: string } | null;
}

interface Sensibel {
  id: string;
  canonical_name: string;
}

test("Erhebung öffentlich freigeben, mit sensibler Art und unkenntlichen Fotos, und widerrufen", async ({ page, browser, baseURL }) => {
  test.setTimeout(180_000);
  await anmelden(page, "administration");
  const gebiet = JSON.parse(readFileSync(join(DATEN, "gebiet.geojson"), "utf-8")) as { geometry: unknown };
  const projekt = await schnittstelle<{ id: string }>(page, "POST", "/api/v1/projects", {
    name: "Freigabe Saum",
    default_license: "CC-BY-4.0",
  });
  const erhebung = await schnittstelle<{ id: string }>(page, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Saum im Mai",
    description: "Ein Saum am Feldweg mit Blütenpflanzen.",
    area: gebiet.geometry,
  });
  const foto = await fotoHochladen(page, projekt.id, erhebung.id, join(DATEN, "fall-2.jpg"));
  // Die Draufsicht erhält nach ihrem Analyseweg keine Artbestimmung. Sie wird hier angefordert.
  await expect
    .poll(async () => (await schnittstelle<{ status: string }>(page, "GET", `/api/v1/photos/${foto}`)).status, {
      timeout: 90_000,
      intervals: [2000],
    })
    .toMatch(/^(ANALYSED|FAILED)$/);
  const vorher = await schnittstelle<Bestimmung[]>(page, "GET", `/api/v1/photos/${foto}/species`);
  if (!vorher.some((a) => !a.region)) await schnittstelle(page, "POST", `/api/v1/photos/${foto}/species`, {});
  let art: Bestimmung["top"] = null;
  await expect
    .poll(
      async () => {
        const arten = await schnittstelle<Bestimmung[]>(page, "GET", `/api/v1/photos/${foto}/species`);
        art = arten.find((a) => !a.region)?.top ?? null;
        return art !== null;
      },
      { timeout: 90_000, intervals: [2000] },
    )
    .toBe(true);
  const sensibel = await schnittstelle<Sensibel>(page, "POST", "/api/v1/admin/sensitive-taxa", {
    gbif_key: (art as Bestimmung["top"])?.taxon_key,
    note: "Prüfung der Freigabe",
  });

  // Die Projektleitung legt die Freigabe auf der Seite der Erhebung an und kopiert die Adresse.
  await page.goto(`/erhebungen/${erhebung.id}`);
  await page.getByRole("button", { name: "Freigeben" }).click();
  await expect(page.getByText("Die Erhebung ist nicht öffentlich freigegeben.")).toBeVisible();
  await page.getByRole("button", { name: "Freigabe anlegen" }).click();
  const feld = page.getByLabel("Adresse der Freigabe");
  await expect(feld).toHaveValue(/\/oeffentlich\/[\w-]{32}$/);
  const adresse = await feld.inputValue();
  await expect(page.getByText("Die Adresse erscheint nur jetzt")).toBeVisible();
  await expect(page.getByText("aktiv", { exact: true })).toBeVisible();

  // Ohne Anmeldung zeigt die Leseansicht verallgemeinerte Orte und das unkenntlich gemachte Foto.
  const fremdKontext = await browser.newContext({ baseURL });
  const leser = await fremdKontext.newPage();
  const fremd = fremdeAnfragen(leser, baseURL ?? "");
  const fehler = konsolenfehler(leser);
  await leser.goto(new URL(adresse).pathname);
  await expect(leser.getByRole("heading", { level: 1, name: "Saum im Mai" })).toBeVisible();
  await expect(leser.getByText("Orte verallgemeinert")).toBeVisible();
  await expect(leser.getByRole("heading", { name: "Rasterzellen der Fotos" })).toBeVisible();
  await expect(leser.getByRole("table").getByText(sensibel.canonical_name)).toBeVisible();
  await expect(leser.getByText("Fundort geschützt")).toBeVisible();
  const bild = leser.getByRole("img", { name: "Foto 1" });
  await expect(bild).toBeVisible({ timeout: 90_000 });
  await expect.poll(() => bild.evaluate((b: HTMLImageElement) => b.complete && b.naturalWidth > 0)).toBe(true);
  expect(await bild.getAttribute("src")).toMatch(/\/api\/v1\/public\/[\w-]+\/photos\/[\w-]+\/image$/);
  await expect(leser.getByRole("navigation", { name: "Hauptnavigation" })).toHaveCount(0);
  await barrierefrei(leser);

  // Widerrufen beendet den Zugang sofort.
  await page.getByRole("button", { name: "Widerrufen" }).click();
  await expect(page.getByText(/^widerrufen am/)).toBeVisible();
  await leser.reload();
  await expect(leser.getByText("Diese Freigabe gibt es nicht oder nicht mehr.")).toBeVisible();
  expect(fremd).toEqual([]);
  expect(fehler.filter((f) => !f.includes("404"))).toEqual([]);
  await fremdKontext.close();

  // Die Art verlässt die Liste wieder, damit andere Tests genaue Orte sehen.
  await page.goto("/betrieb/einstellungen");
  await expect(page.getByRole("heading", { name: "Sensible Taxa" })).toBeVisible();
  await page.getByRole("button", { name: `${sensibel.canonical_name} aus der Liste nehmen` }).click();
  await expect(page.getByText("Die Liste ist leer.", { exact: false })).toBeVisible();
  await barrierefrei(page);
});
