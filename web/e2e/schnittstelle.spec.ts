import { expect, test } from "@playwright/test";
import { execFile } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { promisify } from "node:util";
import { anmelden, barrierefrei, fremdeAnfragen, konsolenfehler, schnittstelle } from "./hilfen";

const DATEN = join(import.meta.dirname, "daten");
const WURZEL = join(import.meta.dirname, "..", "..");
const ausfuehren = promisify(execFile);

interface Projekt {
  id: string;
  name: string;
}

test("Entwicklerseite, eigener Schlüssel, Webhook, Beispielskript und Referenz", async ({ page, baseURL }) => {
  test.setTimeout(240_000);
  const basis = baseURL ?? "";
  const fremd = fremdeAnfragen(page, basis);
  const fehler = konsolenfehler(page);
  await anmelden(page, "administration");
  // Ein eigenes Projekt für Schlüssel, Skript und Export. Die Beispiele nutzen das erste Projekt.
  const projekt = await schnittstelle<Projekt>(page, "POST", "/api/v1/projects", { name: `Schnittstelle ${Date.now()}` });
  const [erstes] = await schnittstelle<Projekt[]>(page, "GET", "/api/v1/projects");
  expect(erstes).toBeDefined();
  if (!erstes) return;

  await page.getByRole("navigation", { name: "Hauptnavigation" }).getByRole("link", { name: "Schnittstelle" }).click();
  await expect(page).toHaveURL(/\/entwickler$/);
  await expect(page.getByRole("heading", { level: 1, name: "Feldblick für Programme" })).toBeVisible();

  // Die Schritte zeigen Beispiele mit der Adresse der Instanz und dem ersten Projekt.
  const schritte = page.getByRole("tablist", { name: "Schritte bis zum Ergebnis" });
  await schritte.getByRole("tab", { name: /Foto hochladen/ }).click();
  const code = page.locator("#ablauf-code pre");
  await expect(code).toContainText(`${basis}/api/v1/projects/${erstes.id}/photos`);
  await expect(code).toContainText("Idempotency-Key");
  await page.keyboard.press("ArrowDown");
  await expect(schritte.getByRole("tab", { name: /Analyse anfordern/ })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("group", { name: "Sprache des Beispiels" }).getByRole("button", { name: "Python" }).click();
  await expect(code).toContainText("headers={\"Idempotency-Key\": f\"art-{foto}\"}");
  await barrierefrei(page);

  // Eigener Schlüssel mit Recht für Aufträge. Er erscheint genau einmal.
  await page.getByRole("button", { name: "Schlüssel anlegen" }).click();
  const dialog = page.getByRole("dialog", { name: "Eigenen Schlüssel anlegen" });
  await dialog.getByLabel("Name").fill("Beispielskript");
  await dialog.getByRole("checkbox", { name: projekt.name }).check();
  await dialog.getByRole("checkbox", { name: "Aufträge anlegen" }).check();
  await dialog.getByRole("button", { name: "Anlegen" }).click();
  const geheim = (await dialog.locator(".schluessel-geheim code").textContent()) ?? "";
  expect(geheim).toMatch(/^fbk_/);
  await dialog.getByRole("button", { name: "Gesichert, schließen" }).click();
  const zeile = page.getByRole("row", { name: /Beispielskript/ });
  await expect(zeile).toContainText(geheim.slice(0, 8));
  await expect(zeile).toContainText("aktiv");
  await expect(page.getByText(geheim)).toHaveCount(0);

  // Webhook an den Empfänger des Entwicklungsbetriebs mit Testnachricht.
  await page.getByRole("combobox", { name: "Projekt" }).selectOption(projekt.id);
  await page.getByRole("button", { name: "Webhook anlegen" }).first().click();
  const hookDialog = page.getByRole("dialog", { name: "Webhook anlegen" });
  await hookDialog.getByLabel("Adresse").fill("https://anderswo.example.org/hook");
  await hookDialog.getByRole("button", { name: "Anlegen" }).click();
  await expect(hookDialog.getByText("Diese Adresse ist nicht erlaubt.", { exact: false })).toBeVisible();
  await hookDialog.getByLabel("Adresse").fill("https://empfaenger.feldblick.test/feldblick");
  await hookDialog.getByRole("button", { name: "Anlegen" }).click();
  await expect(hookDialog.locator(".schluessel-geheim code")).toHaveText(/^whsec_/);
  await hookDialog.getByRole("button", { name: "Gesichert, schließen" }).click();
  const karte = page.locator(".webhook-karte").filter({ hasText: "empfaenger.feldblick.test" });
  await karte.getByRole("button", { name: "Testnachricht senden" }).click();
  await expect(karte.getByText("Die Testnachricht steht in der Warteschlange.")).toBeVisible();
  await expect(karte.getByRole("row", { name: /Testnachricht/ })).toContainText("zugestellt", { timeout: 30_000 });
  await barrierefrei(page);

  // Das Beispielskript lädt ein Foto hoch, fordert eine Artbestimmung an und holt einen Export.
  const ziel = join(mkdtempSync(join(tmpdir(), "feldblick-beispiel-")), "export.zip");
  const aufruf = () =>
    ausfuehren(
      "python3",
      ["deploy/beispiele/api-beispiel.py", "--basis", basis, "--projekt", projekt.id, "--wartezeit", "150", "--export", ziel, join(DATEN, "wiese-2.jpg")],
      { cwd: WURZEL, env: { ...process.env, FELDBLICK_SCHLUESSEL: geheim }, timeout: 200_000 },
    );
  const lauf = await aufruf();
  expect(lauf.stdout).toContain("Hochgeladen");
  expect(lauf.stdout).toContain("Vorhersagemenge zu");
  expect(lauf.stdout).toContain("Automatischer Vorschlag");
  expect(lauf.stdout).toContain("Prüfsumme stimmt");
  expect(readFileSync(ziel).length).toBeGreaterThan(0);
  // Ein zweiter Lauf lädt das Foto dank Idempotenzschlüssel nicht erneut hoch.
  const zweiter = await aufruf();
  expect(zweiter.stdout).toContain("gespeicherte Antwort");

  // Der Schlüssel zeigt die Nutzung, die Referenz lädt nichts von fremden Hosts.
  await page.reload();
  await expect(page.getByRole("row", { name: /Beispielskript/ })).not.toContainText("noch nie");
  await page.getByRole("link", { name: "Referenz öffnen" }).click();
  await expect(page).toHaveURL(/\/api\/v1\/docs$/);
  await expect(page.locator(".referenz-titel")).toHaveText("Referenz der Schnittstelle");
  await expect(page.getByText("Seitenweise Ausgabe").first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("Webhooks").first()).toBeVisible();
  expect(fremd).toEqual([]);
  // Die abgelehnte Adresse des Webhooks antwortet absichtlich mit 422.
  expect(fehler.filter((f) => !f.includes("status of 422"))).toEqual([]);
});
