import { expect, test, type Locator, type Page } from "@playwright/test";
import { join } from "node:path";
import { anmelden, barrierefrei, fotoHochladen, fremdeAnfragen, konsolenfehler, schnittstelle, tabBis } from "./hilfen";

/*
 * Fotos am selben Ort und Orte mit großer Unsicherheit. Sieben Fotos tragen dieselbe Koordinate
 * mit 6000 m Genauigkeit, wie die verallgemeinerten Orte offener Datensätze. Ein achtes liegt
 * 400 m daneben und ist auf 5 m genau. Die Karte hält die sieben auf jeder Zoomstufe als Bündel
 * zusammen und öffnet beim Klick ihre Auswahl.
 */

const DATEN = join(import.meta.dirname, "daten");
const SIEBEN = ["fall-1.jpg", "fall-2.jpg", "fall-3.jpg", "wiese-1.jpg", "wiese-2.jpg", "hauptweg-nah.jpg", "hauptweg-drauf.jpg"];
const ORT = { lat: 51.25, lon: 12.35 };
const DANEBEN = { lat: 51.2528, lon: 12.3541 };
const HERKUNFT = { lizenz: "CC0-1.0", urheber: "Erfassungsteam Feldrand" };
const STATUS = /hochgeladen|in Auswertung|ausgewertet/;
// Die Karte zählt gezeichnete Teile je Kachel. Ein Kreis über mehrere Kacheln zählt mehrfach.
const KREIS = /(^| )unsicherheit:[1-9]\d*( |$)/;

interface Anlage {
  erhebung: string;
  fotos: Record<string, string>;
}

interface Rechteck {
  x: number;
  y: number;
  width: number;
  height: number;
}

async function ebenenStand(seite: Page): Promise<string> {
  const karte = seite.locator(".karte[data-bereit='ja']").first();
  await expect(karte).toBeVisible();
  return (await karte.getAttribute("data-ebenen")) ?? "";
}

async function rechteck(element: Locator): Promise<Rechteck> {
  const box = await element.boundingBox();
  if (!box) throw new Error("Element ohne Fläche");
  return box;
}

function liegtIn(innen: Rechteck, aussen: Rechteck): boolean {
  return (
    innen.x >= aussen.x - 0.5 &&
    innen.y >= aussen.y - 0.5 &&
    innen.x + innen.width <= aussen.x + aussen.width + 0.5 &&
    innen.y + innen.height <= aussen.y + aussen.height + 0.5
  );
}

function ueberschneiden(a: Rechteck, b: Rechteck): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

/* Erhebung mit den sieben Fotos am selben Ort und einem genauen Foto daneben. */
async function anlegen(seite: Page, name: string): Promise<Anlage> {
  const projekt = await schnittstelle<{ id: string }>(seite, "POST", "/api/v1/projects", { name });
  const erhebung = await schnittstelle<{ id: string }>(seite, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Säume im Mai",
    method: "FREE",
  });
  const fotos: Record<string, string> = {};
  for (const datei of SIEBEN) {
    const id = await fotoHochladen(seite, projekt.id, erhebung.id, join(DATEN, datei), HERKUNFT);
    expect(id).not.toBe("");
    // Die Dateien tragen eigene Orte. Alle sieben bekommen dieselbe Koordinate mit 6000 m.
    await schnittstelle(seite, "PATCH", `/api/v1/photos/${id}`, { ...ORT, location_source: "DEVICE", location_accuracy_m: 6000 });
    fotos[datei] = id;
  }
  const genau = await fotoHochladen(seite, projekt.id, erhebung.id, join(DATEN, "feld-1.jpg"), HERKUNFT, { ...DANEBEN, genauigkeit_m: 5 });
  expect(genau).not.toBe("");
  fotos["feld-1.jpg"] = genau;
  return { erhebung: erhebung.id, fotos };
}

