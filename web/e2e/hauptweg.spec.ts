import { expect, test, type Browser, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { lookup } from "node:dns/promises";
import { existsSync, readFileSync } from "node:fs";
import { createServer, type IncomingMessage } from "node:http";
import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { AUFZEICHNUNG, DATENBANK, KOEDER } from "../playwright.config";
import { anmelden, barrierefrei, fremdeAnfragen, gpuAus, konsolenfehler, schnittstelle } from "./hilfen";

/*
 * Der Hauptweg in einem Test: Anlegen, Hochladen aller Aufnahmearten, Analyse mit GPU nach
 * Bedarf, Begutachtung, Auswertung mit Freigabe und Export, Zugriff über einen Schlüssel mit
 * Webhook und der Blick der Administration auf Kosten und Protokoll. Danach durchsucht der Test
 * Protokoll, Antworten, Anfragen an die Attrappen, Verbindungen und einen Abzug der Datenbank
 * nach den Köderwerten.
 */

const DATEN = join(import.meta.dirname, "daten");
const PROJEKT = `Hauptweg Saumstreifen ${Date.now()}`;
const ERFASSUNG = `hauptweg-${Date.now()}@feldblick.test`;
// Köderort aus tools/testdaten/e2e_fotos.py. Als Fund zählt jede Zahl mit mindestens sechs
// Nachkommastellen, die höchstens fünf Zehnmillionstel Grad (etwa 5 cm) davon abweicht.
const KOEDER_ORT = [51.3410237, 12.3709551];
const LOKAL = new Set(["127.0.0.1", "::1", "localhost"]);
// Fachtabellen dürfen den genauen Ort tragen, alle anderen nur verallgemeinert.
const FACHTABELLEN = new Set(["photo"]);

interface Foto {
  id: string;
  file_name: string;
  status: string;
  capture_kind: string | null;
}
interface Sitzung {
  reason: string;
  state: string;
  stop_reason: string | null;
  requested_at: string;
}
interface Antwort {
  url: string;
  methode: string;
  text: string;
}

/* Hält alle Antworten mit Text fest, die ein Konto im Browser erhält. */
function antwortenSammeln(seite: Page, ziel: Antwort[]): void {
  seite.on("response", async (antwort) => {
    const art = antwort.headers()["content-type"] ?? "";
    if (!/json|text|javascript|xml/.test(art)) return;
    try {
      ziel.push({ url: antwort.url(), methode: antwort.request().method(), text: await antwort.text() });
    } catch {
      // Antworten ohne Inhalt, etwa Weiterleitungen, haben keinen Text.
    }
  });
}

async function konto(browser: Browser, baseURL: string | undefined, rolle: Parameters<typeof anmelden>[1], antworten: Antwort[]) {
  const kontext = await browser.newContext({ baseURL });
  const seite = await kontext.newPage();
  antwortenSammeln(seite, antworten);
  await anmelden(seite, rolle);
  return seite;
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
        return fotos.length === anzahl && fotos.every((f) => f.status === "ANALYSED");
      },
      { timeout: 180_000, intervals: [2000] },
    )
    .toBe(true);
  return fotos;
}

function zeilen<T>(datei: string): T[] {
  const pfad = join(AUFZEICHNUNG ?? "", datei);
  if (!existsSync(pfad)) return [];
  return readFileSync(pfad, "utf-8")
    .split("\n")
    .filter(Boolean)
    .map((z) => JSON.parse(z) as T);
}

