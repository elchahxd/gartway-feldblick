import { randomBytes } from "node:crypto";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";

/*
 * Die End-to-End-Tests laufen gegen den Entwicklungsbetrieb mit Analyse-Simulator,
 * Sprachmodell-Simulator und Dienst-Attrappen. Jeder Lauf beginnt mit einer frischen
 * Datenbank und liefert die gebaute Oberfläche aus web/dist.
 */
const PORT = Number(process.env.E2E_PORT ?? 8470);
const BASIS = `http://127.0.0.1:${PORT}`;
const TESTDB = process.env.TEST_DATABASE_URL ?? "postgresql://feldblick:feldblick@localhost:5432/feldblick_test";
// Eigene Datenbank je Lauf über E2E_DATENBANK, damit zwei Läufe nebeneinander möglich sind.
const DATENBANK = process.env.E2E_DATENBANK ?? TESTDB.replace(/\/[^/]+$/, "/feldblick_e2e");
const chromium = process.env.PLAYWRIGHT_CHROMIUM_PFAD;

export const PASSWORT = "feldblick-e2e";
// Attrappe der zweiten Grundkarte im Entwicklungsbetrieb, unter eigener Adresse wie ein fremder Dienst.
export const WELTKARTE = `http://127.0.0.1:${PORT + 2}`;
export { DATENBANK };

/*
 * Köderwerte für den Hauptweg. Sie sind je Lauf neu und dürfen nach dem Hauptweg weder im
 * Betriebsprotokoll noch in Antworten an andere Konten, Anfragen an Attrappen oder im Abzug der
 * Datenbank im Klartext stehen. Die Werte werden einmal erzeugt und über die Umgebung an die
 * Testprozesse weitergereicht, damit Konfiguration und Tests dieselben sehen.
 */
process.env.E2E_KOEDER_WORKER ??= `fbw_koeder_${randomBytes(12).toString("hex")}`;
process.env.E2E_KOEDER_PASSWORT ??= `Koeder-Passwort-${randomBytes(9).toString("hex")}`;
process.env.E2E_AUFZEICHNUNG ??= mkdtempSync(join(tmpdir(), "feldblick-e2e-aufzeichnung-"));
export const KOEDER = { worker: process.env.E2E_KOEDER_WORKER, passwort: process.env.E2E_KOEDER_PASSWORT };
export const AUFZEICHNUNG = process.env.E2E_AUFZEICHNUNG;

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: Boolean(process.env.CI),
  reporter: [["list"]],
  timeout: 60_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: BASIS,
    // Eine hängende Aktion bricht mit Meldung ab, statt die ganze Testzeit zu verbrauchen.
    actionTimeout: 20_000,
    navigationTimeout: 30_000,
    locale: "de-DE",
    timezoneId: "Europe/Berlin",
    trace: "off",
    screenshot: "only-on-failure",
    launchOptions: chromium ? { executablePath: chromium } : {},
  },
  projects: [
    { name: "arbeitsplatz", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
  ],
  webServer: {
    command: "uv run python -m feldblick.entwicklung",
    cwd: "..",
    url: `${BASIS}/health/ready`,
    reuseExistingServer: false,
    timeout: 120_000,
    stdout: "ignore",
    stderr: "pipe",
    env: {
      ENTWICKLUNG_PORT: String(PORT),
      ENTWICKLUNG_NEU: "1",
      ENTWICKLUNG_PASSWORT: PASSWORT,
      DATABASE_URL: DATENBANK,
      DATA_DIR: join(tmpdir(), `feldblick-e2e-${PORT}`),
      SIM_KALTSTART_SEKUNDEN: "0",
      // GPU-Aufträge laufen nur auf der simulierten Instanz, die die Steuerung nach Bedarf startet.
      // Nach getaner Arbeit meldet der Worker dort Leerlauf, die GPU stoppt dann wie im Betrieb.
      SIM_GPU_NACH_BEDARF: "1",
      SIM_LEERLAUF_SEKUNDEN: "30",
      WORKER_TOKEN: KOEDER.worker,
      ENTWICKLUNG_AUFZEICHNUNG: AUFZEICHNUNG,
      // Ein Stundenpreis macht Kosten und Budgetsperre im Test sichtbar.
      GPU_PRICE_EUR_HOUR: "1.2",
      LOG_LEVEL: "WARNING",
    },
  },
});
