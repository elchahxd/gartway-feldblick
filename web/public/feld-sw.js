/*
 * Service Worker des Feldmodus. Er gilt nur für Seiten unter /feld/ und hält dafür zwei Dinge
 * vor: die Startseite der Oberfläche und die Dateien unter /assets/. Damit öffnet der Feldmodus
 * auch ohne Verbindung. Anfragen an die Schnittstelle gehen nie durch einen Zwischenspeicher.
 *
 * Die Startseite kommt zuerst aus dem Netz und nur ohne Antwort aus dem Speicher, so bleibt sie
 * aktuell. Dateien unter /assets/ tragen eine Prüfsumme im Namen und ändern sich nie. Ändert sich
 * die Startseite, wird der Speicher der Dateien geleert und neu gefüllt.
 */

const VERSION = "feldblick-feld-1";
const SCHALE = `${VERSION}-schale`;
const DATEIEN = `${VERSION}-dateien`;
const START = "/feld/";
// Ohne Antwort aus dem Netz nach dieser Zeit kommt die Startseite aus dem Speicher.
const NETZ_WARTEN_MS = 5000;

self.addEventListener("install", (ereignis) => {
  ereignis.waitUntil(
    caches
      .open(SCHALE)
      .then((speicher) => speicher.add(new Request(START, { cache: "reload" })))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (ereignis) => {
  ereignis.waitUntil(
    caches
      .keys()
      .then((namen) => Promise.all(namen.filter((n) => !n.startsWith(`${VERSION}-`)).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

function istDatei(adresse) {
  return adresse.origin === self.location.origin && adresse.pathname.startsWith("/assets/");
}

self.addEventListener("message", (ereignis) => {
  const daten = ereignis.data;
  if (!daten || daten.art !== "vorhalten" || !Array.isArray(daten.adressen)) return;
  const adressen = daten.adressen.map((a) => new URL(a, self.location.origin)).filter(istDatei);
  ereignis.waitUntil(
    caches.open(DATEIEN).then(async (speicher) => {
      for (const adresse of adressen) {
        if (!(await speicher.match(adresse))) await speicher.add(adresse).catch(() => undefined);
      }
    }),
  );
});

async function schaleAblegen(antwort) {
  const speicher = await caches.open(SCHALE);
  const alt = await speicher.match(START);
  const text = await antwort.clone().text();
  if (alt && (await alt.text()) !== text) await caches.delete(DATEIEN);
  await speicher.put(START, antwort);
}

async function seite(ereignis) {
  const netz = fetch(ereignis.request).then(async (antwort) => {
    if (antwort.ok && antwort.type === "basic") await schaleAblegen(antwort.clone());
    return antwort;
  });
  ereignis.waitUntil(netz.catch(() => undefined));
  const gespeichert = await caches.match(START, { cacheName: SCHALE });
  if (!gespeichert) return netz;
  const frist = new Promise((erfuellt) => setTimeout(() => erfuellt(gespeichert), NETZ_WARTEN_MS));
  return Promise.race([netz.catch(() => gespeichert), frist]);
}

async function datei(anfrage) {
  const speicher = await caches.open(DATEIEN);
  const gespeichert = await speicher.match(anfrage);
  if (gespeichert) return gespeichert;
  const antwort = await fetch(anfrage);
  if (antwort.ok) await speicher.put(anfrage, antwort.clone());
  return antwort;
}

self.addEventListener("fetch", (ereignis) => {
  const anfrage = ereignis.request;
  if (anfrage.method !== "GET") return;
  const adresse = new URL(anfrage.url);
  if (adresse.origin !== self.location.origin) return;
  if (anfrage.mode === "navigate" && adresse.pathname.startsWith(START)) {
    ereignis.respondWith(seite(ereignis));
  } else if (istDatei(adresse)) {
    ereignis.respondWith(datei(anfrage));
  }
});
