import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { anmelden, barrierefrei, fotoHochladen, fremdeAnfragen, konsolenfehler, schnittstelle } from "./hilfen";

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

  // Ohne georeferenziertes Luftbild sagt die Ebene das und lässt sich nicht schalten.
  await expect(page.getByText("Keine georeferenzierten Luftbilder")).toBeVisible();
  await expect(page.getByRole("button", { name: "Luftbilder zeigen" })).toBeDisabled();
  await expect.poll(() => ebenenStand(page)).toMatch(/luftbilder:0/);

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

test("Ein georeferenziertes Luftbild liegt mit Umriss und Vorschau als zuschaltbare Ebene auf der Karte", async ({ page, baseURL }) => {
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  const fehler = konsolenfehler(page);
  await anmelden(page, "administration");
  const projekt = await schnittstelle<{ id: string }>(page, "POST", "/api/v1/projects", { name: "Befliegung Auwald" });
  const erhebung = await schnittstelle<{ id: string }>(page, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Befliegung im Juni",
    method: "FREE",
  });
  const herkunft = { lizenz: "CC0-1.0", urheber: "Erfassungsteam Feldrand" };
  const foto = await fotoHochladen(page, projekt.id, erhebung.id, join(DATEN, "hauptweg-luftbild.tif"), herkunft);
  expect(foto).not.toBe("");

  // Die Schnittstelle nennt den Umriss mit den Ecken in der Reihenfolge des Bildes.
  const daten = await schnittstelle<{ aerials: { features: { id: string; geometry: { coordinates: [number, number][][] } }[] } }>(
    page,
    "GET",
    `/api/v1/surveys/${erhebung.id}/map`,
  );
  expect(daten.aerials.features.map((f) => f.id)).toEqual([foto]);
  const ring = daten.aerials.features[0]?.geometry.coordinates[0] ?? [];
  expect(ring).toHaveLength(5);
  type Ecke = [number, number];
  const [obenLinks, obenRechts, untenRechts, untenLinks] = ring as [Ecke, Ecke, Ecke, Ecke, Ecke];
  expect(obenLinks[0]).toBeLessThan(obenRechts[0]);
  expect(untenLinks[0]).toBeLessThan(untenRechts[0]);
  expect(obenLinks[1]).toBeGreaterThan(untenLinks[1]);
  expect(obenRechts[1]).toBeGreaterThan(untenRechts[1]);

  const vorschau: { groesse: string; status: number }[] = [];
  page.on("response", (antwort) => {
    const treffer = new RegExp(`/api/v1/photos/${foto}/image/(klein|mittel)$`).exec(new URL(antwort.url()).pathname);
    if (treffer?.[1] && antwort.request().resourceType() === "fetch") vorschau.push({ groesse: treffer[1], status: antwort.status() });
  });
  await page.goto(`/erhebungen/${erhebung.id}`);
  await expect(page.getByRole("heading", { level: 1, name: "Befliegung im Juni" })).toBeVisible();
  const rahmen = page.getByRole("region", { name: "Karte der Erhebung" });
  await rahmen.scrollIntoViewIfNeeded();

  // Umriss und Vorschau liegen auf der Karte, die Vorschau lädt die Karte selbst nach.
  await expect.poll(() => ebenenStand(page)).toMatch(/luftbilder:1 /);
  await expect.poll(() => ebenenStand(page)).toMatch(/luftbild-umrisse:[1-9]/);
  expect(vorschau.length).toBeGreaterThan(0);
  expect(vorschau.every((v) => v.status === 200)).toBe(true);
  const schalter = page.getByRole("button", { name: "Luftbilder zeigen" });
  await expect(schalter).toBeEnabled();
  await expect(schalter).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("Keine georeferenzierten Luftbilder")).toHaveCount(0);
  await expect(page.locator(".legende").filter({ hasText: "Luftbilder" })).toBeVisible();

  // Das Bild füllt die Mitte der Karte. Ohne die Ebene bleibt dort die Grundkarte.
  const flaeche = rahmen.locator(".karte canvas");
  const box = await flaeche.boundingBox();
  if (!box) throw new Error("Karte ohne Fläche");
  // Ein Feld links über dem Fotopunkt, das bei dieser Zoomstufe ganz im Bild liegt.
  const mitte = { x: box.x + box.width / 2 - 50, y: box.y + box.height / 2 - 45, width: 30, height: 30 };
  const mitBild = await page.screenshot({ clip: mitte });

  // Die Ebene lässt sich mit der Tastatur ausschalten. Dann verschwinden Bild und Umriss.
  await schalter.focus();
  await page.keyboard.press("Enter");
  await expect(schalter).toHaveAttribute("aria-pressed", "false");
  await expect.poll(() => ebenenStand(page)).not.toMatch(/luftbild/);
  const ohneBild = await page.screenshot({ clip: mitte });
  expect(mitBild.equals(ohneBild)).toBe(false);
  await expect(page.locator(".legende").filter({ hasText: "Luftbilder" })).toHaveCount(0);

  // Wieder eingeschaltet gilt die Deckkraft des Reglers.
  await page.keyboard.press("Enter");
  await expect.poll(() => ebenenStand(page)).toMatch(/luftbilder:1 /);
  const regler = page.getByRole("slider", { name: "Deckkraft Luftbilder" });
  await expect(regler).toHaveValue("100");
  await regler.focus();
  await page.keyboard.press("Home");
  await expect(regler).toHaveValue("0");
  await expect.poll(async () => (await page.screenshot({ clip: mitte })).equals(mitBild)).toBe(false);
  await page.keyboard.press("End");
  await expect(regler).toHaveValue("100");

  // Herangezoomt tauscht die Karte die kleine gegen die mittlere Vorschau.
  for (let schritt = 0; schritt < 4; schritt += 1) {
    await rahmen.locator(".maplibregl-ctrl-zoom-in").click();
  }
  await expect.poll(() => vorschau.some((v) => v.groesse === "mittel")).toBe(true);
  await expect.poll(() => ebenenStand(page)).toMatch(/luftbilder:1 /);
  await barrierefrei(page);
  expect(fehler).toEqual([]);
  expect(fremd).toEqual([]);
});

