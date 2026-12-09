import { expect, test, type Page } from "@playwright/test";
import { anmelden, barrierefrei, gpuAus } from "./hilfen";

/*
 * Anzeige der Bildanalyse im Kopf und in der Ansicht Betrieb. Ohne GPU rechnet der Analyse-Worker
 * auch die Aufträge der Warteschlange GPU auf der CPU. Der Kopf nennt dann die Analyse auf der CPU
 * und keine GPU. Die Betriebsarten ohne Steuerung liefert hier eine gestellte Antwort der
 * Schnittstelle, weil die Testinstanz mit einer GPU nach Bedarf läuft. Dass die drei Antworten
 * des Servers dieselbe Zahl nennen, prüft `app/tests/test_gpu_steuerung.py`.
 */

type Betriebsart = "cpu" | "dauerhaft";

const GERAET: Record<Betriebsart, string> = {
  cpu: "cpu AMD EPYC 7B13 (4 Threads, 16 GB)",
  dauerhaft: "Tesla T4 (fp16)",
};

async function ohneSteuerung(seite: Page, betriebsart: Betriebsart, wartend: number, laufend: number): Promise<void> {
  await seite.route(/\/api\/v1\/operations\/queues(\?|$)/, async (weg) => {
    const echt = (await (await weg.fetch()).json()) as Record<string, unknown>;
    const zeile = [
      { queue: "GPU", status: "QUEUED", count: wartend },
      { queue: "GPU", status: "RUNNING", count: laufend },
      { queue: "CPU", status: "SUCCEEDED", count: 1234 },
      { queue: "APP", status: "FAILED", count: 2 },
    ];
    await weg.fulfill({ json: { ...echt, counts: zeile.filter((z) => z.count > 0) } });
  });
  await seite.route("**/api/v1/interface/gpu", (weg) =>
    weg.fulfill({
      json: { state: laufend ? "arbeitet" : "ungesteuert", mode: betriebsart, queued: wartend, running: laufend, expected_ready_at: null, hint: null },
    }),
  );
  await seite.route("**/api/v1/operations/gpu", async (weg) => {
    const echt = (await (await weg.fetch()).json()) as Record<string, unknown>;
    await weg.fulfill({
      json: {
        ...echt,
        provider: "none",
        controlled: false,
        mode: betriebsart,
        active: null,
        hint: null,
        queue: { gpu_queued: wartend, gpu_running: laufend, cpu_queued: 0, cpu_running: 0, app_queued: 0, app_running: 0 },
        workers: [{ id: "analyse", queues: betriebsart === "cpu" ? ["CPU", "GPU"] : ["GPU"], device: GERAET[betriebsart], code_version: "test", last_seen_at: new Date().toISOString() }],
      },
    });
  });
}

interface Lage {
  anzeige: { links: number; rechts: number; oben: number; unten: number };
  kopf: { links: number; rechts: number; oben: number; unten: number };
  nachbarn: { links: number; rechts: number }[];
  seitenbreite: number;
  fensterbreite: number;
}

async function lage(seite: Page): Promise<Lage> {
  return seite.evaluate(() => {
    const kasten = (e: Element) => {
      const r = e.getBoundingClientRect();
      return { links: r.left, rechts: r.right, oben: r.top, unten: r.bottom };
    };
    const anzeige = document.querySelector(".gpu-anzeige");
    const kopf = document.querySelector("header.kopf");
    if (!anzeige || !kopf) throw new Error("Kopf oder Anzeige fehlt");
    const nachbarn = [...kopf.querySelectorAll(".kopf-pfad, .sprachwahl, .menue")].filter((e) => (e as HTMLElement).offsetParent !== null);
    return {
      anzeige: kasten(anzeige),
      kopf: kasten(kopf),
      nachbarn: nachbarn.map(kasten),
      seitenbreite: document.documentElement.scrollWidth,
      fensterbreite: document.documentElement.clientWidth,
    };
  });
}

/* Die Anzeige liegt ganz im Kopf, überdeckt keinen Nachbarn und macht die Seite nicht breiter. */
function erwarteImKopf(messung: Lage): void {
  expect(messung.anzeige.links).toBeGreaterThanOrEqual(messung.kopf.links);
  expect(messung.anzeige.rechts).toBeLessThanOrEqual(messung.kopf.rechts);
  expect(messung.anzeige.oben).toBeGreaterThanOrEqual(messung.kopf.oben);
  expect(messung.anzeige.unten).toBeLessThanOrEqual(messung.kopf.unten);
  expect(messung.anzeige.unten - messung.anzeige.oben).toBeLessThanOrEqual(34);
  for (const nachbar of messung.nachbarn) {
    const getrennt = nachbar.rechts <= messung.anzeige.links + 0.5 || nachbar.links >= messung.anzeige.rechts - 0.5;
    expect(getrennt, `Nachbar ${JSON.stringify(nachbar)} überdeckt die Anzeige ${JSON.stringify(messung.anzeige)}`).toBe(true);
  }
  expect(messung.seitenbreite).toBeLessThanOrEqual(messung.fensterbreite);
}

