import { expect, test, type Page } from "@playwright/test";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { PASSWORT } from "../playwright.config";
import { anmelden, axeBefunde, fotoHochladen, gpuAus, schnittstelle } from "./hilfen";

declare global {
  interface Window {
    __ansagen: string[];
  }
}

/*
 * Zustandsmatrix der Barrierefreiheit. Jeder Zustand wird in vier Darstellungen mit axe-core
 * geprüft, am Arbeitsplatz mit 1440 px, beim Umbruch mit 320 px Breite, bei 200 Prozent Zoom und
 * in erzwungenen Farben. In den schmalen Darstellungen darf die Seite nicht seitlich rollen. Dazu
 * kommt ein Tastaturdurchgang über einen Hauptweg. Umfang und Grenzen in docs/barrierefreiheit.md.
 */

const DATEN = join(import.meta.dirname, "daten");
const FOTOS: [string, number, number][] = [
  ["fall-1.jpg", 51.3408, 12.3712],
  ["fall-2.jpg", 51.341, 12.3716],
  ["fall-3.jpg", 51.3415, 12.3704],
];

interface Ansicht {
  name: string;
  breite: number;
  hoehe: number;
  umbruch?: boolean;
  erzwungen?: boolean;
}

// 320 mal 256 CSS-Pixel entsprechen einem Fenster von 1280 mal 1024 Pixeln bei 400 Prozent
// Zoom (WCAG 1.4.10). 640 mal 400 CSS-Pixel entsprechen 1280 mal 800 Pixeln bei 200 Prozent.
const ANSICHTEN: Ansicht[] = [
  { name: "1440 px", breite: 1440, hoehe: 900 },
  { name: "320 px", breite: 320, hoehe: 256, umbruch: true },
  { name: "200 %", breite: 640, hoehe: 400, umbruch: true },
  { name: "forced-colors", breite: 1440, hoehe: 900, erzwungen: true },
];

interface Testdaten {
  erhebung: string;
  fotos: string[];
  lauf: string;
}

let daten: Testdaten;

interface Foto {
  id: string;
  status: string;
  capture_kind: string | null;
}

