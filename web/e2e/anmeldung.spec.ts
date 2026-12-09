import { expect, test, type Page } from "@playwright/test";

/*
 * Die Anmeldeseite füllt genau das Fenster. Gemessen werden Lage und Größe der Zeichnung, des
 * Erklärtexts und des Anmeldeknopfs in gängigen Fenstergrößen, mit und ohne Hinweisband.
 */
const GROESSEN = [
  { breite: 1280, hoehe: 720 },
  { breite: 1366, hoehe: 768 },
  { breite: 1440, hoehe: 900 },
  { breite: 1920, hoehe: 1080 },
  { breite: 2560, hoehe: 1440 },
  { breite: 390, hoehe: 844 },
];

interface Kasten {
  oben: number;
  unten: number;
  links: number;
  rechts: number;
}

interface Messung {
  fenster: { breite: number; hoehe: number };
  seitenhoehe: number;
  seitenbreite: number;
  band: Kasten | null;
  zeichnung: Kasten | null;
  /* Tatsächlich gezeichnete Fläche des Plans, ohne die Ränder des SVG-Elements. */
  plan: Kasten | null;
  bildspalte: Kasten | null;
  text: Kasten | null;
  knopf: Kasten;
  spalte: Kasten;
  inhalt: Kasten;
}

async function ohneBand(seite: Page): Promise<void> {
  await seite.route("**/api/v1/interface/instance", async (weg) => {
    const antwort = await weg.fetch();
    const daten = (await antwort.json()) as Record<string, unknown>;
    await weg.fulfill({ response: antwort, json: { ...daten, banner_text: null, banner_text_en: null } });
  });
}

async function messen(seite: Page): Promise<Messung> {
  return seite.evaluate(() => {
    const kasten = (e: Element | null) => {
      if (!e) return null;
      const r = e.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) return null;
      return { oben: r.top, unten: r.bottom, links: r.left, rechts: r.right };
    };
    const pflicht = (e: Element | null) => {
      const k = kasten(e);
      if (!k) throw new Error("Element fehlt");
      return k;
    };
    // Die Gruppe ist gedreht, ihr umschließendes Rechteck wäre deshalb zu groß. Gemessen werden
    // die Probeflächen einzeln und Punkte entlang der Umrisslinie in Fensterkoordinaten.
    const plan = () => {
      const svg = document.querySelector<SVGSVGElement>(".anmeldung-raster");
      const umriss = svg?.querySelector<SVGPathElement>("path");
      if (!svg || !umriss || svg.getBoundingClientRect().height === 0) return null;
      const x: number[] = [];
      const y: number[] = [];
      for (const flaeche of svg.querySelectorAll("rect")) {
        const r = flaeche.getBoundingClientRect();
        x.push(r.left, r.right);
        y.push(r.top, r.bottom);
      }
      const matrix = umriss.getScreenCTM();
      if (!matrix) return null;
      const laenge = umriss.getTotalLength();
      for (let i = 0; i <= 600; i += 1) {
        const punkt = umriss.getPointAtLength((laenge * i) / 600).matrixTransform(matrix);
        x.push(punkt.x);
        y.push(punkt.y);
      }
      return { oben: Math.min(...y), unten: Math.max(...y), links: Math.min(...x), rechts: Math.max(...x) };
    };
    const spalte = document.querySelector(".anmeldung-form");
    const marke = pflicht(document.querySelector(".anmeldung-marke"));
    const formular = pflicht(document.querySelector(".anmeldung-form form"));
    const rollend = document.scrollingElement ?? document.documentElement;
    return {
      fenster: { breite: window.innerWidth, hoehe: window.innerHeight },
      seitenhoehe: rollend.scrollHeight,
      seitenbreite: rollend.scrollWidth,
      band: kasten(document.querySelector(".anmeldung-band")),
      zeichnung: kasten(document.querySelector(".anmeldung-raster")),
      plan: plan(),
      bildspalte: kasten(document.querySelector(".anmeldung-bild")),
      text: kasten(document.querySelector(".anmeldung-bild p")),
      knopf: pflicht(document.querySelector(".anmeldung-form button[type=submit]")),
      spalte: pflicht(spalte),
      inhalt: { oben: marke.oben, unten: formular.unten, links: formular.links, rechts: formular.rechts },
    };
  });
}

function liegtImFenster(k: Kasten, m: Messung, name: string): void {
  // Ein halbes Pixel Spielraum für gebrochene Maße bei skalierter Darstellung.
  expect(k.oben, `${name} oben`).toBeGreaterThanOrEqual(-0.5);
  expect(k.links, `${name} links`).toBeGreaterThanOrEqual(-0.5);
  expect(k.unten, `${name} unten`).toBeLessThanOrEqual(m.fenster.hoehe + 0.5);
  expect(k.rechts, `${name} rechts`).toBeLessThanOrEqual(m.fenster.breite + 0.5);
}

function liegtIn(k: Kasten, aussen: Kasten, name: string): void {
  expect(k.oben, `${name} oben`).toBeGreaterThanOrEqual(aussen.oben - 0.5);
  expect(k.links, `${name} links`).toBeGreaterThanOrEqual(aussen.links - 0.5);
  expect(k.unten, `${name} unten`).toBeLessThanOrEqual(aussen.unten + 0.5);
  expect(k.rechts, `${name} rechts`).toBeLessThanOrEqual(aussen.rechts + 0.5);
}

