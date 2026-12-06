import { expect, test, type Locator, type Page } from "@playwright/test";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fotoHochladen, schnittstelle, type Herkunft } from "../e2e/hilfen";
import { ZUGANG } from "../playwright.screenshots.config";

/*
 * Nimmt die Zustände für Dokumentation und Durchsicht der Oberfläche auf. Die Daten legt der Lauf selbst
 * über die Schnittstelle an und findet sie bei einem zweiten Lauf gegen dieselbe Instanz wieder.
 */

const DATEN = join(import.meta.dirname, "..", "e2e", "daten");
// Echte Fotos mit offener Lizenz, erzeugt mit tools/testdaten/bildschirmfotos.py
const FOTOS = join(import.meta.dirname, "fotos");
const QUELLEN = new Map(
  (JSON.parse(readFileSync(join(FOTOS, "quellen.json"), "utf-8")) as { datei: string; lizenz: string; urheber: string }[]).map((q) => [
    q.datei,
    { lizenz: q.lizenz, urheber: q.urheber } satisfies Herkunft,
  ]),
);
const ZIEL = process.env.BILDER_ZIEL ?? join(import.meta.dirname, "..", "..", "docs", "bilder");
const PROJEKT = "Blühstreifen am Feldrand";
const HOEHE: Record<number, number> = { 1440: 900, 1280: 800, 390: 844 };
const ARBEITSPLATZ = [1440, 1280];
const AUCH_MOBIL = [1440, 1280, 390];
// Das Beispiel liegt in offener Ackerlandschaft, um VERSATZ gegenüber den End-to-End-Daten verschoben,
// wie die Orte der Fotos in tools/testdaten/bildschirmfotos.py.
const VERSATZ: [number, number] = [0.7009, -0.931];
// Draufsichten je in einer eigenen Probefläche, dazu zwei Fotos vom Rand
const DRAUFSICHTEN: [string, number, number][] = [
  ["fall-1.jpg", 51.3408 + VERSATZ[0], 12.3712 + VERSATZ[1]],
  ["fall-2.jpg", 51.341 + VERSATZ[0], 12.3716 + VERSATZ[1]],
  ["fall-3.jpg", 51.3415 + VERSATZ[0], 12.3704 + VERSATZ[1]],
];
const RAND = ["wiese-1.jpg", "wiese-2.jpg"];

interface Kennung {
  id: string;
  name?: string;
}

interface Foto {
  id: string;
  status: string;
  capture_kind: string | null;
  file_name: string;
}

interface Lauf {
  id: string;
  status: string;
  workflow: string;
}

function flaeche(code: string, breite: number, laenge: number) {
  const dy = 0.000018;
  const dx = 0.000029;
  const ring = [
    [laenge - dx, breite - dy],
    [laenge + dx, breite - dy],
    [laenge + dx, breite + dy],
    [laenge - dx, breite + dy],
    [laenge - dx, breite - dy],
  ];
  return { type: "Feature", properties: { code }, geometry: { type: "Polygon", coordinates: [ring] } };
}

async function anmelden(seite: Page): Promise<void> {
  await seite.goto("/anmelden");
  await seite.getByLabel("E-Mail").fill(ZUGANG.email);
  await seite.getByLabel("Passwort").fill(ZUGANG.passwort);
  await seite.getByRole("button", { name: /Anmelden|Sign in/ }).click();
  await expect(seite.getByRole("navigation", { name: /Hauptnavigation|Main navigation/ })).toBeVisible();
}

async function fotosDerErhebung(seite: Page, projekt: string, erhebung: string): Promise<Foto[]> {
  return schnittstelle<Foto[]>(seite, "GET", `/api/v1/projects/${projekt}/photos?survey_id=${erhebung}&limit=50`);
}

async function alleAusgewertet(seite: Page, projekt: string, erhebung: string, anzahl: number): Promise<Foto[]> {
  let fotos: Foto[] = [];
  await expect
    .poll(
      async () => {
        fotos = await fotosDerErhebung(seite, projekt, erhebung);
        return fotos.length >= anzahl && fotos.every((f) => f.status === "ANALYSED" || f.status === "FAILED");
      },
      { timeout: 600_000, intervals: [3000] },
    )
    .toBe(true);
  return fotos;
}

