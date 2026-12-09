import { expect, test, type Locator, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { WELTKARTE } from "../playwright.config";
import { anmelden, fotoHochladen, konsolenfehler, schnittstelle } from "./hilfen";

/*
 * Die Grundkarte deckt nur Deutschland ab. Außerhalb erklärt ein Hinweis die leere Fläche, oder
 * die zweite Grundkarte übernimmt, wenn ihr Dienst freigegeben ist. Die drei Erhebungen liegen
 * dort, wo die Erhebungen der Demo liegen: bei Leipzig, bei Eindhoven und am Standort San Joaquin.
 */

const DATEN = join(import.meta.dirname, "daten");
const DEMO = JSON.parse(readFileSync(join(import.meta.dirname, "..", "..", "daten", "demo", "manifest.json"), "utf8")) as {
  erhebungen: { schluessel: string; name: string; gebiet: [number, number][] | null }[];
  fotos: { erhebung: string; ort: { lat: number; lon: number; genauigkeit_m: number } | null }[];
};
const HINWEIS = "Die Grundkarte deckt nur Deutschland ab.";
const DIENST = "/api/v1/operations/services/basemap_world";

interface Erhebung {
  id: string;
  name: string;
}

function mitte(gebiet: [number, number][] | null): { lat: number; lon: number } | null {
  if (!gebiet?.length) return null;
  const lon = gebiet.map((p) => p[0]);
  const lat = gebiet.map((p) => p[1]);
  return { lon: (Math.min(...lon) + Math.max(...lon)) / 2, lat: (Math.min(...lat) + Math.max(...lat)) / 2 };
}

async function erhebungenAnlegen(seite: Page): Promise<Record<string, Erhebung>> {
  const angelegt: Record<string, Erhebung> = {};
  for (const vorlage of DEMO.erhebungen) {
    // Je Erhebung ein Projekt, weil dieselbe Datei in einem Projekt als Dublette gilt.
    const projekt = await schnittstelle<{ id: string }>(seite, "POST", "/api/v1/projects", { name: `Grundkarte ${vorlage.schluessel}` });
    const erhebung = await schnittstelle<Erhebung>(seite, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
      name: vorlage.name,
      method: "FREE",
      area: vorlage.gebiet ? { type: "Polygon", coordinates: [vorlage.gebiet] } : null,
    });
    angelegt[vorlage.schluessel] = erhebung;
    // Ein Foto am ersten Ort der Demo. Ohne Gebiet bestimmt es allein den Ausschnitt der Karte.
    // Die Luftbilder der Demo tragen ihren Ort in der Datei, hier steht dafür die Mitte des Gebiets.
    const ort = DEMO.fotos.find((f) => f.erhebung === vorlage.schluessel && f.ort)?.ort ?? mitte(vorlage.gebiet);
    if (!ort) throw new Error(`Die Erhebung ${vorlage.schluessel} hat weder Fotoort noch Gebiet.`);
    const herkunft = { lizenz: "CC-BY-4.0", urheber: "Erfassungsteam Feldrand" };
    const foto = await fotoHochladen(seite, projekt.id, erhebung.id, join(DATEN, "ohne-ort.jpg"), herkunft, ort, `${vorlage.schluessel}.jpg`);
    expect(foto).not.toBe("");
  }
  return angelegt;
}

async function karteOeffnen(seite: Page, erhebung: Erhebung): Promise<Locator> {
  await seite.goto(`/erhebungen/${erhebung.id}`);
  await expect(seite.getByRole("heading", { level: 1, name: erhebung.name })).toBeVisible();
  const rahmen = seite.getByRole("region", { name: "Karte der Erhebung" });
  await rahmen.scrollIntoViewIfNeeded();
  await expect(rahmen.locator(".karte[data-bereit='ja']")).toBeVisible();
  return rahmen;
}

interface Kasten {
  x: number;
  y: number;
  width: number;
  height: number;
}

async function kasten(element: Locator): Promise<Kasten> {
  const box = await element.boundingBox();
  if (!box) throw new Error("Element ohne Fläche");
  return box;
}

function ueberlappt(a: Kasten, b: Kasten): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

