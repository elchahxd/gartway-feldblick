import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { anmelden, barrierefrei, fotoHochladen, fremdeAnfragen, gpuAus, konsolenfehler, schnittstelle } from "./hilfen";

const DATEN = join(import.meta.dirname, "daten");

test("GPU von Hand starten, Budgetsperre, Dienst abschalten, Offline-Betrieb und Protokoll", async ({ page, baseURL }) => {
  test.setTimeout(150_000);
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  const fehler = konsolenfehler(page);
  await anmelden(page, "administration");
  await gpuAus(page);
  // Andere Tests derselben Datenbank schalten ebenfalls Dienste. Gezählt werden nur die eigenen.
  const geschaltetVorher = (await schnittstelle<{ events: unknown[] }>(page, "GET", "/api/v1/admin/audit?action=dienst.schalten")).events.length;

  // Der Eintrag in der Navigation führt zum ersten Bereich.
  await page.getByRole("navigation", { name: "Hauptnavigation" }).getByRole("link", { name: "Betrieb" }).click();
  await expect(page).toHaveURL(/\/betrieb\/gpu$/);
  const bereiche = page.getByRole("navigation", { name: "Bereiche des Betriebs" });
  await expect(bereiche.getByRole("link", { name: "GPU" })).toHaveAttribute("aria-current", "page");
  const zustand = page.getByRole("region", { name: "Zustand" });
  const wort = zustand.locator(".gpu-zustand-wort");
  await expect(wort).toHaveText("Aus");
  await barrierefrei(page);

  // Start von Hand mit dem Simulator-Anbieter, dann Stopp von Hand.
  await zustand.getByRole("button", { name: "GPU starten" }).click();
  await expect(wort).toHaveText("Startet");
  await expect(wort).toHaveText("Bereit", { timeout: 30_000 });
  await expect(zustand.getByText("Leerlauf, stoppt in")).toBeVisible();
  await expect(zustand.getByText(/^\d+:\d\d min$/)).toBeVisible();
  await zustand.getByRole("button", { name: "GPU stoppen" }).click();
  await expect(wort).toHaveText("Aus", { timeout: 30_000 });
  const verlauf = page.getByRole("region", { name: "Verlauf der Sitzungen" });
  await verlauf.getByRole("button", { name: "Tabelle" }).click();
  await expect(verlauf.getByRole("table", { name: "Verlauf der Sitzungen" }).getByRole("row").filter({ hasText: "manuell" }).first()).toBeVisible();

  // Budget 0 sperrt jeden neuen Start, auch über die Schnittstelle.
  const budget = page.getByRole("region", { name: "Monatsbudget" });
  await budget.getByLabel("Monatsbudget in Euro").fill("0");
  await budget.getByRole("button", { name: "Budget speichern" }).click();
  await expect(budget.getByText("erreicht, Start gesperrt")).toBeVisible();
  await expect(wort).toHaveText("Budget erreicht");
  await expect(zustand.getByText(/Das Monatsbudget für die GPU ist erreicht/)).toBeVisible();
  await expect(zustand.getByRole("button", { name: "GPU starten" })).toBeDisabled();
  await expect(page.locator(".gpu-anzeige")).toContainText("Budget erreicht");
  const abgelehnt = await page.evaluate(async () => {
    const sitzung = (await (await fetch("/api/v1/interface/session")).json()) as { csrf_token: string };
    const antwort = await fetch("/api/v1/operations/gpu/start", { method: "POST", headers: { "x-csrf-token": sitzung.csrf_token } });
    return { status: antwort.status, code: ((await antwort.json()) as { error: { code: string } }).error.code };
  });
  expect(abgelehnt).toEqual({ status: 409, code: "gpu_budget" });
  await barrierefrei(page);
  await budget.getByRole("button", { name: "Vorgabe verwenden" }).click();
  await expect(budget.getByText("im Rahmen")).toBeVisible();
  await expect(zustand.getByRole("button", { name: "GPU starten" })).toBeEnabled();

  // Grundkarte abschalten. Die Karte der Erhebung zeigt das in der Quellenangabe.
  const gebiet = JSON.parse(readFileSync(join(DATEN, "gebiet.geojson"), "utf-8")) as { geometry: unknown };
  const projekt = await schnittstelle<{ id: string }>(page, "POST", "/api/v1/projects", { name: "Betrieb", default_license: "CC-BY-4.0" });
  const erhebung = await schnittstelle<{ id: string }>(page, "POST", `/api/v1/projects/${projekt.id}/surveys`, { name: "Kontrolle", area: gebiet.geometry });
  await fotoHochladen(page, projekt.id, erhebung.id, join(DATEN, "wiese-1.jpg"));
  await bereiche.getByRole("link", { name: "Externe Dienste" }).click();
  const grundkarte = page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: "Grundkarte", exact: true }) });
  const schalter = grundkarte.getByRole("switch", { name: "Grundkarte nutzen", exact: true });
  await expect(schalter).toHaveAttribute("aria-checked", "true");
  await schalter.click();
  await expect(schalter).toHaveAttribute("aria-checked", "false");
  await expect(grundkarte.getByText("abgeschaltet", { exact: true })).toBeVisible();
  await barrierefrei(page);
  await page.goto(`/erhebungen/${erhebung.id}`);
  await expect(page.getByRole("region", { name: "Karte der Erhebung" }).getByText(/Grundkarte abgeschaltet/)).toBeVisible();

  // Offline-Betrieb erscheint als Band auf jeder Seite, mit Weg zur Verwaltung.
  await page.goto("/betrieb/dienste");
  const offline = page.getByRole("region", { name: "Offline-Betrieb" });
  await offline.getByRole("switch", { name: "Offline-Betrieb" }).click();
  await expect(offline.getByRole("switch", { name: "Offline-Betrieb" })).toHaveAttribute("aria-checked", "true");
  await expect(page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: "GBIF" }) }).getByText("offline", { exact: true })).toBeVisible();
  await page.goto(`/erhebungen/${erhebung.id}`);
  const band = page.getByText("Offline-Betrieb. Externe Dienste werden nicht abgefragt, es gelten nur zwischengespeicherte Daten.");
  await expect(band).toBeVisible();
  await page.getByRole("link", { name: "Dienste verwalten" }).click();
  await expect(page).toHaveURL(/\/betrieb\/dienste$/);
  await offline.getByRole("switch", { name: "Offline-Betrieb" }).click();
  await expect(band).toBeHidden();
  await page.getByRole("switch", { name: "Grundkarte nutzen", exact: true }).click();
  await expect(page.getByRole("switch", { name: "Grundkarte nutzen", exact: true })).toHaveAttribute("aria-checked", "true");

  // Eine Akzentfarbe mit zu wenig Kontrast lässt sich nicht übernehmen.
  await bereiche.getByRole("link", { name: "Einstellungen" }).click();
  const farbwert = page.getByLabel("Farbwert");
  await farbwert.fill("#f0e442");
  await expect(page.getByText(/Der Kontrast liegt unter 4,5 zu 1/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Farbe übernehmen" })).toBeDisabled();
  await farbwert.fill("#1d5c4a");
  await expect(page.getByRole("button", { name: "Farbe übernehmen" })).toBeEnabled();
  await barrierefrei(page);

  // Das Protokoll führt jede Schaltung mit Person und Änderung.
  await bereiche.getByRole("link", { name: "Protokoll" }).click();
  // Die Tabelle darunter hat eine sortierbare Spalte „Aktion“. Gemeint ist das Auswahlfeld des Filters.
  await page.getByRole("combobox", { name: "Aktion", exact: true }).selectOption({ label: "Dienst geschaltet" });
  const tabelle = page.getByRole("table", { name: "Protokoll" });
  // Vier Schaltungen dieses Tests und die Kopfzeile.
  await expect(tabelle.getByRole("row")).toHaveCount(geschaltetVorher + 5);
  await expect(tabelle.getByText("administration@feldblick.test").first()).toBeVisible();
  await barrierefrei(page);

  // Warteschlange, Modelle, System und Konten laden ohne Fehler.
  for (const [name, inhalt] of [
    ["Warteschlange", "Warteschlangen"],
    ["Modelle", "Modellsperre"],
    ["System", "Datenbank"],
    ["Konten und Schlüssel", "API-Schlüssel"],
  ] as const) {
    await bereiche.getByRole("link", { name }).click();
    await expect(page.getByRole("heading", { name: inhalt, exact: true })).toBeVisible();
    await barrierefrei(page);
  }

  expect(fremd).toEqual([]);
  // Die abgelehnte Startanfrage oben meldet der Browser als 409, sonst darf nichts auftreten.
  expect(fehler.filter((f) => !f.includes("409 (Conflict)"))).toEqual([]);
});