/* Legt Projekt, Erhebung, Probeflächen, Fotos, Zählungen und benannte Cluster an, falls sie fehlen. */
async function vorbereiten(seite: Page): Promise<{ projekt: string; erhebung: string; fotos: Foto[] }> {
  const vorhanden = (await schnittstelle<Kennung[]>(seite, "GET", "/api/v1/projects")).find((p) => p.name === PROJEKT);
  if (vorhanden) {
    const [erhebung] = await schnittstelle<Kennung[]>(seite, "GET", `/api/v1/projects/${vorhanden.id}/surveys`);
    if (erhebung) {
      const fotos = await alleAusgewertet(seite, vorhanden.id, erhebung.id, DRAUFSICHTEN.length + RAND.length);
      return { projekt: vorhanden.id, erhebung: erhebung.id, fotos };
    }
  }
  const vorlage = JSON.parse(readFileSync(join(DATEN, "gebiet.geojson"), "utf-8")) as { geometry: { type: string; coordinates: number[][][] } };
  const gebiet = {
    geometry: {
      ...vorlage.geometry,
      coordinates: vorlage.geometry.coordinates.map((ring) => ring.map(([laenge = 0, breite = 0]) => [laenge + VERSATZ[1], breite + VERSATZ[0]])),
    },
  };
  const projekt = vorhanden ?? (await schnittstelle<Kennung>(seite, "POST", "/api/v1/projects", {
      name: PROJEKT,
      description: "Blühaspekt und Bestäuber auf einem Blühstreifen am Rand einer Ackerfläche.",
      default_license: "CC-BY-4.0",
    }));
  const erhebung = await schnittstelle<Kennung>(seite, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Blühaspekt Juli",
    area: gebiet.geometry,
    method: "QUADRAT",
    sampling_design: "SYSTEMATIC",
    total_area_m2: 74000,
  });
  await schnittstelle(seite, "POST", `/api/v1/surveys/${erhebung.id}/plots`, {
    type: "FeatureCollection",
    features: DRAUFSICHTEN.map(([, breite, laenge], i) => flaeche(`Q${i + 1}`, breite, laenge)),
  });
  for (const datei of [...DRAUFSICHTEN.map(([d]) => d), ...RAND]) {
    await fotoHochladen(seite, projekt.id, erhebung.id, join(FOTOS, datei), QUELLEN.get(datei));
  }
  const namen = new Set(DRAUFSICHTEN.map(([d]) => d));
  let fotos = await alleAusgewertet(seite, projekt.id, erhebung.id, namen.size + RAND.length);
  const draufsichten = fotos.filter((f) => namen.has(f.file_name));
  for (const foto of draufsichten) {
    if (foto.capture_kind !== "TOPDOWN") {
      await schnittstelle(seite, "PUT", `/api/v1/photos/${foto.id}/capture-kind`, { capture_kind: "TOPDOWN", comment: "Draufsicht" });
    }
  }
  await alleAusgewertet(seite, projekt.id, erhebung.id, fotos.length);
  for (const foto of draufsichten) {
    await schnittstelle(seite, "POST", `/api/v1/photos/${foto.id}/counts`, {});
    await schnittstelle(seite, "POST", `/api/v1/photos/${foto.id}/species`, {});
  }
  fotos = await alleAusgewertet(seite, projekt.id, erhebung.id, fotos.length);
  /* Auf den Draufsichten einer Wiese nehmen Gräser die größte Fläche ein, Blüten die kleinste.
     Die Namen folgen deshalb der Fläche der Cluster, kleine Restcluster erhalten Streu und Boden. */
  const nachFlaeche = ["graeser", "kraeuter", "kraeuter_bluehend", "streu", "offener_boden", "moos"];
  for (const foto of draufsichten) {
    const ergebnisse = await schnittstelle<{ id: string; clusters: { index: number; area_fraction: number }[] }[]>(seite, "GET", `/api/v1/photos/${foto.id}/structure`);
    for (const ergebnis of ergebnisse) {
      const geordnet = [...ergebnis.clusters].sort((a, b) => b.area_fraction - a.area_fraction);
      for (const [j, cluster] of geordnet.entries()) {
        const klasse = j < 2 ? nachFlaeche[j] : j === geordnet.length - 1 ? "kraeuter_bluehend" : nachFlaeche[j + 1];
        await schnittstelle(seite, "PUT", `/api/v1/structure/${ergebnis.id}/clusters/${cluster.index}`, { cover_class: klasse });
      }
    }
  }
  return { projekt: projekt.id, erhebung: erhebung.id, fotos };
}