async function karteOeffnen(seite: Page, erhebung: string): Promise<Locator> {
  await seite.goto(`/erhebungen/${erhebung}`);
  await expect(seite.getByRole("heading", { level: 1, name: "Säume im Mai" })).toBeVisible();
  const rahmen = seite.getByRole("region", { name: "Karte der Erhebung" });
  await rahmen.scrollIntoViewIfNeeded();
  await expect(rahmen.locator(".karte[data-bereit='ja']")).toBeVisible();
  return rahmen;
}

/* Zoomt über das Bündel aller acht Fotos heran, bis die sieben am selben Ort allein stehen. */
async function zuDenSieben(seite: Page, rahmen: Locator): Promise<Locator> {
  const alle = rahmen.getByRole("button", { name: "8 Fotos, näher heranzoomen" });
  await expect(alle).toBeVisible();
  await expect(alle).toHaveAttribute("data-teilbar", "ja");
  await alle.focus();
  await seite.keyboard.press("Enter");
  const sieben = rahmen.getByRole("button", { name: "7 Fotos am selben Ort, Auswahl öffnen" });
  await expect(sieben).toBeVisible();
  await expect(sieben).toHaveAttribute("data-teilbar", "nein");
  await expect(sieben).toHaveAttribute("aria-haspopup", "dialog");
  await expect(sieben).toHaveText("7");
  return sieben;
}

async function auswahlOeffnen(seite: Page, rahmen: Locator): Promise<Locator> {
  const sieben = await zuDenSieben(seite, rahmen);
  await sieben.focus();
  await seite.keyboard.press("Enter");
  const auswahl = rahmen.getByRole("dialog", { name: "7 Fotos an diesem Ort" });
  await expect(auswahl).toBeVisible();
  await expect(auswahl.getByRole("list").getByRole("button")).toHaveCount(7);
  return auswahl;
}