async function alleAusgewertet(seite: Page, projekt: string, erhebung: string, anzahl: number): Promise<Foto[]> {
  let fotos: Foto[] = [];
  await expect
    .poll(
      async () => {
        fotos = await schnittstelle<Foto[]>(seite, "GET", `/api/v1/projects/${projekt}/photos?survey_id=${erhebung}&limit=50`);
        return fotos.length === anzahl && fotos.every((f) => f.status === "ANALYSED" || f.status === "FAILED");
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

/*
 * Gewählte Zustände (gedrückt, ausgewählt, aktuelle Seite) müssen sich in erzwungenen Farben von
 * ihren nicht gewählten Geschwistern unterscheiden. Hintergründe und Schatten der Gestaltung
 * ersetzt das System, es zählen nur Unterschiede, die dort sichtbar bleiben.
 */
async function gewaehltOhneMerkmal(seite: Page): Promise<string[]> {
  return seite.evaluate(() => {
    const paare: [string, string][] = [
      ["aria-pressed", "false"],
      ["aria-selected", "false"],
      ["aria-current", ""],
    ];
    const merkmale = (e: Element) => {
      const s = getComputedStyle(e);
      const farbe = (wert: string) => wert.replace(/rgba?\(([^,]+),\s*([^,]+),\s*([^,)]+).*\)/, "$1 $2 $3");
      return [
        farbe(s.backgroundColor),
        s.color,
        s.borderTopWidth + s.borderTopStyle + s.borderBottomWidth + s.borderBottomStyle,
        s.borderLeftWidth + s.borderLeftStyle + s.borderRightWidth + s.borderRightStyle,
        s.outlineStyle + s.outlineWidth,
        s.textDecorationLine,
        s.fontWeight,
      ].join("|");
    };
    const befunde: string[] = [];
    for (const [attribut, aus] of paare) {
      for (const gewaehlt of document.querySelectorAll(`[${attribut}]:not([${attribut}="false"])`)) {
        if (attribut === "aria-current" && gewaehlt.getAttribute(attribut) === "false") continue;
        const geschwister = [...(gewaehlt.parentElement?.parentElement?.querySelectorAll(gewaehlt.tagName) ?? [])].find(
          (e) => e !== gewaehlt && (aus ? e.getAttribute(attribut) === aus : !e.hasAttribute(attribut)) && e.checkVisibility(),
        );
        if (!geschwister || !gewaehlt.checkVisibility()) continue;
        if (merkmale(gewaehlt) === merkmale(geschwister))
          befunde.push(`${attribut} ohne sichtbares Merkmal (${gewaehlt.tagName.toLowerCase()} "${(gewaehlt.textContent ?? "").trim().slice(0, 40)}")`);
      }
    }
    return befunde;
  });
}

/* Prüft den aktuellen Zustand in allen Darstellungen und sammelt die Befunde, statt beim ersten abzubrechen. */
async function pruefeZustand(seite: Page, zustand: string): Promise<string[]> {
  const befunde: string[] = [];
  for (const ansicht of ANSICHTEN) {
    await seite.setViewportSize({ width: ansicht.breite, height: ansicht.hoehe });
    await seite.emulateMedia({ forcedColors: ansicht.erzwungen ? "active" : "none" });
    // Karten und Diagramme passen sich über ResizeObserver an, das braucht zwei Bilder.
    await seite.evaluate(() => new Promise((fertig) => requestAnimationFrame(() => requestAnimationFrame(fertig))));
    // Schmal liegt die Navigation fest am unteren Rand über dem Inhalt. Am Ende der Seite hält der
    // Abstand des Inhalts sie frei, so prüft axe-core die Zielgrößen ohne zufällig überdeckte Felder.
    await seite.evaluate((ende) => window.scrollTo(0, ende ? document.documentElement.scrollHeight : 0), Boolean(ansicht.umbruch));
    if (ansicht.umbruch) {
      const breite = await seite.evaluate(() => document.documentElement.scrollWidth);
      if (breite > ansicht.breite) befunde.push(`${zustand}, ${ansicht.name}: Seite ist ${breite} px breit`);
    }
    const ohne = ansicht.erzwungen ? ["color-contrast"] : [];
    for (const befund of await axeBefunde(seite, ohne)) befunde.push(`${zustand}, ${ansicht.name}: ${befund}`);
    // Erst nach axe-core, das auf laufende Übergänge wartet. Vorher stünden Farben mitten im Wechsel.
    if (ansicht.erzwungen) for (const befund of await gewaehltOhneMerkmal(seite)) befunde.push(`${zustand}, ${ansicht.name}: ${befund}`);
  }
  await seite.setViewportSize({ width: 1440, height: 900 });
  await seite.emulateMedia({ forcedColors: "none" });
  return befunde;
}

test.beforeAll(async ({ browser }, info) => {
  test.setTimeout(400_000);
  const kontext = await browser.newContext({ baseURL: info.project.use.baseURL });
  const seite = await kontext.newPage();
  await anmelden(seite, "administration");
  // Nach einem gescheiterten Test startet Playwright einen neuen Worker. Die Daten vom ersten Lauf bleiben gültig.
  const vorhanden = (await schnittstelle<{ id: string; name: string }[]>(seite, "GET", "/api/v1/projects")).find((p) => p.name === "Barrierefreiheit");
  if (vorhanden) {
    const [erhebungVorhanden] = await schnittstelle<{ id: string }[]>(seite, "GET", `/api/v1/projects/${vorhanden.id}/surveys`);
    const fotosVorhanden = await alleAusgewertet(seite, vorhanden.id, erhebungVorhanden?.id ?? "", FOTOS.length);
    const laufVorhanden = (await schnittstelle<{ id: string }[]>(seite, "GET", "/api/v1/quality/runs?workflow=bildzuordnung&status=SUCCEEDED"))[0];
    daten = { erhebung: erhebungVorhanden?.id ?? "", fotos: fotosVorhanden.map((f) => f.id), lauf: laufVorhanden?.id ?? "" };
    await kontext.close();
    return;
  }
  const gebiet = JSON.parse(readFileSync(join(DATEN, "gebiet.geojson"), "utf-8")) as { geometry: unknown };
  const projekt = await schnittstelle<{ id: string }>(seite, "POST", "/api/v1/projects", {
    name: "Barrierefreiheit",
    default_license: "CC-BY-4.0",
  });
  const erhebung = await schnittstelle<{ id: string }>(seite, "POST", `/api/v1/projects/${projekt.id}/surveys`, {
    name: "Matrix",
    area: gebiet.geometry,
    method: "QUADRAT",
    sampling_design: "SYSTEMATIC",
    total_area_m2: 74000,
  });
  await schnittstelle(seite, "POST", `/api/v1/surveys/${erhebung.id}/plots`, {
    type: "FeatureCollection",
    features: FOTOS.map(([, breite, laenge], i) => flaeche(`Q${i + 1}`, breite, laenge)),
  });
  for (const [datei] of FOTOS) await fotoHochladen(seite, projekt.id, erhebung.id, join(DATEN, datei));
  for (const foto of await alleAusgewertet(seite, projekt.id, erhebung.id, FOTOS.length)) {
    if (foto.capture_kind !== "TOPDOWN")
      await schnittstelle(seite, "PUT", `/api/v1/photos/${foto.id}/capture-kind`, { capture_kind: "TOPDOWN", comment: "Draufsicht" });
  }
  const fotos = await alleAusgewertet(seite, projekt.id, erhebung.id, FOTOS.length);
  for (const foto of fotos) {
    await schnittstelle(seite, "POST", `/api/v1/photos/${foto.id}/counts`, {});
    await schnittstelle(seite, "POST", `/api/v1/photos/${foto.id}/species`, {});
    await schnittstelle(seite, "POST", `/api/v1/photos/${foto.id}/structure`, {});
  }
  await alleAusgewertet(seite, projekt.id, erhebung.id, FOTOS.length);
  const klassen = (await schnittstelle<{ key: string; vegetation: boolean }[]>(seite, "GET", "/api/v1/cover-classes"))
    .filter((k) => k.vegetation)
    .map((k) => k.key);
  for (const [n, foto] of fotos.entries()) {
    const ergebnisse = await schnittstelle<{ id: string; clusters: { index: number }[] }[]>(seite, "GET", `/api/v1/photos/${foto.id}/structure`);
    for (const ergebnis of ergebnisse)
      for (const [j, cluster] of ergebnis.clusters.entries())
        await schnittstelle(seite, "PUT", `/api/v1/structure/${ergebnis.id}/clusters/${cluster.index}`, {
          cover_class: klassen[(j + n) % klassen.length],
        });
  }
  // Ein Lauf der Bildzuordnung. Läufe der Artbestimmung zählt qualitaet.spec.ts in derselben Datenbank.
  const [satz] = (await schnittstelle<{ id: string; slug: string }[]>(seite, "GET", "/api/v1/quality/datasets")).filter(
    (d) => d.slug === "beispiel-aufnahmearten",
  );
  const lauf = await schnittstelle<{ id: string }>(seite, "POST", "/api/v1/quality/runs", {
    dataset_id: satz?.id,
    workflow: "bildzuordnung",
    config: "standard",
    simulator: true,
  });
  await expect
    .poll(async () => (await schnittstelle<{ status: string }>(seite, "GET", `/api/v1/quality/runs/${lauf.id}`)).status, {
      timeout: 180_000,
      intervals: [2000],
    })
    .toBe("SUCCEEDED");
  daten = { erhebung: erhebung.id, fotos: fotos.map((f) => f.id), lauf: lauf.id };
  await kontext.close();
});

test.describe("Zustandsmatrix", () => {
  test.describe.configure({ timeout: 240_000 });

  test.beforeEach(async ({ page }) => {
    await anmelden(page, "administration");
  });

  test("Formularfehler bei der Anmeldung", async ({ page }) => {
    await page.getByRole("button", { name: /^Konto/ }).click();
    await page.getByRole("button", { name: "Abmelden" }).click();
    await page.getByLabel("E-Mail").fill("administration@feldblick.test");
    await page.getByLabel("Passwort").fill("falsch");
    await page.getByRole("button", { name: "Anmelden" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
    expect(await pruefeZustand(page, "Anmeldung mit Fehler")).toEqual([]);
  });

  test("Offene Dialoge", async ({ page }) => {
    const befunde: string[] = [];
    await page.getByRole("button", { name: "Neues Projekt" }).click();
    await expect(page.getByRole("dialog", { name: "Neues Projekt" })).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Dialog Neues Projekt")));
    await page.keyboard.press("Escape");

    await page.goto("/qualitaet/laeufe");
    await page.getByRole("button", { name: "Lauf starten" }).first().click();
    await expect(page.getByRole("dialog", { name: "Lauf starten" })).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Dialog Lauf starten")));
    await page.keyboard.press("Escape");

    await page.goto("/entwickler");
    await page.getByRole("button", { name: "Schlüssel anlegen" }).first().click();
    await expect(page.getByRole("dialog")).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Dialog Schlüssel anlegen")));
    await page.keyboard.press("Escape");

    await page.goto(`/fotos/${daten.fotos[0]}`);
    await page.getByRole("tab", { name: /^Belege/ }).click();
    await page.locator(".beleg button").first().click();
    await expect(page.getByRole("dialog")).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Dialog Beleg")));
    expect(befunde).toEqual([]);
  });

  test("Formularfehler", async ({ page }) => {
    const befunde: string[] = [];
    await page.goto("/betrieb/konten");
    await page.getByRole("button", { name: "Konto anlegen" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Startpasswort").fill("kurz");
    await expect(dialog.locator(".feld-fehler")).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Konto mit zu kurzem Passwort")));
    await page.keyboard.press("Escape");

    await page.goto("/betrieb/einstellungen");
    await page.getByLabel("Farbwert").fill("#12");
    await expect(page.locator(".feld-fehler")).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Einstellungen mit ungültiger Farbe")));

    // Das Projekt nennt keine Urheberin. Unter CC BY fehlt der Name, das Feld meldet den Fehler.
    await page.goto(`/erhebungen/${daten.erhebung}`);
    await page.getByRole("button", { name: "Fotos hochladen" }).click();
    await expect(page.locator(".upload .feld-fehler")).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Upload ohne Urheber")));
    expect(befunde).toEqual([]);
  });

  test("Bildbetrachter mit Ebenen, Vergleich und Ausschnitt", async ({ page }) => {
    const befunde: string[] = [];
    await page.goto(`/fotos/${daten.fotos[0]}`);
    await expect(page.locator(".bildbetrachter[data-bereit]")).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Foto")));
    await page.locator(".openseadragon-canvas").focus();
    await page.keyboard.press("e");
    await expect(page.getByRole("group", { name: "Ebenen" })).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Foto mit Ebenenwahl")));
    await page.locator(".openseadragon-canvas").focus();
    await page.keyboard.press("v");
    await expect(page.locator(".bild-trenner")).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Foto im Vergleich")));
    await page.locator(".openseadragon-canvas").focus();
    await page.keyboard.press("v");
    await page.keyboard.press("b");
    await expect(page.getByText(/Ausschnitt mit .* Pixeln gewählt/)).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Foto mit Ausschnitt")));
    for (const reiter of ["Arten", "Zählung", "Struktur", "Kontext", "Verlauf"]) {
      await page.goto(`/fotos/${daten.fotos[0]}`);
      await page.getByRole("tab", { name: new RegExp(`^${reiter}`) }).click();
      befunde.push(...(await pruefeZustand(page, `Foto, Reiter ${reiter}`)));
    }
    expect(befunde).toEqual([]);
  });

  test("Karte mit Listenansicht", async ({ page }) => {
    const befunde: string[] = [];
    await page.goto(`/erhebungen/${daten.erhebung}`);
    await expect(page.locator(".karte[data-bereit='ja']").first()).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Erhebung mit Karte")));
    await page.getByRole("button", { name: "Landbedeckung zeigen" }).click();
    befunde.push(...(await pruefeZustand(page, "Erhebung mit Landbedeckung")));
    await page.getByRole("tab", { name: "Liste" }).click();
    await expect(page.getByRole("table", { name: "Fotos" })).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Erhebung als Liste")));
    expect(befunde).toEqual([]);
  });

  test("Diagramme mit Tabellenansicht", async ({ page }) => {
    const befunde: string[] = [];
    await page.goto(`/erhebungen/${daten.erhebung}/auswertung`);
    await expect(page.getByRole("heading", { level: 1, name: "Auswertung" })).toBeVisible();
    await expect(page.locator(".diagramm svg").first()).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Auswertung mit Diagrammen")));
    for (const knopf of await page.getByRole("button", { name: "Tabelle", exact: true }).all()) await knopf.click();
    befunde.push(...(await pruefeZustand(page, "Auswertung mit Tabellen")));

    await page.goto(`/qualitaet/laeufe/${daten.lauf}`);
    await expect(page.locator(".diagramm svg").first()).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "Lauf mit Diagrammen")));
    for (const knopf of await page.getByRole("button", { name: "Tabelle", exact: true }).all()) await knopf.click();
    befunde.push(...(await pruefeZustand(page, "Lauf mit Tabellen")));

    await page.goto("/betrieb/gpu");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    befunde.push(...(await pruefeZustand(page, "GPU mit Diagrammen")));
    for (const knopf of await page.getByRole("button", { name: "Tabelle", exact: true }).all()) await knopf.click();
    befunde.push(...(await pruefeZustand(page, "GPU mit Tabellen")));
    expect(befunde).toEqual([]);
  });

  test("Komponentenübersicht, Prüfliste, Entwicklerseite und Reifegrad", async ({ page }) => {
    const befunde: string[] = [];
    for (const [pfad, titel, bereit] of [
      ["/gestaltung", "Komponentenübersicht", ".skelett"],
      ["/begutachtung", "Prüfliste", "table, .zustand"],
      ["/entwickler", "Entwicklerseite", "pre"],
      ["/qualitaet/reifegrad", "Reifegrad", ".trl-liste > li"],
    ] as const) {
      await page.goto(pfad);
      await expect(page.locator(bereit).first()).toBeVisible();
      befunde.push(...(await pruefeZustand(page, titel)));
    }
    expect(befunde).toEqual([]);
  });

  test("Laufende Analyse mit Ansagen für Vorleseprogramme", async ({ page }) => {
    await gpuAus(page);
    // Ohne Budget startet die GPU nicht. Der neue Auftrag wartet, bis das Budget zurückgesetzt ist.
    await schnittstelle(page, "PUT", "/api/v1/operations/gpu/budget", { limit_eur: 0 });
    const befunde: string[] = [];
    try {
      await schnittstelle(page, "POST", `/api/v1/photos/${daten.fotos[1]}/species`, {});
      await page.goto(`/fotos/${daten.fotos[1]}`);
      await page.getByRole("tab", { name: "Arten" }).click();
      await expect(page.locator(".zustand[data-art='gpu']")).toBeVisible();
      await expect(page.locator(".foto-laufend")).toHaveText(/laufen oder warten/);
      befunde.push(...(await pruefeZustand(page, "Foto mit wartender Analyse")));
      await page.evaluate(() => {
        window.__ansagen = [];
        const ansage = document.querySelector(".foto-rechts > [role='status']");
        if (!ansage) throw new Error("Keine Statusmeldung für Vorleseprogramme");
        new MutationObserver(() => window.__ansagen.push(ansage.textContent ?? "")).observe(ansage, { childList: true, characterData: true, subtree: true });
      });
    } finally {
      await schnittstelle(page, "PUT", "/api/v1/operations/gpu/budget", { limit_eur: null });
    }
    expect(befunde).toEqual([]);
    // Mit Budget startet die GPU nach Bedarf. Die Ansage nennt das Ende der Artbestimmung und aller Analysen.
    await expect
      .poll(() => page.evaluate(() => window.__ansagen.join(" ")), { timeout: 120_000, intervals: [1000] })
      .toContain("Alle Analysen zu diesem Foto sind abgeschlossen.");
    expect(await page.evaluate(() => window.__ansagen.join(" "))).toContain("Artbestimmung ist fertig.");
  });
});

/*
 * Tastaturdurchgang über einen Hauptweg: Anmeldung, Projekt, Erhebung als Liste, Foto mit Ebenen,
 * Reitern und Beleg, zurück über den Pfad zur Auswertung mit Tabellenansicht. Jedes Fokusziel
 * wird mit Rolle und Namen aufgezeichnet. Es muss einen Namen haben, sichtbar markiert sein und im
 * Fenster liegen. In erzwungenen Farben zählt nur ein Umriss, Schatten entfernt das System.
 */
interface Fokusziel {
  ziel: string;
  maengel: string[];
}

async function fokusziel(seite: Page, erzwungen: boolean): Promise<Fokusziel> {
  const maengel = await seite.evaluate((nurUmriss) => {
    const e = document.activeElement;
    // Nach einem Seitenwechsel liegt der Fokus auf dem Dokument oder dem Inhalt (tabindex -1). Von dort geht es weiter.
    if (!e || e === document.body || e.getAttribute("tabindex") === "-1") return [];
    const gross = (x: Element) => {
      const r = x.getBoundingClientRect();
      return r.width >= 4 && r.height >= 4;
    };
    const markiert = (x: Element) => {
      const s = getComputedStyle(x);
      const umriss = s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0 && !/^rgba\(.*,\s*0\)$/.test(s.outlineColor);
      return umriss || (!nurUmriss && s.boxShadow !== "none");
    };
    // Versteckte Eingaben wie die Dateiwahl zeigen den Fokus an der folgenden Schaltfläche.
    const sichtbar = gross(e) ? e : e.nextElementSibling;
    const kandidaten = [sichtbar, sichtbar?.parentElement, sichtbar?.parentElement?.parentElement].filter((x): x is Element => Boolean(x) && gross(x as Element));
    const befunde: string[] = [];
    if (!kandidaten.some(markiert)) befunde.push("ohne sichtbare Fokusmarkierung");
    if (sichtbar) {
      const r = sichtbar.getBoundingClientRect();
      if (r.bottom <= 0 || r.top >= window.innerHeight || r.right <= 0 || r.left >= window.innerWidth) befunde.push("außerhalb des Fensters");
      else {
        const oben = document.elementFromPoint(Math.min(Math.max(r.left + r.width / 2, 0), window.innerWidth - 1), Math.min(Math.max(r.top + r.height / 2, 0), window.innerHeight - 1));
        if (oben && !sichtbar.contains(oben) && !oben.contains(sichtbar)) befunde.push(`verdeckt von ${oben.tagName.toLowerCase()}.${[...oben.classList].join(".")}`);
      }
    }
    return befunde;
  }, erzwungen);
  const fokus = seite.locator("*:focus");
  const zusammenfassung = await seite.evaluate(() => (document.activeElement?.tagName === "SUMMARY" ? (document.activeElement.textContent ?? "") : null));
  // Eine Zusammenfassung von details hat in der Baumansicht von Playwright keine Rolle, im Browser heißt sie nach ihrem Text.
  const ziel =
    zusammenfassung !== null
      ? `summary "${zusammenfassung.trim()}"`
      : (await fokus.count())
        ? ((await fokus.first().ariaSnapshot()).split("\n")[0] ?? "").replace(/^- /, "").replace(/:$/, "")
        : "Dokument";
  const programm = await seite.evaluate(() => document.activeElement?.getAttribute("tabindex") === "-1");
  if (!/"[^"]+"/.test(ziel) && ziel !== "Dokument" && !programm) maengel.push("ohne Namen");
  return { ziel, maengel };
}

class Durchgang {
  readonly protokoll: string[] = [];
  readonly befunde: string[] = [];

  constructor(
    private readonly seite: Page,
    private readonly erzwungen: boolean,
  ) {}

  /* Drückt eine Taste und zeichnet das neue Fokusziel auf. */
  async taste(taste: string): Promise<Fokusziel> {
    await this.seite.keyboard.press(taste);
    const halt = await fokusziel(this.seite, this.erzwungen);
    this.protokoll.push(`${taste} → ${halt.ziel}`);
    for (const mangel of halt.maengel) this.befunde.push(`${halt.ziel}: ${mangel}`);
    return halt;
  }

  /* Drückt die Taste, bis das Fokusziel passt. */
  async bis(gesucht: RegExp, taste = "Tab", hoechstens = 80): Promise<void> {
    for (let i = 0; i < hoechstens; i += 1) if (gesucht.test((await this.taste(taste)).ziel)) return;
    throw new Error(`${gesucht} nach ${hoechstens} Mal ${taste} nicht erreicht, zuletzt ${this.protokoll.slice(-3).join(", ")}`);
  }
}

for (const erzwungen of [false, true]) {
  test(`Tastaturdurchgang über den Hauptweg${erzwungen ? " in erzwungenen Farben" : ""}`, async ({ page }, info) => {
    test.setTimeout(240_000);
    if (erzwungen) await page.emulateMedia({ forcedColors: "active" });
    const weg = new Durchgang(page, erzwungen);

    await page.goto("/anmelden");
    await weg.bis(/^textbox "E-Mail/);
    await page.keyboard.type("administration@feldblick.test");
    await weg.bis(/^textbox "Passwort"/);
    await page.keyboard.type(PASSWORT);
    await weg.bis(/^button "Anmelden"/);
    await weg.taste("Enter");
    await expect(page.getByRole("heading", { level: 1, name: "Projekte" })).toBeVisible();

    // Beim Laden einer Seite ist die Sprungmarke das erste Ziel und führt an der Navigation vorbei
    // in den Inhalt. Innerhalb der Anwendung setzt jeder Seitenwechsel den Fokus selbst in den Inhalt.
    await page.goto("/projekte");
    await expect(page.getByRole("link", { name: "Barrierefreiheit" })).toBeVisible();
    weg.protokoll.push("Adresse /projekte aufgerufen");
    await weg.bis(/^link "Zum Inhalt springen"/, "Tab", 1);
    await weg.taste("Enter");
    await weg.bis(/^link "Barrierefreiheit"/, "Tab", 12);
    await weg.taste("Enter");
    await expect(page.getByRole("heading", { level: 1, name: "Barrierefreiheit" })).toBeVisible();
    await weg.bis(/^link "Matrix"/);
    await weg.taste("Enter");
    await expect(page.getByRole("heading", { level: 1, name: "Matrix" })).toBeVisible();

    // Karte und Liste sind Reiter. Die Pfeiltaste wechselt zur Liste, dort öffnet ein Verweis das Foto.
    await weg.bis(/^tab "Karte"/);
    await weg.taste("ArrowRight");
    await expect(page.getByRole("tab", { name: "Liste", selected: true })).toBeVisible();
    await weg.bis(/^link "fall-1\.jpg"/);
    await weg.taste("Enter");
    await expect(page.getByRole("heading", { level: 1, name: "fall-1.jpg" })).toBeVisible();
    await expect(page.locator(".bildbetrachter[data-bereit]")).toBeVisible();

    // Bildfläche mit eigenen Tasten, dann die Reiter bis zu den Belegen und ein Beleg im Dialog.
    await weg.bis(/Foto, mit Pfeiltasten/);
    await page.keyboard.press("e");
    await expect(page.getByRole("group", { name: "Ebenen" })).toBeVisible();
    await weg.bis(/^tab "Übersicht"/);
    for (let i = 0; i < 5; i += 1) await weg.taste("ArrowRight");
    await expect(page.getByRole("tab", { name: /^Belege/, selected: true })).toBeFocused();
    await weg.bis(/^button "/);
    const beleg = await page.evaluate(() => document.activeElement?.closest(".beleg") !== null);
    expect(beleg).toBe(true);
    await weg.taste("Enter");
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    expect(await page.evaluate(() => document.activeElement?.closest("dialog") !== null)).toBe(true);
    await weg.taste("Escape");
    await expect(dialog).toBeHidden();
    expect(await page.evaluate(() => document.activeElement?.closest(".beleg") !== null)).toBe(true);

    // Rückwärts zum Pfad, zur Erhebung und weiter zur Auswertung mit einem Diagramm als Tabelle.
    await weg.bis(/^link "Matrix"/, "Shift+Tab", 120);
    await weg.taste("Enter");
    await expect(page.getByRole("heading", { level: 1, name: "Matrix" })).toBeVisible();
    await weg.bis(/^link "Auswertung"/);
    await weg.taste("Enter");
    // Die Auswertung wird erst bei Bedarf geladen, unter Last dauert das länger.
    await expect(page.getByRole("heading", { level: 1, name: "Auswertung" })).toBeVisible({ timeout: 30_000 });
    await weg.bis(/^button "Tabelle"/);
    await weg.taste("Space");
    await expect(page.getByRole("button", { name: "Tabelle", pressed: true }).first()).toBeVisible();

    const protokoll = weg.protokoll.map((zeile, i) => `${String(i + 1).padStart(3)} ${zeile}`).join("\n");
    await info.attach(`Tastaturdurchgang${erzwungen ? " in erzwungenen Farben" : ""}`, { body: protokoll, contentType: "text/plain" });
    if (process.env.TASTATUR_PROTOKOLL) writeFileSync(`${process.env.TASTATUR_PROTOKOLL}${erzwungen ? "-erzwungen" : ""}.txt`, `${protokoll}\n`);
    expect(weg.befunde).toEqual([]);
  });
}