test.describe("Anmeldeseite füllt das Fenster", () => {
  for (const band of [true, false]) {
    for (const { breite, hoehe } of GROESSEN) {
      test(`${breite} × ${hoehe} ${band ? "mit" : "ohne"} Hinweisband`, async ({ page }) => {
        await page.setViewportSize({ width: breite, height: hoehe });
        if (!band) await ohneBand(page);
        await page.goto("/anmelden");
        await expect(page.getByRole("button", { name: "Anmelden" })).toBeVisible();
        if (band) await expect(page.locator(".anmeldung-band")).toBeVisible();
        else await expect(page.locator(".anmeldung-band")).toHaveCount(0);
        await page.evaluate(() => document.fonts.ready);
        const m = await messen(page);

        expect(m.seitenhoehe, "Die Seite rollt nicht senkrecht").toBeLessThanOrEqual(m.fenster.hoehe);
        expect(m.seitenbreite, "Die Seite rollt nicht waagerecht").toBeLessThanOrEqual(m.fenster.breite);
        liegtImFenster(m.knopf, m, "Anmeldeknopf");
        liegtImFenster(m.spalte, m, "Formularspalte");

        if (breite >= 1024) {
          if (!m.zeichnung || !m.plan || !m.text || !m.bildspalte) throw new Error("Zeichnung oder Erklärtext fehlen");
          liegtImFenster(m.zeichnung, m, "Zeichnung");
          liegtImFenster(m.text, m, "Erklärtext");
          // Die Spalte schneidet Überstehendes ab. Der gezeichnete Plan liegt ganz in ihr.
          liegtIn(m.plan, m.bildspalte, "Plan in der Bildspalte");
          liegtIn(m.plan, m.zeichnung, "Plan in der Zeichenfläche");
          expect(m.text.oben, "Der Erklärtext steht unter der Zeichnung").toBeGreaterThanOrEqual(m.zeichnung.unten - 0.5);
          // Die Zeichnung bleibt groß genug, um als Plan erkennbar zu sein.
          expect(m.plan.unten - m.plan.oben, "Höhe des Plans").toBeGreaterThanOrEqual(200);
        } else {
          expect(m.zeichnung, "Unter 1024 px steht das Formular allein").toBeNull();
          expect(m.text, "Unter 1024 px steht das Formular allein").toBeNull();
        }

        // Das Formular sitzt senkrecht in der Mitte seiner Spalte.
        const mitteSpalte = (m.spalte.oben + m.spalte.unten) / 2;
        const mitteInhalt = (m.inhalt.oben + m.inhalt.unten) / 2;
        expect(Math.abs(mitteSpalte - mitteInhalt), "Abstand zur Mitte der Spalte").toBeLessThanOrEqual(1);
        if (m.band) {
          expect(m.band.oben).toBeGreaterThanOrEqual(-0.5);
          expect(m.spalte.oben, "Die Spalte beginnt unter dem Band").toBeGreaterThanOrEqual(m.band.unten - 0.5);
        }
      });
    }
  }

  test("Bei 1280 × 500 bleiben Zeichnung und Erklärtext vollständig sichtbar", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 500 });
    await page.goto("/anmelden");
    await expect(page.getByRole("button", { name: "Anmelden" })).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    const m = await messen(page);
    expect(m.seitenhoehe, "Die Seite rollt nicht").toBeLessThanOrEqual(m.fenster.hoehe);
    if (!m.zeichnung || !m.plan || !m.text || !m.bildspalte) throw new Error("Zeichnung oder Erklärtext fehlen");
    liegtImFenster(m.zeichnung, m, "Zeichnung");
    liegtImFenster(m.text, m, "Erklärtext");
    liegtIn(m.plan, m.bildspalte, "Plan in der Bildspalte");
    expect(m.plan.unten - m.plan.oben, "Höhe des Plans").toBeGreaterThanOrEqual(200);
    liegtImFenster(m.knopf, m, "Anmeldeknopf");
  });

  // In sehr niedrigen Fenstern steht das Formular allein, und nur seine Spalte rollt.
  for (const { breite, hoehe } of [
    { breite: 1280, hoehe: 400 },
    { breite: 1024, hoehe: 360 },
    { breite: 390, hoehe: 340 },
  ]) {
    test(`Bei ${breite} × ${hoehe} rollt nur die Formularspalte`, async ({ page }) => {
      await page.setViewportSize({ width: breite, height: hoehe });
      await page.goto("/anmelden");
      const knopf = page.getByRole("button", { name: "Anmelden" });
      await expect(knopf).toBeAttached();
      await page.evaluate(() => document.fonts.ready);
      const vorher = await messen(page);
      expect(vorher.seitenhoehe, "Die Seite rollt nicht").toBeLessThanOrEqual(vorher.fenster.hoehe);
      expect(vorher.zeichnung, "Das Formular steht allein").toBeNull();
      const spalte = page.locator(".anmeldung-form");
      const [rollhoehe, sichthoehe] = await spalte.evaluate((e) => [e.scrollHeight, e.clientHeight]);
      expect(rollhoehe, "Die Formularspalte rollt").toBeGreaterThan(sichthoehe);
      // Der Anfang des Inhalts ist erreichbar und liegt nicht über dem oberen Rand der Spalte.
      expect(vorher.inhalt.oben).toBeGreaterThanOrEqual(vorher.spalte.oben - 0.5);
      await knopf.scrollIntoViewIfNeeded();
      const nachher = await messen(page);
      liegtImFenster(nachher.knopf, nachher, "Anmeldeknopf nach dem Rollen");
      expect(await page.evaluate(() => window.scrollY), "Die Seite selbst ist nicht gerollt").toBe(0);
    });
  }
});