test("Die Karte behält den gewählten Ausschnitt, während die Erhebung ihre Angaben neu lädt", async ({ page }) => {
  await anmelden(page, "administration");
  const projekt = await schnittstelle<{ id: string }>(page, "POST", "/api/v1/projects", { name: "Säume am Kanal" });
  const erhebung = await schnittstelle<{ id: string }>(page, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Säume im Juli",
    method: "FREE",
  });
  const herkunft = { lizenz: "CC0-1.0", urheber: "Erfassungsteam Feldrand" };
  for (const [datei, ort] of [
    ["fall-1.jpg", { lat: 51.25, lon: 12.35, genauigkeit_m: 5 }],
    ["fall-2.jpg", { lat: 51.262, lon: 12.371, genauigkeit_m: 5 }],
  ] as const) {
    expect(await fotoHochladen(page, projekt.id, erhebung.id, join(DATEN, datei), herkunft, ort)).not.toBe("");
  }

  // Solange ein Foto in Auswertung ist, fragt die Seite die Karte alle fünf Sekunden neu ab. Der
  // Test hält das erste Foto in diesem Zustand und lässt jede Antwort anders aussehen als die
  // vorige, wie bei einer laufenden Auswertung.
  let antworten = 0;
  await page.route(`**/api/v1/surveys/${erhebung.id}/map`, async (route) => {
    const antwort = await route.fetch();
    const daten = (await antwort.json()) as { photos: { features: { properties: { status: string } }[] } };
    antworten += 1;
    const erstes = daten.photos.features[0];
    if (erstes) erstes.properties.status = antworten % 2 ? "PROCESSING" : "UPLOADED";
    await route.fulfill({ response: antwort, json: daten });
  });

  await page.goto(`/erhebungen/${erhebung.id}`);
  const rahmen = page.getByRole("region", { name: "Karte der Erhebung" });
  await rahmen.scrollIntoViewIfNeeded();
  await expect(rahmen.locator(".karte[data-bereit='ja']")).toBeVisible();
  const massstab = rahmen.locator(".maplibregl-ctrl-scale");
  const uebersicht = await massstab.innerText();

  // Dreimal näher heran. Der Maßstab wird kleiner und bleibt dann stehen.
  const naeher = rahmen.getByRole("button", { name: "Zoom in" });
  let vorher = uebersicht;
  for (let schritt = 0; schritt < 3; schritt += 1) {
    await naeher.click();
    await expect(massstab).not.toHaveText(vorher);
    vorher = await massstab.innerText();
  }
  // Die Bewegung der Karte läuft aus, bevor der Test den Maßstab festhält.
  await page.waitForTimeout(800);
  const gewaehlt = await massstab.innerText();
  expect(gewaehlt).not.toBe(uebersicht);

  // Zwei weitere Abfragen mit geänderten Angaben treffen ein. Der Ausschnitt bleibt.
  const stand = antworten;
  await expect.poll(() => antworten, { timeout: 20_000 }).toBeGreaterThanOrEqual(stand + 2);
  await page.waitForTimeout(500);
  await expect(massstab).toHaveText(gewaehlt);
});