/* Ein Validierungslauf der Artbestimmung gegen den Simulator, falls noch keiner fertig ist. */
async function validierungslauf(seite: Page): Promise<string> {
  const fertig = (await schnittstelle<Lauf[]>(seite, "GET", "/api/v1/quality/runs?workflow=artbestimmung&status=SUCCEEDED"))[0];
  if (fertig) return fertig.id;
  const saetze = await schnittstelle<{ id: string; slug: string }[]>(seite, "GET", "/api/v1/quality/datasets");
  const satz = saetze.find((d) => d.slug === "beispiel-arten") ?? saetze[0];
  if (!satz) throw new Error("Kein Prüfsatz geladen");
  const lauf = await schnittstelle<Lauf>(seite, "POST", "/api/v1/quality/runs", {
    dataset_id: satz.id,
    workflow: "artbestimmung",
    config: "standard",
    simulator: true,
  });
  await expect
    .poll(async () => (await schnittstelle<Lauf>(seite, "GET", `/api/v1/quality/runs/${lauf.id}`)).status, { timeout: 600_000, intervals: [3000] })
    .toBe("SUCCEEDED");
  return lauf.id;
}

/*
 * Nach LAC liegen die kalibrierten Wahrscheinlichkeiten des Simulators fast alle über der Schwelle
 * der Prüfliste von 0,6, die Liste bliebe leer. Für die Aufnahmen gilt deshalb 0,95, gesetzt vor
 * dem Hochladen der Fotos, damit Prüfliste und Begutachtung echte Fälle zeigen. Nur im eigenen
 * Entwicklungsbetrieb, eine Instanz unter FELDBLICK_URL behält ihre Einstellungen.
 */
async function pruefschwelle(seite: Page): Promise<void> {
  if (process.env.FELDBLICK_URL) return;
  await schnittstelle(seite, "PATCH", "/api/v1/admin/settings", { review: { min_probability: 0.95 } });
}

/*
 * Übernimmt den Lauf über die Oberfläche als Kalibrierung, wie es eine Administratorin nach
 * Durchsicht des Berichts tut. Danach tragen die Vorhersagemengen der Fotos die Zusicherung.
 */
async function kalibrierungUebernehmen(seite: Page, laufId: string): Promise<void> {
  await seite.goto(`/qualitaet/laeufe/${laufId}`);
  const aktiv = seite.getByText(/Kalibrierung aus diesem Lauf aktiv/);
  const knopf = seite.getByRole("button", { name: "Als Kalibrierung übernehmen" });
  await expect(aktiv.or(knopf)).toBeVisible({ timeout: 60_000 });
  if (await aktiv.isVisible()) return;
  await knopf.click();
  const dialog = seite.getByRole("dialog");
  await dialog.getByLabel("Grund").fill("Bericht durchgesehen, Abdeckung im Zielbereich.");
  await dialog.getByRole("button", { name: "Als Kalibrierung übernehmen" }).click();
  await expect(aktiv).toBeVisible();
}

/* Wartet, bis Skelette verschwunden sind und Bilder und Diagramme stehen. */
async function ruhig(seite: Page): Promise<void> {
  // Steckbriefe und Beschreibungen laufen als Aufträge im App-Worker und brauchen etwas länger.
  // Die Komponentenübersicht zeigt Skelette als Beispiel.
  if (!new URL(seite.url()).pathname.startsWith("/gestaltung")) {
    await expect(seite.locator(".skelett")).toHaveCount(0, { timeout: 120_000 });
  }
  // Karten zeigen beim Laden der Kacheln einen Hinweis. Das Bild entsteht erst danach.
  await expect(seite.locator('.karte-zustand[data-zustand="laedt"]')).toHaveCount(0, { timeout: 30_000 });
  await seite.evaluate(async () => {
    await document.fonts.ready;
    const bilder = [...document.images].filter((b) => b.loading !== "lazy" || b.getBoundingClientRect().top < window.innerHeight);
    await Promise.all(bilder.map((b) => (b.complete ? Promise.resolve() : new Promise((fertig) => b.addEventListener("load", fertig, { once: true })))));
  });
  await seite.waitForTimeout(700);
}