test("Sieben Fotos an derselben Koordinate lassen sich über die Karte einzeln wählen und öffnen", async ({ page, baseURL }) => {
  test.setTimeout(180_000);
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  const fehler = konsolenfehler(page);
  await anmelden(page, "administration");
  const anlage = await anlegen(page, "Säume am Auwald");

  // Die Schnittstelle nennt Genauigkeit und Herkunft des Orts je Foto.
  const daten = await schnittstelle<{
    photos: { features: { geometry: { coordinates: [number, number] }; properties: { id: string; location_accuracy_m: number | null; location_source: string | null } }[] };
  }>(page, "GET", `/api/v1/surveys/${anlage.erhebung}/map`);
  const amOrt = daten.photos.features.filter((f) => f.geometry.coordinates[0] === ORT.lon && f.geometry.coordinates[1] === ORT.lat);
  expect(amOrt).toHaveLength(7);
  expect(amOrt.every((f) => f.properties.location_accuracy_m === 6000 && f.properties.location_source === "DEVICE")).toBe(true);
  expect(daten.photos.features.find((f) => f.properties.id === anlage.fotos["feld-1.jpg"])?.properties.location_accuracy_m).toBe(5);

  const rahmen = await karteOeffnen(page, anlage.erhebung);
  const karte = await rechteck(rahmen.locator(".karte"));

  // Der erste Ausschnitt zeigt das Gebiet der Kreise, nicht nur den einen Punkt. Der Maßstab
  // steht deshalb in Kilometern.
  await expect(rahmen.locator(".maplibregl-ctrl-scale")).toHaveText(/km$/);

  // Mit der Tastatur zum Bündel, heranzoomen, Auswahl öffnen. Der Fokus steht auf dem ersten Foto.
  await rahmen.locator(".karte canvas").focus();
  await tabBis(page, ".karten-buendel");
  await expect(page.locator(".karten-buendel:focus")).toHaveText("8");
  await page.keyboard.press("Enter");
  const sieben = rahmen.getByRole("button", { name: "7 Fotos am selben Ort, Auswahl öffnen" });
  await expect(sieben).toBeVisible();
  await expect(sieben).toHaveAttribute("data-teilbar", "nein");
  // Das genaue Foto daneben steht jetzt als eigener Punkt auf der Karte.
  await expect.poll(() => ebenenStand(page)).toMatch(/(^| )fotos:1( |$)/);
  await sieben.focus();
  await page.keyboard.press("Enter");
  const auswahl = rahmen.getByRole("dialog", { name: "7 Fotos an diesem Ort" });
  await expect(auswahl).toBeVisible();
  await expect(sieben).toHaveAttribute("aria-expanded", "true");
  const eintraege = auswahl.getByRole("list").getByRole("button");
  await expect(eintraege).toHaveCount(7);
  await expect(eintraege.first()).toBeFocused();

  // Jeder Eintrag zeigt Vorschaubild, Name und Status.
  const namen = await eintraege.locator(".karten-wahl-name").allTextContents();
  expect([...namen].sort()).toEqual([...SIEBEN].sort());
  for (let i = 0; i < 7; i += 1) {
    const eintrag = eintraege.nth(i);
    await expect(eintrag.locator(".karten-wahl-zusatz")).toHaveText(STATUS);
    await eintrag.scrollIntoViewIfNeeded();
    await expect.poll(() => eintrag.locator("img").evaluate((bild: HTMLImageElement) => bild.complete && bild.naturalWidth > 0)).toBe(true);
    const bild = await rechteck(eintrag.locator("img"));
    expect(bild.width).toBe(48);
    expect(bild.height).toBe(48);
  }
  await eintraege.first().scrollIntoViewIfNeeded();

  // Die Auswahl liegt ganz in der Karte und verdeckt ihr Bündel nicht.
  const fenster = await rechteck(auswahl);
  expect(liegtIn(fenster, karte)).toBe(true);
  expect(ueberschneiden(fenster, await rechteck(sieben))).toBe(false);
  expect(fenster.width).toBeGreaterThanOrEqual(280);
  await barrierefrei(page);

  // Pfeiltasten wechseln den Eintrag, die Eingabetaste wählt. Jedes der sieben Fotos erscheint
  // mit Kreis, Hinweis und dem Verweis auf seine Seite.
  const gewaehlt = page.getByRole("region", { name: "Gewähltes Foto" });
  for (let i = 0; i < 7; i += 1) {
    const name = namen[i] ?? "";
    await expect(eintraege.nth(i)).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(gewaehlt.getByRole("heading")).toHaveText(name);
    await expect(eintraege.nth(i)).toHaveAttribute("aria-current", "true");
    await expect(auswahl.locator("[aria-current='true']")).toHaveCount(1);
    await expect(gewaehlt.getByRole("note")).toContainText("Ort ungenau, etwa ± 6 km");
    await expect(gewaehlt.getByRole("link", { name: "Foto öffnen" })).toHaveAttribute("href", `/fotos/${anlage.fotos[name] ?? ""}`);
    await expect.poll(() => ebenenStand(page)).toMatch(KREIS);
    await page.keyboard.press("ArrowDown");
  }
  // Der Kreis ist in den Blick gekommen, die Karte zeigt wieder Kilometer. Die Auswahl bleibt in der Karte.
  await expect(rahmen.locator(".maplibregl-ctrl-scale")).toHaveText(/km$/);
  await expect(page.locator(".legende").filter({ hasText: "Unsicherheit des Orts" })).toBeVisible();
  expect(liegtIn(await rechteck(auswahl), karte)).toBe(true);
  await barrierefrei(page);

  // Escape schließt die Auswahl, das gewählte Foto bleibt.
  await page.keyboard.press("Escape");
  await expect(auswahl).toHaveCount(0);
  await expect(gewaehlt.getByRole("heading")).toHaveText(namen[6] ?? "");

  // Jedes der sieben Fotos öffnet sich von der Karte aus auf seiner eigenen Seite.
  for (let i = 0; i < 7; i += 1) {
    const name = namen[i] ?? "";
    const frisch = await karteOeffnen(page, anlage.erhebung);
    const liste = await auswahlOeffnen(page, frisch);
    await liste.getByRole("button", { name: new RegExp(`^${name.replace(".", "\\.")}`) }).click();
    await page.getByRole("region", { name: "Gewähltes Foto" }).getByRole("link", { name: "Foto öffnen" }).click();
    await expect(page).toHaveURL(new RegExp(`/fotos/${anlage.fotos[name] ?? "fehlt"}$`));
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  }

  expect(fehler).toEqual([]);
  expect(fremd).toEqual([]);
});

