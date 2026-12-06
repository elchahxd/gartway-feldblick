import { expect, test } from "@playwright/test";
import { anmelden, barrierefrei, fremdeAnfragen, konsolenfehler } from "./hilfen";

test.describe("Gestaltungssystem und Rahmen", () => {
  test("Anmeldung ohne fremde Anfragen, ohne Konsolenfehler und ohne Verstoß nach axe-core", async ({ page, baseURL }) => {
    const fremd = fremdeAnfragen(page, baseURL ?? "");
    const fehler = konsolenfehler(page);
    await page.goto("/projekte");
    await expect(page).toHaveURL(/\/anmelden$/);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await barrierefrei(page);
    await page.getByLabel("E-Mail").fill("administration@feldblick.test");
    await page.getByLabel("Passwort").fill("falsch");
    await page.getByRole("button", { name: "Anmelden" }).click();
    await expect(page.getByRole("alert")).toContainText("nicht");
    expect(fremd).toEqual([]);
    expect(fehler.filter((f) => !f.includes("401"))).toEqual([]);
  });

  test("Rahmen und Komponentenübersicht ohne fremde Anfragen und ohne Verstoß nach axe-core", async ({ page, baseURL }) => {
    const fremd = fremdeAnfragen(page, baseURL ?? "");
    const fehler = konsolenfehler(page);
    await anmelden(page);
    await expect(page).toHaveURL(/\/projekte$/);
    await expect(page.getByRole("heading", { level: 1, name: "Projekte" })).toBeVisible();
    await barrierefrei(page);

    await page.getByRole("link", { name: "Gestaltung" }).click();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.locator(".skelett").first()).toBeVisible();
    await barrierefrei(page);

    await page.getByRole("group", { name: "Sprache" }).getByRole("button", { name: "EN" }).click();
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await barrierefrei(page);

    expect(fremd).toEqual([]);
    expect(fehler).toEqual([]);
  });

  test("Rollenschutz, unbekannte Seite und Abmeldung", async ({ page }) => {
    await anmelden(page, "erfassung");
    await page.goto("/gestaltung");
    await expect(page.getByText("Für diesen Bereich fehlt die nötige Rolle.")).toBeVisible();
    await page.goto("/gibt-es-nicht");
    await expect(page.getByText("Diese Seite gibt es nicht.")).toBeVisible();
    await page.getByRole("link", { name: "Zur Übersicht" }).click();
    await expect(page).toHaveURL(/\/projekte$/);
    await page.getByRole("button", { name: /^Konto/ }).click();
    await page.getByRole("button", { name: "Abmelden" }).click();
    await expect(page).toHaveURL(/\/anmelden$/);
  });

  test("Anmeldung und Rahmen tragen ab 390 px ohne waagerechten Bildlauf", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/anmelden");
    const breiteAnmeldung = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(breiteAnmeldung).toBeLessThanOrEqual(390);
    await anmelden(page);
    const breiteRahmen = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(breiteRahmen).toBeLessThanOrEqual(390);
  });
});