test("Hauptweg vom Anlegen bis zum Export, mit GPU nach Bedarf, Schlüssel, Webhook und Köderprüfung", async ({ page, browser, baseURL }) => {
  test.setTimeout(600_000);
  const beginn = new Date();
  const fremd = fremdeAnfragen(page, baseURL ?? "");
  const fehler = konsolenfehler(page);
  const antworten: Antwort[] = [];
  antwortenSammeln(page, antworten);

  // Empfänger für den Webhook auf diesem Rechner.
  const zugestellt: { kopf: IncomingMessage["headers"]; inhalt: string }[] = [];
  const empfaenger = createServer((anfrage, antwort) => {
    let inhalt = "";
    anfrage.on("data", (teil: Buffer) => (inhalt += teil.toString("utf-8")));
    anfrage.on("end", () => {
      zugestellt.push({ kopf: anfrage.headers, inhalt });
      antwort.writeHead(204).end();
    });
  });
  await new Promise<void>((fertig) => empfaenger.listen(0, "127.0.0.1", fertig));
  const empfaengerPort = (empfaenger.address() as AddressInfo).port;

  // Die Administration legt das Projekt an, ein Konto für die Erfassung und nimmt die Mitglieder auf.
  await anmelden(page, "administration");
  // Eine Sitzung aus früheren Tests darf den Start nach Bedarf nicht vorwegnehmen.
  await gpuAus(page);
  await schnittstelle(page, "PATCH", "/api/v1/admin/settings", { review: { min_probability: 0.99, four_eyes: false } });
  await schnittstelle(page, "POST", "/api/v1/admin/accounts", {
    email: ERFASSUNG,
    display_name: "Erfassung Hauptweg",
    role: "CONTRIBUTOR",
    password: KOEDER.passwort,
  });
  await page.getByRole("button", { name: "Neues Projekt" }).click();
  const neu = page.getByRole("dialog", { name: "Neues Projekt" });
  await neu.getByLabel("Name").fill(PROJEKT);
  await neu.getByLabel("Beschreibung").fill("Saumstreifen am Feldrand mit Nahaufnahmen, Draufsichten und Luftbild");
  await neu.getByRole("button", { name: "Projekt anlegen" }).click();
  await expect(page.getByRole("heading", { level: 1, name: PROJEKT })).toBeVisible();
  const projekt = page.url().split("/").pop() ?? "";
  for (const email of ["projektleitung@feldblick.test", "begutachtung@feldblick.test", ERFASSUNG]) {
    await schnittstelle(page, "POST", `/api/v1/projects/${projekt}/members`, { email });
  }

  // Die Projektleitung legt die Erhebung mit systematischem Raster an.
  const leitung = await konto(browser, baseURL, "projektleitung", antworten);
  await leitung.goto(`/projekte/${projekt}`);
  await leitung.getByRole("link", { name: "Neue Erhebung" }).first().click();
  await leitung.getByLabel("Name").fill("Saum Juli");
  await leitung.getByLabel("Methode").selectOption("QUADRAT");
  await expect(leitung.getByLabel("Stichprobenplan")).toHaveValue("SYSTEMATIC");
  await leitung.getByRole("button", { name: "Weiter" }).click();
  await leitung.locator("input[type=file]").setInputFiles(join(DATEN, "gebiet.geojson"));
  await expect(leitung.getByText("Gebiet mit 4 Eckpunkten gesetzt.")).toBeVisible();
  await leitung.getByRole("button", { name: "Weiter" }).click();
  await leitung.getByLabel("Abstand der Flächen in m").fill("20");
  await leitung.getByLabel("Größe der Probefläche in m²").fill("400");
  await leitung.getByRole("button", { name: "Vorschau erzeugen" }).click();
  await expect(leitung.getByText(/Probeflächen erzeugt und gespeichert/)).toBeVisible();
  await leitung.getByRole("button", { name: "Erhebung öffnen" }).click();
  await expect(leitung.getByRole("heading", { level: 1, name: "Saum Juli" })).toBeVisible();
  const erhebung = leitung.url().split("/").pop() ?? "";

  // Die Erfassung meldet sich mit dem Köderpasswort an und lädt alle Aufnahmearten hoch.
  const erfassungKontext = await browser.newContext({ baseURL });
  const erfassung = await erfassungKontext.newPage();
  antwortenSammeln(erfassung, antworten);
  await erfassung.goto("/anmelden");
  await erfassung.getByLabel("E-Mail").fill(ERFASSUNG);
  await erfassung.getByLabel("Passwort").fill(KOEDER.passwort ?? "");
  await erfassung.getByRole("button", { name: "Anmelden" }).click();
  await expect(erfassung.getByRole("navigation", { name: "Hauptnavigation" })).toBeVisible();
  await erfassung.goto(`/erhebungen/${erhebung}`);
  await erfassung.getByLabel("Urheberin oder Urheber").fill("Erfassungsteam Hauptweg");
  await erfassung
    .locator(".upload input[type=file]")
    .setInputFiles(["hauptweg-nah.jpg", "hauptweg-drauf.jpg", "hauptweg-luftbild.tif", "hauptweg.zip"].map((d) => join(DATEN, d)));
  await expect(erfassung.getByText("5 angenommen, 0 Dubletten, 0 abgelehnt")).toBeVisible({ timeout: 60_000 });
  await barrierefrei(erfassung);

  // Die Analysen laufen. Die GPU startet über den Simulator-Anbieter, weil Aufträge warten.
  let fotos = await alleAusgewertet(leitung, projekt, erhebung, 5);
  const art = (name: string) => fotos.find((f) => f.file_name === name)?.capture_kind;
  expect(art("hauptweg-drauf.jpg")).toBe("TOPDOWN");
  expect(art("hauptweg-luftbild.tif")).toBe("AERIAL");
  expect(art("zip-1.jpg")).toBe("TOPDOWN");
  for (const foto of fotos.filter((f) => f.capture_kind === "TOPDOWN")) {
    await schnittstelle(leitung, "POST", `/api/v1/photos/${foto.id}/counts`, {});
  }
  for (const foto of fotos.filter((f) => f.capture_kind !== "AERIAL")) {
    const arten = await schnittstelle<{ region: unknown }[]>(leitung, "GET", `/api/v1/photos/${foto.id}/species`);
    if (!arten.some((a) => !a.region)) await schnittstelle(leitung, "POST", `/api/v1/photos/${foto.id}/species`, {});
  }
  fotos = await alleAusgewertet(leitung, projekt, erhebung, 5);
  const sitzungen = async () =>
    (await schnittstelle<{ sessions: Sitzung[] }>(page, "GET", "/api/v1/operations/gpu")).sessions.filter(
      (s) => s.reason === "bedarf" && new Date(s.requested_at) >= beginn,
    );
  await expect.poll(async () => (await sitzungen()).length, { timeout: 90_000, intervals: [2000] }).toBeGreaterThan(0);

  // Unsichere Bestimmungen stehen in der Prüfliste. Die Begutachtung bestätigt und korrigiert.
  const pruefung = await konto(browser, baseURL, "begutachtung", antworten);
  await pruefung.goto("/begutachtung");
  await pruefung.getByRole("combobox", { name: "Projekt" }).selectOption({ label: PROJEKT });
  const liste = pruefung.getByRole("table", { name: "Prüfliste" });
  await expect(liste.getByRole("row").nth(2)).toBeVisible();
  await pruefung.getByRole("link", { name: "Begutachtung beginnen" }).click();
  await expect(pruefung.getByRole("group", { name: "Entscheidung" })).toBeVisible();
  let adresse = pruefung.url();
  // Unsichere Fälle beginnen ohne Auswahl. Die Taste 1 wählt den ersten Kandidaten.
  await pruefung.keyboard.press("1");
  await expect(pruefung.locator("input[data-taste='1']")).toBeChecked();
  await pruefung.keyboard.press("a");
  await expect(pruefung).not.toHaveURL(adresse);
  await expect(pruefung.getByRole("group", { name: "Entscheidung" })).toBeVisible();
  // Der nächste Fall beginnt ohne Auswahl. Erst wenn er steht, gilt die nächste Taste ihm.
  await expect(pruefung.locator("input[data-taste='1']")).not.toBeChecked();
  adresse = pruefung.url();
  await pruefung.keyboard.press("2");
  await expect(pruefung.locator("input[data-taste='2']")).toBeChecked();
  await pruefung.keyboard.press("k");
  await pruefung.keyboard.type("Blattrand spricht für die zweite Art.");
  await pruefung.keyboard.press("Tab");
  await pruefung.keyboard.press("a");
  await expect(pruefung).not.toHaveURL(adresse);

  // Eine Markierung verwerfen und einen Cluster in der Fotoansicht benennen.
  const drauf = fotos.find((f) => f.file_name === "hauptweg-drauf.jpg");
  expect(drauf).toBeDefined();
  const markierungen = await schnittstelle<{ id: string }[]>(pruefung, "GET", `/api/v1/photos/${drauf?.id ?? ""}/detections`);
  expect(markierungen.length).toBeGreaterThan(0);
  await schnittstelle(pruefung, "PATCH", `/api/v1/detections/${markierungen[0]?.id ?? ""}`, { status: "REJECTED", comment: "Schatten, keine Blüte." });
  await pruefung.goto(`/fotos/${drauf?.id ?? ""}`);
  await pruefung.getByRole("tab", { name: "Struktur" }).click();
  await pruefung.locator("details.cluster-benennen summary").click();
  const auswahl = pruefung.getByLabel("Benennung für Cluster 1");
  const klasse = await auswahl.locator("option").nth(1).getAttribute("value");
  await auswahl.selectOption(klasse ?? "");
  await pruefung.locator(".cluster-benennung li").first().getByRole("button", { name: "Benennen" }).click();
  await expect(pruefung.getByText("Die Benennung ist gespeichert.")).toBeVisible();
  await barrierefrei(pruefung);

  // Die Auswertung zeigt Dichten mit Intervall und eine Beschreibung mit Belegen.
  await leitung.goto(`/erhebungen/${erhebung}/auswertung`);
  await expect(leitung.getByRole("heading", { level: 1, name: "Auswertung" })).toBeVisible();
  await expect(leitung.getByRole("figure", { name: /Mittlere Dichte .* mit Konfidenzintervall/ })).toContainText("Intervall zu 95");
  await leitung.getByRole("button", { name: "Beschreibung erzeugen" }).click();
  await expect(leitung.locator("button.belegmarke").first()).toBeVisible({ timeout: 90_000 });
  await leitung.getByRole("button", { name: "Freigeben" }).click();
  await expect(leitung.locator("#beschreibung").getByText("freigegeben", { exact: true })).toBeVisible();

  // Die Projektleitung exportiert Darwin Core.
  const tafel = leitung.locator("#export");
  await expect(tafel.getByRole("radio", { name: /Darwin-Core-Archiv/ })).toBeChecked();
  await tafel.getByRole("button", { name: "Export anfordern" }).click();
  const herunterladen = tafel.getByRole("link", { name: "Herunterladen" });
  await expect(herunterladen).toBeVisible({ timeout: 90_000 });
  const [download] = await Promise.all([leitung.waitForEvent("download"), herunterladen.click()]);
  const archiv = readFileSync(await download.path());
  expect(archiv.subarray(0, 2).toString()).toBe("PK");
  expect(archiv.includes(Buffer.from("occurrence.txt"))).toBe(true);
  await barrierefrei(leitung);

  // Ein Programm lädt mit eigenem Schlüssel ein Foto hoch und fordert eine Artbestimmung an. Ein
  // Webhook meldet das Ergebnis an den Empfänger auf diesem Rechner.
  const schluessel = await schnittstelle<{ secret: string }>(leitung, "POST", "/api/v1/api-keys", {
    name: "Hauptweg",
    project_ids: [projekt],
    scopes: ["lesen", "auftraege"],
  });
  await schnittstelle(leitung, "POST", `/api/v1/projects/${projekt}/webhooks`, {
    url: `http://127.0.0.1:${empfaengerPort}/feldblick`,
    events: ["job.succeeded"],
  });
  const formular = new FormData();
  formular.append("files", new Blob([readFileSync(join(DATEN, "wiese-2.jpg"))], { type: "image/jpeg" }), "programm.jpg");
  formular.append("survey_id", erhebung);
  formular.append("license", "CC-BY-4.0");
  const kopf = { "X-API-Key": schluessel.secret, accept: "application/json" };
  const hochgeladen = await fetch(`${baseURL}/api/v1/projects/${projekt}/photos`, { method: "POST", headers: kopf, body: formular });
  expect(hochgeladen.status).toBe(201);
  const fotoId = ((await hochgeladen.json()) as { results: { photo_id: string }[] }).results[0]?.photo_id ?? "";
  await expect
    .poll(async () => ((await (await fetch(`${baseURL}/api/v1/photos/${fotoId}`, { headers: kopf })).json()) as Foto).status, {
      timeout: 120_000,
      intervals: [2000],
    })
    .toBe("ANALYSED");
  const anforderung = await fetch(`${baseURL}/api/v1/photos/${fotoId}/species`, {
    method: "POST",
    headers: { ...kopf, "content-type": "application/json", "Idempotency-Key": `hauptweg-${fotoId}` },
    body: "{}",
  });
  expect(anforderung.status).toBeLessThan(300);
  await expect.poll(() => zugestellt.some((z) => z.inhalt.includes(fotoId)), { timeout: 90_000, intervals: [1000] }).toBe(true);
  const nachricht = zugestellt.find((z) => z.inhalt.includes(fotoId));
  expect(nachricht?.kopf["feldblick-signature"]).toBeTruthy();
  expect(nachricht?.kopf["feldblick-event"]).toBe("job.succeeded");

  // Nach getaner Arbeit meldet der Worker Leerlauf und die GPU stoppt.
  await expect
    .poll(async () => (await sitzungen()).some((s) => s.state === "STOPPED" && (s.stop_reason ?? "").startsWith("leerlauf")), {
      timeout: 120_000,
      intervals: [2000],
    })
    .toBe(true);

  // Die Administration sieht Kosten und Protokoll.
  await page.goto("/betrieb/gpu");
  await expect(page.getByRole("heading", { name: "Kosten", exact: false }).first()).toBeVisible();
  await page.goto("/betrieb/protokoll");
  await expect(page.getByRole("table", { name: "Protokoll" })).toContainText("Beschreibung freigegeben");
  await barrierefrei(page);
  for (const seite of [leitung, pruefung, erfassung]) await seite.context().close();
  empfaenger.close();

  // Köderprüfung. Kein Schlüssel steht irgendwo im Klartext.
  const geheim = { passwort: KOEDER.passwort ?? "", worker: KOEDER.worker ?? "", schluessel: schluessel.secret };
  for (const wert of Object.values(geheim)) expect(wert.length).toBeGreaterThan(16);
  const protokoll = readFileSync(join(AUFZEICHNUNG ?? "", "betrieb.log"), "utf-8");
  expect(protokoll.length).toBeGreaterThan(0);
  const anfragen = zeilen<{ host: string; pfad: string; abfrage: string; bilddaten: boolean; inhalt: string }>("anfragen.jsonl");
  // Abzug der Datenbank als JSON je Zeile. So erscheinen Geometrien als GeoJSON mit Dezimalzahlen.
  const psql = (sql: string) => execFileSync("psql", [DATENBANK, "-At", "-c", sql], { maxBuffer: 512 * 1024 * 1024 }).toString("utf-8");
  const abzug = new Map<string, string>();
  for (const tabelle of psql("select tablename from pg_tables where schemaname = 'public' order by 1").split("\n").filter(Boolean)) {
    abzug.set(tabelle, psql(`select row_to_json(t) from public."${tabelle}" t`));
  }
  for (const [name, wert] of Object.entries(geheim)) {
    expect(protokoll.includes(wert), `${name} im Betriebsprotokoll`).toBe(false);
    expect(anfragen.some((a) => JSON.stringify(a).includes(wert)), `${name} in Anfragen an Attrappen`).toBe(false);
    expect([...abzug].filter(([, text]) => text.includes(wert)).map(([tabelle]) => tabelle), `${name} im Abzug der Datenbank`).toEqual([]);
    const gefunden = antworten.filter((a) => a.text.includes(wert));
    // Der Schlüssel erscheint genau einmal, in der Antwort auf das Anlegen an die Projektleitung.
    const erlaubt = name === "schluessel" ? gefunden.filter((a) => !(a.methode === "POST" && a.url.endsWith("/api/v1/api-keys"))) : gefunden;
    expect(erlaubt.map((a) => a.url), `${name} in Antworten`).toEqual([]);
  }

  // Der genaue Ort steht nur in Fachtabellen, nie im Protokoll oder bei den Attrappen.
  const fundstellen = (text: string) =>
    (text.match(/\d+\.\d{6,}/g) ?? []).some((zahl) => KOEDER_ORT.some((wert) => Math.abs(Number(zahl) - wert) <= 5e-7));
  expect(fundstellen(protokoll), "Köderort im Betriebsprotokoll").toBe(false);
  const extern = anfragen.filter((a) => !LOKAL.has(a.host));
  expect(extern.length).toBeGreaterThan(0);
  expect(extern.filter((a) => fundstellen(`${a.abfrage} ${a.inhalt}`)).map((a) => a.host), "Köderort an Attrappen").toEqual([]);
  expect(extern.filter((a) => a.bilddaten).map((a) => a.host), "Bilddaten an Attrappen").toEqual([]);
  const tabellen = [...abzug].filter(([, text]) => fundstellen(text)).map(([tabelle]) => tabelle);
  // Gegenprobe: Der genaue Ort steht im Foto, die Suche findet ihn also.
  expect(tabellen).toContain("photo");
  expect(tabellen.filter((t) => !FACHTABELLEN.has(t)), "Köderort außerhalb der Fachtabellen").toEqual([]);

  // Netz. Der Betrieb hat nur Verbindungen auf diesem Rechner und zur Testdatenbank aufgebaut.
  // Die Datenbank liegt lokal auf localhost, in compose.test.yml in einem eigenen Container.
  const verbindungen = zeilen<{ host: string; port: number }>("verbindungen.jsonl");
  expect(verbindungen.length).toBeGreaterThan(0);
  const datenbank = new URL(DATENBANK);
  const datenbankPort = Number(datenbank.port || 5432);
  const datenbankAdressen = new Set((await lookup(datenbank.hostname, { all: true })).map((a) => a.address));
  const zurDatenbank = (v: { host: string; port: number }) => datenbankAdressen.has(v.host) && v.port === datenbankPort;
  expect(verbindungen.filter((v) => !LOKAL.has(v.host) && !zurDatenbank(v))).toEqual([]);
  // Ein Proxy auf diesem Rechner führt nach außen. Eine Verbindung dorthin zählt als fremd.
  const proxys = [process.env.HTTPS_PROXY, process.env.https_proxy, process.env.HTTP_PROXY, process.env.http_proxy]
    .filter((wert): wert is string => Boolean(wert))
    .map((wert) => new URL(wert))
    .map((url) => `${url.hostname}:${url.port}`);
  expect(verbindungen.filter((v) => proxys.includes(`${v.host}:${v.port}`))).toEqual([]);

  expect(fremd).toEqual([]);
  expect(fehler).toEqual([]);
});