test("Fotos am selben Ort bleiben bis zur höchsten Zoomstufe ein Bündel", async ({ page }) => {
  test.setTimeout(120_000);
  await anmelden(page, "administration");
  const anlage = await anlegen(page, "Säume am Mühlgraben");
  const rahmen = await karteOeffnen(page, anlage.erhebung);
  const sieben = await zuDenSieben(page, rahmen);
  const karte = rahmen.locator(".karte");

  // Mit dem Mausrad über dem Bündel näher heran, bis die Karte nicht weiter zoomt. Der Zeiger
  // folgt dem Bündel vor jedem Schritt, weil sich ein Versatz von Bruchteilen eines Pixels mit
  // jeder Zoomstufe verdoppelt. Das Bündel bleibt im Ausschnitt und zählt weiter sieben.
  const naeher = rahmen.getByRole("button", { name: "Zoom in" });
  await expect(async () => {
    if (await naeher.isEnabled()) {
      const mitte = await rechteck(sieben);
      await page.mouse.move(mitte.x + mitte.width / 2, mitte.y + mitte.height / 2);
      await page.mouse.wheel(0, -600);
    }
    await expect(naeher).toBeDisabled({ timeout: 500 });
  }).toPass({ timeout: 90_000 });
  await expect(rahmen.locator(".maplibregl-ctrl-scale")).toHaveText(/^\d+\s(m|cm)$/);
  await expect(sieben).toBeVisible();
  await expect(sieben).toHaveText("7");
  await expect(sieben).toHaveAttribute("data-teilbar", "nein");
  await expect.poll(async () => liegtIn(await rechteck(sieben), await rechteck(karte))).toBe(true);
  // Kein Fotopunkt liegt unter dem Bündel, die sieben stehen nur in seiner Zahl.
  await expect.poll(() => ebenenStand(page)).toMatch(/(^| )fotos:0( |$)/);

  // Auch hier öffnet der Klick die Auswahl mit allen sieben Fotos, und sie liegt in der Karte.
  await sieben.click();
  const auswahl = rahmen.getByRole("dialog", { name: "7 Fotos an diesem Ort" });
  await expect(auswahl.getByRole("list").getByRole("button")).toHaveCount(7);
  expect(liegtIn(await rechteck(auswahl), await rechteck(karte))).toBe(true);
  // Ein zweiter Klick auf das Bündel schließt sie wieder.
  await sieben.click();
  await expect(auswahl).toHaveCount(0);
});

test("Ein Bündel neben dem Ausschnitt kommt mit dem Tastaturfokus ins Bild", async ({ page }) => {
  await anmelden(page, "administration");
  const anlage = await anlegen(page, "Säume am Bahndamm");
  const rahmen = await karteOeffnen(page, anlage.erhebung);
  const sieben = await zuDenSieben(page, rahmen);
  const karte = rahmen.locator(".karte");
  const flaeche = await rechteck(karte);
  const vorher = await rechteck(sieben);

  // Die Karte mit der Maus so weit ziehen, dass das Bündel knapp links neben dem Ausschnitt liegt.
  const weg = vorher.x + vorher.width - flaeche.x + 24;
  const start = { x: flaeche.x + flaeche.width - 40, y: flaeche.y + flaeche.height / 2 + 60 };
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.mouse.move(start.x - weg, start.y, { steps: 12 });
  // Kurz halten, damit die Karte nach dem Loslassen nicht weiterläuft.
  await page.waitForTimeout(300);
  await page.mouse.up();
  await expect.poll(async () => ueberschneiden(await rechteck(sieben), flaeche)).toBe(false);

  // Der Fokus der Tastatur erreicht das Bündel trotzdem. Die Karte holt es ganz ins Bild.
  await tabBis(page, ".karten-buendel[data-teilbar='nein']");
  await expect(sieben).toBeFocused();
  await expect.poll(async () => liegtIn(await rechteck(sieben), await rechteck(karte))).toBe(true);

  // Die Eingabetaste öffnet die Auswahl am Bündel, vollständig in der Karte.
  await page.keyboard.press("Enter");
  const auswahl = rahmen.getByRole("dialog", { name: "7 Fotos an diesem Ort" });
  await expect(auswahl.getByRole("list").getByRole("button")).toHaveCount(7);
  await expect.poll(async () => liegtIn(await rechteck(auswahl), await rechteck(karte))).toBe(true);
});