for (const wartend of [0, 27]) {
  test(`Ohne GPU nennt der Kopf die Analyse auf der CPU, ${wartend} Aufträge warten`, async ({ page }) => {
    await anmelden(page, "administration");
    await ohneSteuerung(page, "cpu", wartend, wartend ? 1 : 0);
    const anzeige = page.locator(".gpu-anzeige");
    const zahl = wartend ? `, ${wartend} Aufträge warten` : "";

    for (const [breite, hoehe] of [
      [1920, 1080],
      [1440, 900],
      [1280, 720],
    ] as const) {
      await page.setViewportSize({ width: breite, height: hoehe });
      await page.goto("/projekte");
      await expect(anzeige).toHaveText(`Analyse auf der CPU${zahl}`);
      await expect(anzeige).not.toContainText("GPU");
      await expect(anzeige).toHaveAttribute("data-betriebsart", "cpu");
      erwarteImKopf(await lage(page));
    }

    // Am Telefon steht nur der Zustand, die Zahl der wartenden Aufträge entfällt.
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/projekte");
    await expect(anzeige.locator("strong")).toHaveText("auf der CPU");
    if (wartend) await expect(anzeige.locator(".gpu-details")).toBeHidden();
    erwarteImKopf(await lage(page));

    // Englisch mit denselben Zahlen.
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.getByRole("group", { name: "Sprache" }).getByRole("button", { name: "EN" }).click();
    await expect(anzeige).toHaveText(wartend ? `Analysis on the CPU, ${wartend} jobs waiting` : "Analysis on the CPU");
    erwarteImKopf(await lage(page));
    await page.getByRole("group", { name: "Language" }).getByRole("button", { name: "DE" }).click();

    // Die Ansicht Betrieb verwendet dieselben Wörter und nennt dieselbe Zahl.
    await anzeige.click();
    await expect(page).toHaveURL(/\/betrieb\/gpu$/);
    const zustand = page.getByRole("region", { name: "Zustand" });
    await expect(zustand.getByRole("status")).toHaveText("Analyse auf der CPU");
    await expect(zustand).toContainText("Es ist keine GPU eingerichtet. Der Analyse-Worker rechnet auch die Aufträge der Warteschlange GPU auf der CPU.");
    const kennzahlen = page.locator("dl.kennzahlen");
    await expect(kennzahlen.locator("div").filter({ hasText: "Wartende Aufträge der Warteschlange GPU" }).locator("dd")).toHaveText(String(wartend));
    await expect(kennzahlen.locator("div").filter({ hasText: "Laufende Aufträge der Warteschlange GPU" }).locator("dd")).toHaveText(wartend ? "1" : "0");
    await expect(kennzahlen).toContainText(GERAET.cpu);
    await expect(page.getByRole("button", { name: "GPU starten" })).toHaveCount(0);
    await barrierefrei(page);

    // Die Warteschlange erklärt die Zeile GPU und nennt dieselbe Zahl.
    await zustand.getByRole("link", { name: "Zur Warteschlange" }).click();
    await expect(page).toHaveURL(/\/betrieb\/warteschlange$/);
    const schlangen = page.getByRole("region", { name: "Warteschlangen" });
    await expect(schlangen).toContainText("Es ist keine GPU eingerichtet. Die Aufträge der Zeile GPU rechnet der Analyse-Worker auf der CPU.");
    await expect(schlangen.getByRole("row", { name: /^GPU/ }).getByRole("cell").first()).toContainText(String(wartend));
    await barrierefrei(page);
  });

  test(`Mit dauerhafter GPU bleibt die Anzeige der GPU, ${wartend} Aufträge warten`, async ({ page }) => {
    await anmelden(page, "administration");
    await ohneSteuerung(page, "dauerhaft", wartend, wartend ? 1 : 0);
    await page.goto("/projekte");
    const anzeige = page.locator(".gpu-anzeige");
    await expect(anzeige).toHaveText(wartend ? `GPU arbeitet, ${wartend} Aufträge warten` : "GPU ohne Steuerung");
    erwarteImKopf(await lage(page));
    await anzeige.click();
    const zustand = page.getByRole("region", { name: "Zustand" });
    await expect(zustand.getByRole("status")).toHaveText(wartend ? "GPU arbeitet" : "GPU ohne Steuerung");
    await expect(zustand).toContainText("Ein Worker mit GPU ist dauerhaft verbunden.");
    await expect(page.locator("dl.kennzahlen")).toContainText(GERAET.dauerhaft);
    await expect(page.locator("dl.kennzahlen div").filter({ hasText: "Wartende Aufträge der Warteschlange GPU" }).locator("dd")).toHaveText(String(wartend));
  });
}

