import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { anmelden, barrierefrei, fotoHochladen, fremdeAnfragen, konsolenfehler, schnittstelle } from "./hilfen";

const DATEN = join(import.meta.dirname, "daten");
// Je ein Foto in einer eigenen Probefläche um den Aufnahmeort
const FOTOS: [string, number, number][] = [
  ["fall-1.jpg", 51.3408, 12.3712],
  ["fall-2.jpg", 51.341, 12.3716],
  ["fall-3.jpg", 51.3415, 12.3704],
];

interface Foto {
  id: string;
  status: string;
  capture_kind: string | null;
}

async function alleAusgewertet(seite: Page, projekt: string, erhebung: string): Promise<Foto[]> {
  let fotos: Foto[] = [];
  // Eine Anfrage je Runde und zwei Sekunden Abstand, damit die Anfragegrenze nicht greift.
  await expect
    .poll(
      async () => {
        fotos = await schnittstelle<Foto[]>(seite, "GET", `/api/v1/projects/${projekt}/photos?survey_id=${erhebung}&limit=50`);
        return fotos.length === FOTOS.length && fotos.every((f) => f.status === "ANALYSED" || f.status === "FAILED");
      },
      { timeout: 120_000, intervals: [2000] },
    )
    .toBe(true);
  return fotos;
}

function flaeche(code: string, breite: number, laenge: number) {
  const dy = 0.000018;
  const dx = 0.000029;
  return {
    type: "Feature",
    properties: { code },
    geometry: {
      type: "Polygon",
      coordinates: [
        [
          [laenge - dx, breite - dy],
          [laenge + dx, breite - dy],
          [laenge + dx, breite + dy],
          [laenge - dx, breite + dy],
          [laenge - dx, breite - dy],
        ],
      ],
    },
  };
}