test("Ein Foto mit 6000 m Genauigkeit zeigt Kreis und Hinweis, eines mit 5 m nicht", async ({ page }) => {
  await anmelden(page, "administration");
  const projekt = await schnittstelle<{ id: string }>(page, "POST", "/api/v1/projects", { name: "Säume am Elsterbecken" });
  const fotos: Record<string, { erhebung: string; foto: string }> = {};
  for (const [name, datei, genauigkeit] of [
    ["Grobe Ortung", "feld-1.jpg", 6000],
    ["Genaue Ortung", "feld-2.jpg", 5],
  ] as const) {
    const erhebung = await schnittstelle<{ id: string }>(page, "POST", `/api/v1/projects/${projekt.id}/surveys`, { name, method: "FREE" });
    const foto = await fotoHochladen(page, projekt.id, erhebung.id, join(DATEN, datei), HERKUNFT, { ...ORT, genauigkeit_m: genauigkeit });
    expect(foto).not.toBe("");
    fotos[name] = { erhebung: erhebung.id, foto };
  }

  /* Öffnet die Karte der Erhebung und wählt ihr einziges Foto, das in der Mitte der Karte liegt. */
  const waehlen = async (name: string, datei: string) => {
    await page.goto(`/erhebungen/${fotos[name]?.erhebung ?? ""}`);
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
    const rahmen = page.getByRole("region", { name: "Karte der Erhebung" });
    await rahmen.scrollIntoViewIfNeeded();
    await expect.poll(() => ebenenStand(page)).toMatch(/(^| )fotos:1( |$)/);
    const flaeche = await rechteck(rahmen.locator(".karte canvas"));
    await page.mouse.click(flaeche.x + flaeche.width / 2, flaeche.y + flaeche.height / 2);
    const gewaehlt = page.getByRole("region", { name: "Gewähltes Foto" });
    await expect(gewaehlt.getByRole("heading")).toHaveText(datei);
    return { rahmen, gewaehlt };
  };

  // 6000 m: Der Kreis liegt auf der Karte, die Seitenleiste nennt den Halbmesser.
  const grob = await waehlen("Grobe Ortung", "feld-1.jpg");
  await expect(grob.gewaehlt.getByRole("note")).toContainText("Ort ungenau, etwa ± 6 km");
  await expect(grob.gewaehlt.getByRole("note")).toContainText("Der Kreis auf der Karte zeigt den Umkreis, in dem der Aufnahmeort liegt.");
  await expect.poll(() => ebenenStand(page)).toMatch(KREIS);
  await expect(grob.rahmen.locator(".maplibregl-ctrl-scale")).toHaveText(/km$/);
  await expect(page.locator(".legende").filter({ hasText: "Unsicherheit des Orts" })).toBeVisible();
  await barrierefrei(page);

  // Auf der Seite des Fotos stehen derselbe Hinweis und der Kreis in der kleinen Karte.
  await grob.gewaehlt.getByRole("link", { name: "Foto öffnen" }).click();
  await expect(page).toHaveURL(new RegExp(`/fotos/${fotos["Grobe Ortung"]?.foto ?? "fehlt"}$`));
  const ortGrob = page.locator("section.ergebnis-abschnitt").filter({ has: page.locator("#uebersicht-ort") });
  await ortGrob.scrollIntoViewIfNeeded();
  await expect(ortGrob.getByRole("note")).toContainText("Ort ungenau, etwa ± 6 km");
  await expect(ortGrob.locator(".karte[data-bereit='ja']")).toHaveAttribute("data-ebenen", KREIS);
  await expect(ortGrob.locator(".maplibregl-ctrl-scale")).toHaveText(/km$/);
  await expect(ortGrob).not.toContainText("Genauigkeit");

  // 5 m: kein Kreis, kein Hinweis, der Ausschnitt bleibt nah am Punkt.
  const genau = await waehlen("Genaue Ortung", "feld-2.jpg");
  await expect(genau.gewaehlt.getByRole("note")).toHaveCount(0);
  await expect.poll(() => ebenenStand(page)).toMatch(/(^| )unsicherheit:0( |$)/);
  await expect(genau.rahmen.locator(".maplibregl-ctrl-scale")).toHaveText(/^\d+\sm$/);
  await expect(page.locator(".legende").filter({ hasText: "Unsicherheit des Orts" })).toHaveCount(0);
  await genau.gewaehlt.getByRole("link", { name: "Foto öffnen" }).click();
  const ortGenau = page.locator("section.ergebnis-abschnitt").filter({ has: page.locator("#uebersicht-ort") });
  await ortGenau.scrollIntoViewIfNeeded();
  await expect(ortGenau.locator(".karte[data-bereit='ja']")).toBeVisible();
  await expect(ortGenau.getByRole("note")).toHaveCount(0);
  await expect(ortGenau).toContainText("Genauigkeit 5 m");
  await expect(ortGenau.locator(".karte[data-bereit='ja']")).not.toHaveAttribute("data-ebenen", /unsicherheit/);
});

