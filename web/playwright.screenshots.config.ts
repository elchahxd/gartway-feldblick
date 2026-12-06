import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig } from "@playwright/test";

/*
 * Bildschirmfotos für die Dokumentation und die Durchsicht der Oberfläche.
 *
 * Mit FELDBLICK_URL laufen sie gegen eine beliebige Instanz. Anmeldung über FELDBLICK_EMAIL und
 * FELDBLICK_PASSWORT, das Konto braucht die Rolle Administration. Ohne FELDBLICK_URL startet ein
 * eigener Entwicklungsbetrieb mit frischer Datenbank und spürbarem Kaltstart der GPU, damit der
 * Zustand „startet“ zu sehen ist. Die Bilder landen in BILDER_ZIEL, sonst in docs/bilder.
 */
const PORT = Number(process.env.BILDER_PORT ?? 8490);
const EIGENER_BETRIEB = !process.env.FELDBLICK_URL;
const BASIS = process.env.FELDBLICK_URL ?? `http://127.0.0.1:${PORT}`;
const TESTDB = process.env.TEST_DATABASE_URL ?? "postgresql://feldblick:feldblick@localhost:5432/feldblick_test";
const chromium = process.env.PLAYWRIGHT_CHROMIUM_PFAD;

export const ZUGANG = {
  email: process.env.FELDBLICK_EMAIL ?? "administration@feldblick.test",
  passwort: process.env.FELDBLICK_PASSWORT ?? "feldblick-bilder",
};

export default defineConfig({
  testDir: "bildschirmfotos",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  timeout: 1_200_000,
  expect: { timeout: 20_000 },
  use: {
    baseURL: BASIS,
    actionTimeout: 30_000,
    navigationTimeout: 60_000,
    locale: "de-DE",
    timezoneId: "Europe/Berlin",
    trace: "off",
    deviceScaleFactor: 2,
    // Rollbalken wie in einem Browser auf dem Arbeitsplatz. Ohne Fenster blendet Playwright sie
    // sonst aus, und eine rollbare Spalte sähe im Bild wie abgeschnitten aus. Datumsfelder folgen
    // unter Linux der Sprache des Prozesses, nicht der Einstellung locale.
    launchOptions: {
      ...(chromium ? { executablePath: chromium } : {}),
      ignoreDefaultArgs: ["--hide-scrollbars"],
      env: { ...process.env, LANG: "de_DE.UTF-8" } as Record<string, string>,
    },
  },
  webServer: EIGENER_BETRIEB
    ? {
        command: "uv run python -m feldblick.entwicklung",
        cwd: "..",
        url: `${BASIS}/health/ready`,
        reuseExistingServer: false,
        timeout: 180_000,
        stdout: "ignore",
        stderr: "pipe",
        env: {
          ENTWICKLUNG_PORT: String(PORT),
          ENTWICKLUNG_NEU: "1",
          ENTWICKLUNG_PASSWORT: ZUGANG.passwort,
          DATABASE_URL: TESTDB.replace(/\/[^/]+$/, "/feldblick_bilder"),
          DATA_DIR: join(tmpdir(), `feldblick-bilder-${PORT}`),
          SIM_KALTSTART_SEKUNDEN: "25",
          // GPU-Aufträge laufen wie im Betrieb nur in einer Sitzung, so tragen alle ihre Kosten.
          SIM_GPU_NACH_BEDARF: "1",
          GPU_PRICE_EUR_HOUR: "1.2",
          LOG_LEVEL: "WARNING",
        },
      }
    : undefined,
});