/* Der Hinweis steht ganz in der Karte und verdeckt weder Zoomknöpfe noch Maßstab noch Quellenangabe. */
async function hinweisLiegtRuhig(rahmen: Locator): Promise<void> {
  const hinweis = await kasten(rahmen.locator(".karte-hinweis"));
  const flaeche = await kasten(rahmen);
  expect(hinweis.x).toBeGreaterThanOrEqual(flaeche.x);
  expect(hinweis.y).toBeGreaterThanOrEqual(flaeche.y);
  expect(hinweis.x + hinweis.width).toBeLessThanOrEqual(flaeche.x + flaeche.width);
  expect(hinweis.y + hinweis.height).toBeLessThanOrEqual(flaeche.y + flaeche.height);
  expect(hinweis.height).toBeLessThanOrEqual(flaeche.height / 4);
  for (const nachbar of [".maplibregl-ctrl-group", ".maplibregl-ctrl-scale", ".kartenrahmen-quelle"]) {
    expect(ueberlappt(hinweis, await kasten(rahmen.locator(nachbar))), `Hinweis über ${nachbar}`).toBe(false);
  }
}

/* Die Namensnennung der zweiten Grundkarte steht am Kartenrand, mit Jahr und Verweis, und lässt den Maßstab frei. */
async function quelleStehtRichtig(rahmen: Locator): Promise<void> {
  const quelle = rahmen.locator(".kartenrahmen-quelle");
  await expect(quelle).toContainText(`Attrappe einer weltweiten Grundkarte im Entwicklungsbetrieb (${new Date().getFullYear()})`);
  const verweis = quelle.getByRole("link", { name: "Verweis auf die Lizenz" });
  await expect(verweis).toHaveAttribute("href", "https://creativecommons.org/licenses/by/4.0/");
  await expect(verweis).toHaveAttribute("rel", "noreferrer noopener");
  const flaeche = await kasten(rahmen);
  const angabe = await kasten(quelle);
  expect(angabe.x).toBeGreaterThanOrEqual(flaeche.x);
  expect(angabe.x + angabe.width).toBeLessThanOrEqual(flaeche.x + flaeche.width + 1);
  expect(angabe.y + angabe.height).toBeLessThanOrEqual(flaeche.y + flaeche.height + 1);
  expect(ueberlappt(angabe, await kasten(rahmen.locator(".maplibregl-ctrl-scale"))), "Quellenangabe über dem Maßstab").toBe(false);
  expect(ueberlappt(angabe, await kasten(rahmen.locator(".maplibregl-ctrl-group"))), "Quellenangabe über den Zoomknöpfen").toBe(false);
}

/* Anfragen des Browsers an die zweite Grundkarte mit dem Status der Antwort. */
function anfragenAnWeltkarte(seite: Page): { adresse: string; status: number; art: string }[] {
  const gesehen: { adresse: string; status: number; art: string }[] = [];
  seite.on("request", (anfrage) => {
    if (anfrage.url().startsWith(WELTKARTE)) gesehen.push({ adresse: anfrage.url(), status: 0, art: "" });
  });
  seite.on("response", (antwort) => {
    const eintrag = gesehen.find((g) => g.adresse === antwort.url() && g.status === 0);
    if (eintrag) {
      eintrag.status = antwort.status();
      eintrag.art = antwort.headers()["content-type"] ?? "";
    }
  });
  return gesehen;
}

test.afterEach(async ({ page }) => {
  // Die zweite Grundkarte bleibt für alle folgenden Tests abgeschaltet.
  await page.goto("/");
  await schnittstelle(page, "PUT", DIENST, { enabled: false });
});