test("Die Auswahl eines Bündels passt bei 390 × 844 in die Karte", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await anmelden(page, "administration");
  const anlage = await anlegen(page, "Säume am Rosental");
  const rahmen = await karteOeffnen(page, anlage.erhebung);
  const auswahl = await auswahlOeffnen(page, rahmen);
  const karte = await rechteck(rahmen.locator(".karte"));
  const fenster = await rechteck(auswahl);
  expect(liegtIn(fenster, karte)).toBe(true);
  expect(fenster.x).toBeGreaterThanOrEqual(0);
  expect(fenster.x + fenster.width).toBeLessThanOrEqual(390);
  expect(ueberschneiden(fenster, await rechteck(rahmen.getByRole("button", { name: "7 Fotos am selben Ort, Auswahl öffnen" })))).toBe(false);

  // Das gewählte Foto erscheint unter der Karte. Sein Name kommt in den Blick, die Karte mit
  // Bündel und Auswahl bleibt dabei stehen.
  await auswahl.getByRole("list").getByRole("button").nth(2).click();
  const gewaehlt = page.getByRole("region", { name: "Gewähltes Foto" });
  await expect(gewaehlt.getByRole("note")).toContainText("Ort ungenau, etwa ± 6 km");
  await expect(gewaehlt.getByRole("heading")).toBeInViewport({ ratio: 1 });
  await expect(rahmen.getByRole("button", { name: /Fotos/ }).first()).toBeInViewport({ ratio: 1 });
  await expect(auswahl.locator("[aria-current='true']")).toBeInViewport({ ratio: 1 });
  // Vorschaubild und Angaben stehen nebeneinander, der Hinweis darüber in voller Breite.
  const bild = await rechteck(gewaehlt.locator(".vorschaubild"));
  const angaben = await rechteck(gewaehlt.locator(".angaben"));
  const hinweis = await rechteck(gewaehlt.getByRole("note"));
  expect(bild.width).toBeLessThanOrEqual(160);
  expect(angaben.x).toBeGreaterThanOrEqual(bild.x + bild.width);
  expect(hinweis.y + hinweis.height).toBeLessThanOrEqual(bild.y);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  // Die feste Fußleiste verdeckt am unteren Rand, was gerade dort steht. Für die Prüfung der
  // Bedienflächen steht das gewählte Foto oben, damit keine Zeile halb unter der Leiste liegt.
  await gewaehlt.evaluate((element) => element.scrollIntoView({ block: "start" }));
  await barrierefrei(page);
});