test("Auswertung mit Intervall, Annahmen, Belegmarke, Freigabe und Darwin-Core-Archiv", async ({ page, browser, baseURL }) => {
  test.setTimeout(300_000);
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  const fehler = konsolenfehler(page);

  // Vorbereitung über die Schnittstelle: Probeflächen, Draufsichten, Zählung, Cluster, Bestätigung
  const verwaltungKontext = await browser.newContext({ baseURL });
  const verwaltung = await verwaltungKontext.newPage();
  await anmelden(verwaltung, "administration");
  const gebiet = JSON.parse(readFileSync(join(DATEN, "gebiet.geojson"), "utf-8")) as { geometry: unknown };
  const projekt = await schnittstelle<{ id: string }>(verwaltung, "POST", "/api/v1/projects", {
    name: "Auswertung der Auenwiese",
    default_license: "CC-BY-4.0",
  });
  await schnittstelle(verwaltung, "POST", `/api/v1/projects/${projekt.id}/members`, { email: "projektleitung@feldblick.test" });
  const erhebung = await schnittstelle<{ id: string }>(verwaltung, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Juli",
    area: gebiet.geometry,
    method: "QUADRAT",
    sampling_design: "SYSTEMATIC",
    total_area_m2: 74000,
  });
  await schnittstelle(verwaltung, "POST", `/api/v1/surveys/${erhebung.id}/plots`, {
    type: "FeatureCollection",
    features: FOTOS.map(([, breite, laenge], i) => flaeche(`Q${i + 1}`, breite, laenge)),
  });
  for (const [datei] of FOTOS) await fotoHochladen(verwaltung, projekt.id, erhebung.id, join(DATEN, datei));
  for (const foto of await alleAusgewertet(verwaltung, projekt.id, erhebung.id)) {
    if (foto.capture_kind !== "TOPDOWN") {
      await schnittstelle(verwaltung, "PUT", `/api/v1/photos/${foto.id}/capture-kind`, { capture_kind: "TOPDOWN", comment: "Draufsicht" });
    }
  }
  const fotos = await alleAusgewertet(verwaltung, projekt.id, erhebung.id);
  for (const foto of fotos) {
    await schnittstelle(verwaltung, "POST", `/api/v1/photos/${foto.id}/counts`, {});
    await schnittstelle(verwaltung, "POST", `/api/v1/photos/${foto.id}/species`, {});
  }
  await alleAusgewertet(verwaltung, projekt.id, erhebung.id);
  const klassen = (await schnittstelle<{ key: string; vegetation: boolean }[]>(verwaltung, "GET", "/api/v1/cover-classes"))
    .filter((k) => k.vegetation)
    .map((k) => k.key);
  for (const [n, foto] of fotos.entries()) {
    const ergebnisse = await schnittstelle<{ id: string; clusters: { index: number }[] }[]>(verwaltung, "GET", `/api/v1/photos/${foto.id}/structure`);
    for (const ergebnis of ergebnisse) {
      for (const [j, cluster] of ergebnis.clusters.entries()) {
        await schnittstelle(verwaltung, "PUT", `/api/v1/structure/${ergebnis.id}/clusters/${cluster.index}`, {
          cover_class: klassen[(j + n) % klassen.length],
        });
      }
    }
  }
  const arten = await schnittstelle<{ id: string; region: unknown }[]>(verwaltung, "GET", `/api/v1/photos/${fotos[0]?.id ?? ""}/species`);
  const ganzesBild = arten.find((a) => !a.region);
  if (ganzesBild) await schnittstelle(verwaltung, "POST", `/api/v1/species/${ganzesBild.id}/review`, { action: "bestaetigen", comment: "" });

  // Auswertung durch die Projektleitung
  await anmelden(page, "projektleitung");
  await page.goto(`/erhebungen/${erhebung.id}`);
  await page.getByRole("link", { name: "Auswertung", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Auswertung" })).toBeVisible();

  // Intervall und Annahmen der Dichte
  const intervall = page.getByRole("figure", { name: /Mittlere Dichte .* mit Konfidenzintervall/ });
  await expect(intervall).toBeVisible();
  await expect(intervall).toContainText("Intervall zu 95");
  const annahmen = page.locator("details.annahmen");
  await annahmen.locator("summary").click();
  await expect(annahmen.getByText("Stichprobenplan")).toBeVisible();
  const proFlaeche = page.getByRole("region", { name: "Dichte je Probefläche" });
  await proFlaeche.getByRole("button", { name: "Tabelle" }).click();
  await expect(proFlaeche.getByRole("table")).toBeVisible();
  await expect(proFlaeche.getByRole("row")).toHaveCount(FOTOS.length + 1);
  await expect(page.getByRole("img", { name: "Anteile je Probefläche" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Ordination" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Bray-Curtis-Unähnlichkeit" })).toBeVisible();

  // Beschreibung erzeugen, Belegmarke überfahren und anklicken
  await page.getByRole("button", { name: "Beschreibung erzeugen" }).click();
  const marke = page.locator("button.belegmarke").first();
  await expect(marke).toBeVisible({ timeout: 60_000 });
  await barrierefrei(page);
  const name = (await marke.textContent()) ?? "";
  await marke.hover();
  await expect(page.locator(".belegliste li[data-hervor]")).toContainText(name);
  await marke.click();
  const dialog = page.getByRole("dialog", { name: `Beleg ${name}` });
  await expect(dialog).toBeVisible();
  await expect(dialog.locator(".beleg-satz")).not.toBeEmpty();
  await barrierefrei(page);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();

  // Ein Beleg mit Foto führt zur Fotoansicht
  await page.locator(".beschreibung-satz", { hasText: "bestimmt und von Fachleuten bestätigt" }).locator("button.belegmarke").first().click();
  const fotoBeleg = page.getByRole("dialog").getByRole("link").first();
  await expect(fotoBeleg).toBeVisible();
  await fotoBeleg.press("Enter");
  await expect(page).toHaveURL(/\/fotos\//);
  // Die Navigation läuft als Übergang. Erst wenn die Auswertung samt Dialog verschwunden ist,
  // steht die Fotoansicht, sonst bricht der Schritt zurück den Übergang nur ab.
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("heading", { level: 1, name: "Auswertung" })).toHaveCount(0);
  await page.goBack();
  await expect(page.getByRole("heading", { level: 1, name: "Auswertung" })).toBeVisible();

  // Freigabe
  await page.getByRole("button", { name: "Freigeben" }).click();
  await expect(page.locator("#beschreibung").getByText("freigegeben", { exact: true })).toBeVisible();
  const liste = await schnittstelle<{ summaries: { status: string }[] }>(page, "GET", `/api/v1/surveys/${erhebung.id}/summaries?language=de`);
  expect(liste.summaries[0]?.status).toBe("RELEASED");

  // Darwin-Core-Archiv exportieren und herunterladen
  const exportTafel = page.locator("#export");
  await expect(exportTafel.getByRole("radio", { name: /Darwin-Core-Archiv/ })).toBeChecked();
  await exportTafel.getByRole("button", { name: "Export anfordern" }).click();
  const herunterladen = exportTafel.getByRole("link", { name: "Herunterladen" });
  await expect(herunterladen).toBeVisible({ timeout: 60_000 });
  const [download] = await Promise.all([page.waitForEvent("download"), herunterladen.click()]);
  const pfad = await download.path();
  const inhalt = readFileSync(pfad);
  expect(inhalt.subarray(0, 2).toString()).toBe("PK");
  expect(inhalt.includes(Buffer.from("meta.xml"))).toBe(true);
  await barrierefrei(page);

  // Druckansicht im Format A4
  await page.getByRole("link", { name: "Druckansicht" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Auswertung der Erhebung Juli" })).toBeVisible();
  await expect(page.getByText("Freigegebene Version")).toBeVisible();
  await barrierefrei(page);

  await verwaltungKontext.close();
  expect(fremd).toEqual([]);
  expect(fehler).toEqual([]);
});