test("Karte außerhalb Deutschlands: Hinweis ohne zweite Grundkarte, Kacheln mit ihr", async ({ page }) => {
  const fehler = konsolenfehler(page);
  const weltkarte = anfragenAnWeltkarte(page);
  await anmelden(page, "administration");
  const erhebungen = await erhebungenAnlegen(page);
  const leipzig = erhebungen.saum;
  const eindhoven = erhebungen.bluehflaeche;
  const sanJoaquin = erhebungen.kronen;
  if (!leipzig || !eindhoven || !sanJoaquin) throw new Error("Das Manifest der Demo nennt die drei Erhebungen nicht.");

  await test.step("ohne Freigabe: Hinweis außerhalb, nichts geht an die zweite Grundkarte", async () => {
    const instanz = await schnittstelle<{ basemap: { world: unknown; coverage: string }; services_off: string[] }>(page, "GET", "/api/v1/interface/instance");
    expect(instanz.basemap.world).toBeNull();
    expect(instanz.basemap.coverage).toBe("deutschland");
    expect(instanz.services_off).toContain("basemap_world");

    const innen = await karteOeffnen(page, leipzig);
    await expect(innen.locator(".karte")).toHaveAttribute("data-grundkarte", "grund");
    await expect(innen.locator(".karte-hinweis")).toHaveCount(0);

    for (const erhebung of [eindhoven, sanJoaquin]) {
      const rahmen = await karteOeffnen(page, erhebung);
      await expect(rahmen.locator(".karte")).toHaveAttribute("data-grundkarte", "grund");
      await expect(rahmen.getByRole("note")).toHaveText(HINWEIS);
      await hinweisLiegtRuhig(rahmen);
      // Fehlende Kacheln außerhalb des Gebiets sind erklärt und kein Fehler.
      await expect(rahmen.locator(".karte-zustand[data-zustand='fehler']")).toHaveCount(0);
    }
    expect(weltkarte).toEqual([]);
  });

  await test.step("mit Freigabe: Kacheln der zweiten Grundkarte außerhalb, die erste innen", async () => {
    await schnittstelle(page, "PUT", DIENST, { enabled: true });
    for (const erhebung of [eindhoven, sanJoaquin]) {
      weltkarte.length = 0;
      const rahmen = await karteOeffnen(page, erhebung);
      await expect(rahmen.locator(".karte")).toHaveAttribute("data-grundkarte", "welt");
      await expect(rahmen.locator(".karte-hinweis")).toHaveCount(0);
      await quelleStehtRichtig(rahmen);
      await expect.poll(() => weltkarte.filter((w) => w.status === 200 && w.art === "image/png").length).toBeGreaterThan(0);
      expect(weltkarte.filter((w) => w.status !== 200)).toEqual([]);
      expect(weltkarte.every((w) => /^\/\d+\/\d+\/\d+\.png$/.test(new URL(w.adresse).pathname))).toBe(true);
    }

    // Im schmalen Fenster steht die lange Namensnennung unter der Karte statt darin.
    await page.setViewportSize({ width: 390, height: 844 });
    const schmal = await karteOeffnen(page, sanJoaquin);
    await expect(schmal.locator(".karte")).toHaveAttribute("data-grundkarte", "welt");
    await quelleStehtRichtig(schmal);
    const karte = await kasten(schmal.locator(".karte"));
    const angabe = await kasten(schmal.locator(".kartenrahmen-quelle"));
    expect(angabe.y).toBeGreaterThanOrEqual(karte.y + karte.height - 1);
    await page.setViewportSize({ width: 1440, height: 900 });

    weltkarte.length = 0;
    const innen = await karteOeffnen(page, leipzig);
    await expect(innen.locator(".karte")).toHaveAttribute("data-grundkarte", "grund");
    await expect(innen.locator(".karte-hinweis")).toHaveCount(0);
    expect(weltkarte).toEqual([]);

    // Herauszoomen bis über die Grenze: Die Karte wechselt die Grundkarte und behält Ausschnitt und Ebenen.
    const kleiner = innen.getByRole("button", { name: "Zoom out" });
    for (let i = 0; i < 6; i += 1) await kleiner.click();
    await expect(innen.locator(".karte")).toHaveAttribute("data-grundkarte", "welt");
    await expect(innen.locator(".karte[data-bereit='ja']")).toBeVisible();
    await expect.poll(async () => (await innen.locator(".karte").getAttribute("data-ebenen")) ?? "").toMatch(/gebiet:[1-9]/);
    expect(weltkarte.filter((w) => w.status === 200).length).toBeGreaterThan(0);
    await expect(innen.locator(".maplibregl-ctrl-scale")).toHaveText(/km/);
  });

  expect(fehler).toEqual([]);
});
