import { useEffect } from "react";

/*
 * Macht den Feldmodus installierbar und ohne Verbindung startbar. Manifest und Service Worker
 * gelten nur für Seiten unter /feld/. Der Service Worker liegt unter /feld-sw.js, sein
 * Geltungsbereich ist ausdrücklich auf /feld/ beschränkt, die übrigen Seiten bleiben unberührt.
 */

export const BEREICH = "/feld/";
const SERVICE_WORKER = "/feld-sw.js";
const MANIFEST = "/feld.webmanifest";

function kopfeintrag(art: "link" | "meta", werte: Record<string, string>): HTMLElement {
  const element = document.createElement(art);
  for (const [name, wert] of Object.entries(werte)) element.setAttribute(name, wert);
  document.head.appendChild(element);
  return element;
}

/* Meldet dem Service Worker die geladenen Dateien der Oberfläche, damit er sie vorhält. */
async function vorhalten(): Promise<void> {
  const anmeldung = await navigator.serviceWorker.ready;
  const adressen = performance
    .getEntriesByType("resource")
    .map((eintrag) => eintrag.name)
    .filter((adresse) => new URL(adresse).origin === location.origin && new URL(adresse).pathname.startsWith("/assets/"));
  anmeldung.active?.postMessage({ art: "vorhalten", adressen });
}

export function useFeldInstallation(): void {
  useEffect(() => {
    const eintraege = [
      kopfeintrag("link", { rel: "manifest", href: MANIFEST }),
      kopfeintrag("meta", { name: "theme-color", content: "#1f3a2e" }),
      kopfeintrag("link", { rel: "apple-touch-icon", href: "/feld-192.png" }),
    ];
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker
        .register(SERVICE_WORKER, { scope: BEREICH })
        .then(() => vorhalten())
        .catch((fehler: unknown) => console.error("Service Worker des Feldmodus", fehler));
    }
    return () => eintraege.forEach((e) => e.remove());
  }, []);
}