async function aufnehmen(seite: Page, name: string, breiten: number[], einrichten?: () => Promise<void>): Promise<void> {
  for (const breite of breiten) {
    await seite.setViewportSize({ width: breite, height: HOEHE[breite] ?? 900 });
    if (einrichten) await einrichten();
    // Telefone blenden Rollbalken über dem Inhalt ein, also auch hier keine festen Balken.
    await seite.evaluate((telefon) => document.documentElement.toggleAttribute("data-telefonbild", telefon), breite < 720);
    await ruhig(seite);
    // In keiner Breite ab 390 Pixeln darf etwas seitlich über den Rand ragen.
    const ueber = await seite.evaluate(() => {
      const breit = document.documentElement.clientWidth;
      // Inhalt einer seitlich rollbaren Leiste zählt nicht, er bleibt in ihr.
      const inRollbereich = (e: Element) => {
        for (let a = e.parentElement; a && a !== document.body; a = a.parentElement) {
          if (getComputedStyle(a).overflowX !== "visible") return true;
        }
        return false;
      };
      const ragen = [...document.querySelectorAll("body *")]
        .filter((e) => e.getBoundingClientRect().right > breit + 1 && !inRollbereich(e))
        .slice(0, 3)
        .map((e) => `${e.tagName.toLowerCase()}.${String(e.getAttribute("class") ?? "")}`);
      if (document.documentElement.scrollWidth <= breit) return ragen;
      // Ist keine Ursache sichtbar, etwa bei Pseudoelementen, blendet die Suche jedes Element
      // einzeln aus und nennt die innersten, deren Ausblenden die Seite schmaler macht.
      const weite = document.documentElement.scrollWidth;
      const treffer: Element[] = [];
      for (const e of document.querySelectorAll("body *")) {
        const stil = (e as HTMLElement).style;
        if (!stil) continue;
        const vorher = stil.display;
        stil.display = "none";
        if (document.documentElement.scrollWidth < weite) treffer.push(e);
        stil.display = vorher;
      }
      const pfad = treffer
        .filter((e) => !treffer.some((f) => f !== e && e.contains(f)))
        .slice(0, 3)
        .map((e) => {
          const kette: string[] = [];
          for (let a: Element | null = e; a && a !== document.body && kette.length < 4; a = a.parentElement) {
            kette.unshift(`${a.tagName.toLowerCase()}.${String(a.getAttribute("class") ?? "")}`);
          }
          return `${kette.join(" > ")} ${getComputedStyle(e).position}`;
        });
      const koerper = `body ${Math.round(document.body.getBoundingClientRect().width)} ${document.body.scrollWidth} x ${window.scrollX}`;
      return [`html ${weite} statt ${breit}`, koerper, ...ragen, ...pfad];
    });
    expect(ueber, `${name} bei ${breite} Pixeln`).toEqual([]);
    await seite.screenshot({ path: join(ZIEL, `${name}-${breite}.png`), animations: "disabled", caret: "hide" });
  }
}

/* Rollt so, dass das Element knapp unter der festen Kopfzeile beginnt. */
async function nachOben(seite: Page, element: Locator, abstand = 24): Promise<void> {
  await element.evaluate((e, luft) => {
    const kopf = document.querySelector("header.kopf")?.getBoundingClientRect().bottom ?? 0;
    window.scrollTo({ top: window.scrollY + e.getBoundingClientRect().top - kopf - luft, behavior: "instant" });
  }, abstand);
}

async function sprache(seite: Page, kuerzel: "DE" | "EN"): Promise<void> {
  await seite.getByRole("group", { name: /Sprache|Language/ }).getByRole("button", { name: kuerzel }).click();
  await seite.waitForTimeout(400);
}