test("Mit GPU nach Bedarf nennt der Kopf den Zustand der GPU und die Zahl aus dem Betrieb", async ({ page }) => {
  await anmelden(page, "administration");
  await gpuAus(page);
  await page.goto("/projekte");
  const anzeige = page.locator(".gpu-anzeige");
  await expect(anzeige).toHaveAttribute("data-betriebsart", "bedarf");
  await expect(anzeige.locator("strong")).toHaveText("aus");
  await expect(anzeige).toContainText(/^GPU /);
  erwarteImKopf(await lage(page));
  const wartend = await page.evaluate(async () => {
    const kopf = (await (await fetch("/api/v1/interface/gpu")).json()) as { queued: number; mode: string };
    const betrieb = (await (await fetch("/api/v1/operations/gpu")).json()) as { queue: { gpu_queued: number }; mode: string };
    return { kopf: kopf.queued, betrieb: betrieb.queue.gpu_queued, arten: [kopf.mode, betrieb.mode] };
  });
  expect(wartend.kopf).toBe(wartend.betrieb);
  expect(wartend.arten).toEqual(["bedarf", "bedarf"]);
  await anzeige.click();
  await expect(page.getByRole("region", { name: "Zustand" }).locator(".gpu-zustand-wort")).toHaveText("Aus");
  await expect(page.getByRole("button", { name: "GPU starten" })).toBeVisible();
});

interface Spalte {
  kopf: number;
  ziffern: number[];
}

test("Die Zahlen der Warteschlangen stehen je Spalte in einer Flucht und jede Zeile ist gleich hoch", async ({ page }) => {
  await anmelden(page, "administration");
  await ohneSteuerung(page, "cpu", 27, 1);
  for (const [breite, hoehe] of [
    [1440, 900],
    [1280, 720],
    [390, 844],
  ] as const) {
    await page.setViewportSize({ width: breite, height: hoehe });
    await page.goto("/betrieb/warteschlange");
    const tabelle = page.locator("table.queue-matrix");
    await expect(tabelle.getByRole("button", { name: /^27/ })).toBeVisible();
    await expect(tabelle.getByRole("button", { name: /^1\.234/ })).toBeVisible();
    const messung = await tabelle.evaluate((t) => {
      // Rechte Kante des sichtbaren Texts, nicht des Kastens. Der Text für Vorlesende zählt nicht.
      const rechts = (e: Element | null | undefined): number => {
        const text = [...(e?.childNodes ?? [])].find((k) => k.nodeType === Node.TEXT_NODE && (k.textContent ?? "").trim() !== "");
        if (!text) throw new Error("Zelle ohne Text");
        const bereich = document.createRange();
        bereich.selectNodeContents(text);
        return bereich.getBoundingClientRect().right;
      };
      const koepfe = [...t.querySelectorAll("thead th[data-zahl]")];
      const zeilen = [...t.querySelectorAll("tbody tr")];
      const spalten = koepfe.map((kopf, i) => ({
        kopf: rechts(kopf),
        // Auf dem alten Stand steht die Null in einer einfachen Spanne, die Zahl in einem Knopf.
        ziffern: zeilen.map((z) => rechts(z.querySelectorAll("td")[i]?.querySelector("button, span"))),
      }));
      return {
        spalten,
        hoehen: zeilen.map((z) => z.getBoundingClientRect().height),
        linien: [...t.querySelectorAll("tbody tr:last-child > *")].map((z) => getComputedStyle(z).borderBottomWidth),
        schrift: [...t.querySelectorAll("tbody td > button, tbody td > span")].map((z) => getComputedStyle(z).fontSize),
      };
    });
    expect(messung.spalten).toHaveLength(5);
    for (const spalte of messung.spalten as Spalte[]) {
      for (const kante of spalte.ziffern) expect(Math.abs(kante - spalte.kopf), `${breite} × ${hoehe}: Ziffern ${JSON.stringify(spalte.ziffern)} unter Überschrift ${spalte.kopf}`).toBeLessThanOrEqual(0.5);
    }
    expect(Math.max(...messung.hoehen) - Math.min(...messung.hoehen), `${breite} × ${hoehe}: Zeilenhöhen ${JSON.stringify(messung.hoehen)}`).toBeLessThanOrEqual(0.5);
    expect(new Set(messung.schrift).size, `Schriftgrößen ${JSON.stringify(messung.schrift)}`).toBe(1);
    // Die letzte Zeile endet ohne halbe Linie unter dem Zeilenkopf.
    expect(new Set(messung.linien)).toEqual(new Set(["0px"]));
  }
});
