import { expect, test } from "@playwright/test";
import { anmelden, barrierefrei, fremdeAnfragen, konsolenfehler, schnittstelle } from "./hilfen";

interface Lauf {
  id: string;
  status: string;
}

interface Pruefsatz {
  id: string;
  slug: string;
}

test("Reifegrad mit Nachweis, Simulatorlauf mit Bericht, Vergleich zweier Läufe und Prüfsatz", async ({ page, baseURL }) => {
  test.setTimeout(300_000);
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  const fehler = konsolenfehler(page);
  await anmelden(page, "administration");

  // Reifegrad je Arbeitsablauf mit Leiter und Verweis auf die Nachweise.
  await page.getByRole("navigation", { name: "Hauptnavigation" }).getByRole("link", { name: "Qualität" }).click();
  await expect(page).toHaveURL(/\/qualitaet\/reifegrad$/);
  await expect(page.getByRole("heading", { level: 1, name: "Reifegrad je Arbeitsablauf" })).toBeVisible();
  const ablaeufe = page.locator(".trl-liste > li");
  await expect(ablaeufe).toHaveCount(8);
  await expect(ablaeufe.first()).toContainText("TRL 4");
  await barrierefrei(page);

  await page.getByRole("link", { name: /^Artbestimmung/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Artbestimmung auf TRL 4" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Für TRL 5 fehlt" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Risiken" })).toBeVisible();
  await barrierefrei(page);
  await page.getByRole("link", { name: "Dokument öffnen" }).first().click();
  await expect(page).toHaveURL(/\/qualitaet\/dokument\?pfad=docs%2F/);
  await expect(page.getByRole("heading", { level: 1 })).not.toHaveText("");
  await expect(page.locator(".dokument-ansicht .dokument")).not.toBeEmpty();

  // Ein Lauf gegen den Simulator über den Dialog. Er geht den Weg jedes Auftrags.
  await page.goto("/qualitaet/laeufe");
  await expect(page.getByRole("heading", { level: 1, name: "Validierungsläufe" })).toBeVisible();
  await page.getByRole("button", { name: "Lauf starten" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Lauf starten" });
  await dialog.getByLabel("Prüfsatz").selectOption({ label: "Beispielsatz für Arten (erzeugt) (beispiel-arten@20261202)" });
  await dialog.getByLabel("Arbeitsablauf").selectOption("artbestimmung");
  await dialog.getByLabel("Konfiguration").selectOption("standard");
  await expect(dialog.getByRole("checkbox", { name: "Gegen den Simulator" })).toBeChecked();
  await barrierefrei(page);
  await dialog.getByRole("button", { name: "Starten" }).click();
  await expect(page).toHaveURL(/\/qualitaet\/laeufe\/[0-9a-f-]{36}$/);
  const ersterLauf = page.url().split("/").pop() ?? "";
  await expect(page.locator(".laufbericht .abzeichen", { hasText: "fertig" })).toBeVisible({ timeout: 180_000 });
  await expect(page.getByRole("heading", { level: 1, name: "Artbestimmung auf Beispielsatz für Arten (erzeugt)" })).toBeVisible();
  await expect(page.getByText("gegen den Simulator geprüft").first()).toBeVisible();
  const zuverlaessigkeit = page.getByRole("region", { name: "Zuverlässigkeit" });
  await expect(zuverlaessigkeit.locator(".diagramm svg").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Abdeckung gegen Mengengröße" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Ergebnis je Art" })).toBeVisible();
  const galerie = page.locator(".fehlergalerie img");
  await galerie.first().scrollIntoViewIfNeeded();
  await expect.poll(() => galerie.first().evaluate((bild: HTMLImageElement) => bild.naturalWidth)).toBeGreaterThan(0);
  await zuverlaessigkeit.getByRole("button", { name: "Tabelle" }).click();
  await expect(zuverlaessigkeit.getByRole("table")).toBeVisible();
  await barrierefrei(page);

  // Ein zweiter Lauf mit anderer Konfiguration über die Schnittstelle, dann der Vergleich.
  const [satz] = (await schnittstelle<Pruefsatz[]>(page, "GET", "/api/v1/quality/datasets")).filter((d) => d.slug === "beispiel-arten");
  expect(satz).toBeDefined();
  const zweiter = await schnittstelle<Lauf>(page, "POST", "/api/v1/quality/runs", {
    dataset_id: satz?.id,
    workflow: "artbestimmung",
    config: "cpu",
    simulator: true,
  });
  await expect
    .poll(async () => (await schnittstelle<Lauf>(page, "GET", `/api/v1/quality/runs/${zweiter.id}`)).status, { timeout: 180_000, intervals: [2_000] })
    .toBe("SUCCEEDED");

  await page.goto("/qualitaet/laeufe");
  const auswahl = page.getByRole("checkbox", { name: /Artbestimmung vom .* zum Vergleich wählen/ });
  await expect(auswahl).toHaveCount(2);
  await auswahl.nth(0).check();
  await auswahl.nth(1).check();
  await page.getByRole("button", { name: "Zwei Läufe vergleichen" }).click();
  await expect(page).toHaveURL(new RegExp(`/qualitaet/vergleich\\?a=.*&b=.*`));
  expect(page.url()).toContain(ersterLauf);
  await expect(page.getByRole("heading", { level: 1, name: "Vergleich zweier Läufe" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Kennzahlen" })).toBeVisible();
  await expect(page.getByRole("row", { name: /Top-1/ }).first()).toContainText("gleich");
  await expect(page.getByRole("table", { name: "Abweichende Einstellungen" })).toContainText("species.queue");
  await barrierefrei(page);

  // Der Prüfsatz zeigt eine feste Stichprobe mit Lizenz und Urheber.
  await page.getByRole("link", { name: "Qualität" }).first().click();
  await page.getByRole("navigation", { name: "Bereiche der Qualität" }).getByRole("link", { name: "Prüfsätze" }).click();
  await page.getByRole("link", { name: /Beispielsatz für Arten/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Beispielsatz für Arten (erzeugt)" })).toBeVisible();
  const stichprobe = page.locator(".stichprobe img");
  await expect(stichprobe).toHaveCount(12);
  await stichprobe.first().scrollIntoViewIfNeeded();
  await expect.poll(() => stichprobe.first().evaluate((bild: HTMLImageElement) => bild.naturalWidth)).toBeGreaterThan(0);
  await expect(page.locator(".stichprobe figcaption").first()).toContainText("Entwicklungsbetrieb von Feldblick");
  await expect(page.locator(".kurzlaeufe li")).toHaveCount(2);
  await barrierefrei(page);

  // Fehleranalyse über die beiden Läufe mit Filter, Artenpaar und Export als CSV.
  await page.getByRole("link", { name: "Qualität" }).first().click();
  await page.getByRole("navigation", { name: "Bereiche der Qualität" }).getByRole("link", { name: "Fehleranalyse" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Fehleranalyse" })).toBeVisible();
  const faelle = page.locator(".fehleranalyse .fehlergalerie > li");
  await expect(faelle.first()).toBeVisible();
  const gesamt = await faelle.count();
  await page.locator(".fehler-paare .chip").first().click();
  await expect(page.locator(".fehler-paare .chip").first()).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => faelle.count()).toBeLessThanOrEqual(gesamt);
  const csv = await page.getByRole("link", { name: "Als CSV exportieren" }).getAttribute("href");
  expect(csv).toContain("/api/v1/quality/errors.csv?");
  const export_ = await page.request.get(csv ?? "");
  expect(export_.headers()["content-type"]).toContain("text/csv");
  expect((await export_.text()).split("\n")[0]).toContain("richtig");
  await barrierefrei(page);
  await page.getByLabel("Richtige Art enthält").fill("Keine solche Art");
  await page.getByRole("button", { name: "Filter anwenden" }).click();
  await expect(page.getByText("Kein Fall passt zu den Filtern")).toBeVisible();
  await page.getByRole("button", { name: "Filter zurücksetzen" }).first().click();
  await expect(faelle.first()).toBeVisible();

  // Beobachtung je Projekt mit Verlauf als Diagramm oder Tabelle und den Nachtests. Sie braucht ein Projekt.
  await schnittstelle(page, "POST", "/api/v1/projects", { name: `Beobachtung ${Date.now()}`, default_license: "CC-BY-4.0" });
  await page.getByRole("navigation", { name: "Bereiche der Qualität" }).getByRole("link", { name: "Beobachtung" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Beobachtung im Betrieb" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Nachtests auf dem Begutachtungs-Prüfsatz" })).toBeVisible();
  await barrierefrei(page);

  expect(fremd).toEqual([]);
  expect(fehler).toEqual([]);
});

test("Erfassung sieht die Qualität, startet aber keinen Lauf", async ({ page }) => {
  await anmelden(page, "erfassung");
  await page.goto("/qualitaet/laeufe");
  await expect(page.getByRole("heading", { level: 1, name: "Validierungsläufe" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Lauf starten" })).toHaveCount(0);
  const antwort = await page.evaluate(async () => {
    const sitzung = (await (await fetch("/api/v1/interface/session")).json()) as { csrf_token: string };
    const r = await fetch("/api/v1/quality/runs", {
      method: "POST",
      headers: { "content-type": "application/json", "x-csrf-token": sitzung.csrf_token },
      body: JSON.stringify({ dataset_id: "00000000-0000-0000-0000-000000000000", workflow: "artbestimmung", config: "standard", simulator: true }),
    });
    return r.status;
  });
  expect(antwort).toBe(403);
});