test("Bildschirmfotos aller Kernzustände", async ({ page }) => {
  mkdirSync(ZIEL, { recursive: true });
  await page.addInitScript(() => {
    const stil = document.createElement("style");
    stil.textContent = "html[data-telefonbild], html[data-telefonbild] * { scrollbar-width: none; }";
    document.addEventListener("DOMContentLoaded", () => document.head.append(stil));
  });
  await anmelden(page);
  await pruefschwelle(page);
  await sprache(page, "DE");
  const laufId = await validierungslauf(page);
  await kalibrierungUebernehmen(page, laufId);
  const { projekt, erhebung, fotos } = await vorbereiten(page);
  const draufsicht = fotos.find((f) => f.capture_kind === "TOPDOWN") ?? fotos[0];
  const rand = fotos.find((f) => f.capture_kind !== "TOPDOWN") ?? fotos[0];
  if (!draufsicht || !rand) throw new Error("Keine Fotos");

  // Projekte und Erhebung mit Karte und Kontextebenen
  await page.goto("/projekte");
  await aufnehmen(page, "projekte", ARBEITSPLATZ);

  await page.goto(`/erhebungen/${erhebung}`);
  await expect(page.getByRole("region", { name: "Karte der Erhebung" })).toBeVisible();
  await aufnehmen(page, "erhebung-karte", ARBEITSPLATZ, async () => {
    await nachOben(page, page.getByRole("tablist").first());
    const knopf = page.getByRole("button", { name: "Landbedeckung zeigen" });
    if (await knopf.isVisible()) await knopf.click();
    await page.waitForTimeout(1500);
  });

  // Upload mit Fortschritt. Eine gedrosselte Verbindung hält die Übertragung im Bild.
  await page.goto(`/erhebungen/${erhebung}`);
  const netz = await page.context().newCDPSession(page);
  await netz.send("Network.enable");
  await netz.send("Network.emulateNetworkConditions", { offline: false, latency: 40, downloadThroughput: -1, uploadThroughput: 24 * 1024 });
  await aufnehmen(page, "upload", AUCH_MOBIL, async () => {
    await page.reload();
    const bereich = page.locator(".upload");
    if (!(await bereich.isVisible())) await page.getByRole("button", { name: "Fotos hochladen" }).click();
    await bereich.getByLabel("Urheberin oder Urheber").fill("Erfassungsteam Feldrand");
    await bereich.locator("input[type=file]").setInputFiles(RAND.map((d) => join(FOTOS, d)));
    await nachOben(page, bereich);
    await page.waitForTimeout(2500);
  });
  await netz.send("Network.emulateNetworkConditions", { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
  await netz.detach();

  // Foto mit Arten und Vorhersagemenge, Strukturkarte im Vergleich, Zählung, Kontext
  await page.goto(`/fotos/${rand.id}`);
  await expect(page.locator(".bildbetrachter[data-bereit]")).toBeVisible();
  await aufnehmen(page, "foto-arten", AUCH_MOBIL, async () => {
    await page.getByRole("tab", { name: "Arten" }).click();
    // Auf dem Telefon zeigt der Seitenanfang Titel, besten Kandidaten und Foto.
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  });
  await aufnehmen(page, "foto-vorwissen", [1440], async () => {
    await page.getByRole("tab", { name: "Arten" }).click();
    // Die Seite rollt bis zum Vorwissen, die Reiterleiste bleibt darüber stehen.
    await nachOben(page, page.locator("#arten-vorwissen"), 96);
    await page.waitForTimeout(1500);
  });
  // Minikarte mit den Fundmeldungen der wahrscheinlichsten Arten
  await aufnehmen(page, "foto-fundmeldungen", [1440], async () => {
    await page.getByRole("tab", { name: "Arten" }).click();
    await nachOben(page, page.locator(".foto-rechts .abfragegebiet"), 120);
    await page.waitForTimeout(1500);
  });
  // Dasselbe Foto ohne Vorwissen mit den kalibrierten Werten des übernommenen Laufs
  await aufnehmen(page, "foto-arten-ohne-vorwissen", [1440], async () => {
    await page.getByRole("tab", { name: "Arten" }).click();
    const schalter = page.getByLabel("Liste ohne Vorwissen zeigen");
    if (!(await schalter.isChecked())) await schalter.check();
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`/fotos/${draufsicht.id}`);
  await expect(page.locator(".bildbetrachter[data-bereit]")).toBeVisible();
  await aufnehmen(page, "foto-struktur", ARBEITSPLATZ, async () => {
    await page.getByRole("tab", { name: "Struktur" }).click();
    const flaeche = page.locator(".openseadragon-canvas");
    await flaeche.focus();
    if ((await page.locator(".bild-trenner").count()) === 0) await page.keyboard.press("v");
    await expect(page.locator(".bild-trenner")).toBeVisible();
  });
  await page.keyboard.press("v");
  await aufnehmen(page, "foto-zaehlung", ARBEITSPLATZ, async () => {
    await page.getByRole("tab", { name: "Zählung" }).click();
  });
  await aufnehmen(page, "foto-kontext", ARBEITSPLATZ, async () => {
    await page.getByRole("tab", { name: "Kontext" }).click();
  });

  // Prüfliste und Begutachtung mit Markierungen
  await page.goto(`/begutachtung?projekt=${projekt}`);
  await aufnehmen(page, "pruefliste", AUCH_MOBIL);
  await page.setViewportSize({ width: 1440, height: 900 });
  const fall = page.locator("a[href^='/begutachtung/']").first();
  if (await fall.count()) {
    await fall.click();
    await expect(page).toHaveURL(/\/begutachtung\/[^/]+\/[^/]+\/[^/]+/);
    await aufnehmen(page, "begutachtung", ARBEITSPLATZ);
  }

  // Auswertung mit Beschreibung und Ordination
  await page.goto(`/erhebungen/${erhebung}/auswertung`);
  await expect(page.getByRole("heading", { level: 1, name: "Auswertung" })).toBeVisible();
  const erzeugen = page.getByRole("button", { name: "Beschreibung erzeugen" });
  // Erst wenn der Abschnitt geladen ist, steht fest, ob es schon eine Beschreibung gibt.
  await expect(erzeugen.or(page.locator("button.belegmarke").first())).toBeVisible({ timeout: 60_000 });
  if (await erzeugen.isVisible()) {
    await erzeugen.click();
    await expect(page.locator("button.belegmarke").first()).toBeVisible({ timeout: 120_000 });
  }
  await aufnehmen(page, "auswertung-beschreibung", ARBEITSPLATZ, async () => {
    await nachOben(page, page.locator(".beschreibung-kopf").first());
  });
  await aufnehmen(page, "auswertung-ordination", ARBEITSPLATZ, async () => {
    await nachOben(page, page.getByRole("img", { name: "Ordination" }), 120);
  });

  // Validierungslauf mit Zuverlässigkeitsdiagramm und Reifegrad
  await page.goto(`/qualitaet/laeufe/${laufId}`);
  await aufnehmen(page, "lauf", ARBEITSPLATZ, async () => {
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  });
  await aufnehmen(page, "lauf-diagramme", ARBEITSPLATZ, async () => {
    await nachOben(page, page.getByRole("region", { name: "Kalibrierung und Vorhersagemengen" }));
  });
  await page.goto("/qualitaet/reifegrad");
  await aufnehmen(page, "reifegrad", ARBEITSPLATZ);
  await page.goto("/qualitaet/fehler");
  await expect(page.locator(".fehleranalyse .fehlergalerie > li").first()).toBeVisible({ timeout: 60_000 });
  await aufnehmen(page, "fehleranalyse", [1440]);
  await page.goto("/qualitaet/beobachtung");
  await expect(page.getByRole("heading", { name: "Nachtests auf dem Begutachtungs-Prüfsatz" })).toBeVisible();
  await aufnehmen(page, "beobachtung", [1440]);
  await page.goto("/betrieb/system");
  await expect(page.getByRole("heading", { name: "Überwachung" })).toBeVisible();
  await aufnehmen(page, "betrieb-system", [1440], async () => {
    await nachOben(page, page.getByRole("heading", { name: "Überwachung" }));
  });

  // Betrieb mit startender GPU und Kosten
  await page.goto("/betrieb/gpu");
  const zustand = page.getByRole("region", { name: "Zustand" });
  const starten = zustand.getByRole("button", { name: "GPU starten" });
  const stoppen = zustand.getByRole("button", { name: "GPU stoppen" });
  if (await stoppen.isEnabled().catch(() => false)) {
    await stoppen.click();
    await expect(zustand.locator(".gpu-zustand-wort")).toHaveText("Aus", { timeout: 60_000 });
  }
  if (await starten.isEnabled().catch(() => false)) await starten.click();
  await aufnehmen(page, "betrieb-gpu", ARBEITSPLATZ);
  await aufnehmen(page, "betrieb-kosten", ARBEITSPLATZ, async () => {
    await nachOben(page, page.getByRole("heading", { name: /Kosten/ }).first());
  });

  // Entwicklerseite und Komponentenübersicht
  await page.goto("/entwickler");
  await aufnehmen(page, "entwickler", ARBEITSPLATZ);
  await page.goto("/gestaltung");
  await aufnehmen(page, "gestaltung", ARBEITSPLATZ);

  // Lade- und Fehlerzustand der Prüfliste. Die Schnittstelle hält die Antwort zurück und meldet dann einen Fehler.
  await page.setViewportSize({ width: 1440, height: 900 });
  let freigeben: () => void = () => undefined;
  const gehalten = new Promise<void>((fertig) => {
    freigeben = fertig;
  });
  const pruefliste = (adresse: URL) => adresse.pathname.endsWith("/review/species");
  await page.route(pruefliste, async (anfrage) => {
    await gehalten;
    await anfrage.fulfill({
      status: 503,
      contentType: "text/html",
      body: "<html><body>503 Service Unavailable</body></html>",
    });
  });
  await page.goto(`/begutachtung?projekt=${projekt}`);
  await expect(page.locator(".skelett").first()).toBeVisible();
  await page.waitForTimeout(400);
  await page.screenshot({ path: join(ZIEL, "zustand-laden-1440.png"), animations: "disabled", caret: "hide" });
  freigeben();
  await expect(page.getByRole("button", { name: "Erneut versuchen" })).toBeVisible({ timeout: 60_000 });
  await aufnehmen(page, "zustand-fehler", [1440]);
  await page.unroute(pruefliste);

  // Vier Zustände auf Englisch
  await sprache(page, "EN");
  await page.goto(`/fotos/${rand.id}`);
  await expect(page.locator(".bildbetrachter[data-bereit]")).toBeVisible();
  await aufnehmen(page, "en-foto-arten", [1440], async () => {
    await page.getByRole("tab", { name: "Species" }).click();
  });
  await page.goto(`/begutachtung?projekt=${projekt}`);
  await aufnehmen(page, "en-pruefliste", [1440]);
  await page.goto(`/qualitaet/laeufe/${laufId}`);
  await aufnehmen(page, "en-lauf", [1440], async () => {
    await nachOben(page, page.getByRole("region", { name: "Calibration and prediction sets" }));
  });
  await page.goto("/betrieb/gpu");
  await aufnehmen(page, "en-betrieb-gpu", [1440]);
  await sprache(page, "DE");
});

/*
 * Bilder der Handbücher in docs/bilder/handbuch. Für die Dauer der Aufnahme trägt die Instanz das
 * Hinweisband der Demonstration (wie app/src/feldblick/demo.py), danach gilt wieder das alte Band.
 * Jedes Bild hat eine CSS-Pixeldichte, damit die Dateien klein bleiben, und wird vor der Aufnahme
 * auf Band, Passwort und Schlüssel geprüft.
 */
const HANDBUCH = join(ZIEL, "handbuch");
const DEMOHINWEIS = { banner_text: "Demonstration mit Fotos aus offenen Quellen", banner_text_en: "Demonstration with photos from open sources" };

async function handbuchbild(seite: Page, name: string): Promise<void> {
  await ruhig(seite);
  await expect(seite.locator(".hinweisband").first()).toHaveText(DEMOHINWEIS.banner_text);
  const sichtbar = await seite.evaluate(() =>
    [document.body.innerText, ...[...document.querySelectorAll("input, textarea")].map((e) => (e as HTMLInputElement).value)].join("\n"),
  );
  expect(sichtbar, name).not.toContain(ZUGANG.passwort);
  expect(sichtbar, name).not.toMatch(/fb[kw]_[\w-]{6,}/);
  await seite.screenshot({ path: join(HANDBUCH, `${name}.png`), animations: "disabled", caret: "hide", scale: "css" });
}

test("Bilder der Handbücher", async ({ page }) => {
  mkdirSync(HANDBUCH, { recursive: true });
  await page.setViewportSize({ width: 1440, height: 900 });
  await anmelden(page);
  await pruefschwelle(page);
  await sprache(page, "DE");
  const laufId = await validierungslauf(page);
  await kalibrierungUebernehmen(page, laufId);
  const { projekt, erhebung, fotos } = await vorbereiten(page);
  // Die erste Draufsicht ist auch der erste Fall der Prüfliste. So zeigen alle Bilder dasselbe Foto.
  const draufsicht = fotos.find((f) => f.file_name === DRAUFSICHTEN[0]?.[0]);
  if (!draufsicht) throw new Error("Keine Draufsicht");

  const vorher = await schnittstelle<typeof DEMOHINWEIS>(page, "GET", "/api/v1/admin/settings");
  await schnittstelle(page, "PATCH", "/api/v1/admin/settings", DEMOHINWEIS);
  try {
    // Neue Erhebung mit Angaben und Gebiet. Der Assistent speichert erst nach dem Gebiet, die Aufnahme endet davor.
    await page.goto(`/projekte/${projekt}/erhebungen/neu`);
    await page.getByLabel("Name", { exact: true }).fill("Blühaspekt August");
    await page.getByLabel("Beschreibung").fill("Zweiter Durchgang auf dem Blühstreifen am Feldrand.");
    await page.getByLabel("Beginn", { exact: true }).fill("2026-08-03");
    await page.getByLabel("Ende", { exact: true }).fill("2026-08-07");
    await page.getByLabel("Beobachtende").fill("Erfassungsteam Feldrand");
    await handbuchbild(page, "erhebung-angaben");
    await page.getByRole("button", { name: "Weiter" }).click();
    const vorlage = JSON.parse(readFileSync(join(DATEN, "gebiet.geojson"), "utf-8")) as { geometry: { coordinates: number[][][] } };
    vorlage.geometry.coordinates = vorlage.geometry.coordinates.map((ring) => ring.map(([laenge = 0, breite = 0]) => [laenge + VERSATZ[1], breite + VERSATZ[0]]));
    const gebietDatei = join(mkdtempSync(join(tmpdir(), "feldblick-handbuch-")), "gebiet.geojson");
    writeFileSync(gebietDatei, JSON.stringify(vorlage));
    await page.locator("input[type=file]").setInputFiles(gebietDatei);
    await expect(page.getByText("Gebiet mit 4 Eckpunkten gesetzt.")).toBeVisible();
    await page.waitForTimeout(1500);
    await handbuchbild(page, "erhebung-gebiet");

    // Upload bei gedrosselter Verbindung, damit der Fortschritt zu sehen ist. Die Fotos sind schon da und enden als Dubletten.
    await page.goto(`/erhebungen/${erhebung}`);
    const netz = await page.context().newCDPSession(page);
    await netz.send("Network.enable");
    await netz.send("Network.emulateNetworkConditions", { offline: false, latency: 40, downloadThroughput: -1, uploadThroughput: 24 * 1024 });
    const bereich = page.locator(".upload");
    if (!(await bereich.isVisible())) await page.getByRole("button", { name: "Fotos hochladen" }).click();
    await bereich.getByLabel("Urheberin oder Urheber").fill("Erfassungsteam Feldrand");
    await bereich.locator("input[type=file]").setInputFiles(RAND.map((d) => join(FOTOS, d)));
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
    await page.waitForTimeout(2500);
    await handbuchbild(page, "upload");
    await netz.send("Network.emulateNetworkConditions", { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
    await netz.detach();

    // Fotoansicht mit Übersicht, Arten, Zählung und Strukturkarte im Vergleich
    await page.goto(`/fotos/${draufsicht.id}`);
    await expect(page.locator(".bildbetrachter[data-bereit]")).toBeVisible();
    await page.getByRole("tab", { name: "Übersicht" }).click();
    await handbuchbild(page, "foto-uebersicht");
    await page.getByRole("tab", { name: "Arten" }).click();
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
    await handbuchbild(page, "foto-arten");
    await page.getByRole("tab", { name: "Zählung" }).click();
    await handbuchbild(page, "foto-zaehlung");
    await page.getByRole("tab", { name: "Struktur" }).click();
    await page.locator(".openseadragon-canvas").focus();
    if ((await page.locator(".bild-trenner").count()) === 0) await page.keyboard.press("v");
    await expect(page.locator(".bild-trenner")).toBeVisible();
    await handbuchbild(page, "foto-struktur");

    // Prüfliste und Arbeitsansicht mit Tastenkürzeln, Markierungen und Clustern
    await page.goto(`/begutachtung?projekt=${projekt}`);
    await handbuchbild(page, "pruefliste");
    await page.locator("a[href^='/begutachtung/']").first().click();
    await expect(page).toHaveURL(/\/begutachtung\/[^/]+\/[^/]+\/[^/]+/);
    await expect(page.locator(".bildbetrachter[data-bereit]")).toBeVisible();
    await page.locator("h1").click();
    await page.keyboard.press("1");
    await page.locator("h1").click();
    await page.keyboard.press("?");
    await expect(page.getByRole("note", { name: "Tastenkürzel" })).toBeVisible();
    await handbuchbild(page, "fall-art");
    await page.keyboard.press("?");
    await page.getByRole("tab", { name: "Markierungen" }).click();
    // Die letzte Markierung der Liste steht direkt über den Schaltflächen, beide passen ins Bild.
    const marke = page.locator(".marken-liste input[type=radio]").last();
    if (await marke.count()) {
      await marke.check();
      await page.getByRole("group", { name: "Gewählte Markierung ändern" }).evaluate((e) => e.scrollIntoView({ block: "center", behavior: "instant" }));
    }
    await handbuchbild(page, "fall-markierungen");
    await page.getByRole("tab", { name: "Cluster" }).click();
    await handbuchbild(page, "fall-cluster");

    // Schwellen der Begutachtung mit Stichprobe und Vier-Augen-Prüfung
    await page.goto("/betrieb/modelle");
    await expect(page.getByRole("heading", { name: "Schwellen der Begutachtung" })).toBeVisible({ timeout: 60_000 });
    await nachOben(page, page.getByRole("heading", { name: "Schwellen der Begutachtung" }));
    await handbuchbild(page, "schwellen");
  } finally {
    await schnittstelle(page, "PATCH", "/api/v1/admin/settings", { banner_text: vorher.banner_text, banner_text_en: vorher.banner_text_en });
  }
});
