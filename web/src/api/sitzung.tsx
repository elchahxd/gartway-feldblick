import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, type ReactNode } from "react";
import { kontoMerken, kontoVergessen } from "../feld/konto";
import { api, ApiFehler, setzeCsrf } from "./client";

export type Rolle = "CONTRIBUTOR" | "REVIEWER" | "MANAGER" | "ADMIN";

export interface Konto {
  id: string;
  email: string;
  display_name: string;
  language: string;
  roles: Rolle[];
  via: string;
  csrf_token: string | null;
}

export interface Verweis {
  text: string;
  url: string;
}

/* Zweite Grundkarte für Ausschnitte außerhalb des Gebiets der ersten. */
export interface Weltkarte {
  kind: "style" | "raster";
  url: string;
  maxzoom: number;
  attribution: string;
  attribution_en: string;
  attribution_links: Verweis[];
  attribution_links_en: Verweis[];
}

export interface Grundkarte {
  enabled: boolean;
  style_url: string;
  attribution: string;
  attribution_links: Verweis[];
  /* Name für den Hinweis außerhalb des Gebiets, null bei einer eigenen Grundkarte. */
  name: string | null;
  coverage: "welt" | "deutschland" | "eigene";
  /* null, solange der Dienst nicht freigegeben ist. Der Browser kennt dann nicht einmal die Adresse. */
  world: Weltkarte | null;
}

export interface Abdeckung {
  region: "deutschland" | "eigene";
  geometry: GeoJSON.MultiPolygon;
}

export interface Instanz {
  instance_name: string;
  logo_svg: string | null;
  accent_color: string;
  banner_text: string | null;
  banner_text_en: string | null;
  languages: string[];
  basemap: Grundkarte;
  offline: boolean;
  services_off: string[];
}

/* Text des Hinweisbands in der Sprache der Oberfläche, die deutsche Fassung gilt als Rückfall. */
export function bandText(instanz: Instanz | undefined, sprache: string): string | null {
  if (!instanz) return null;
  return (sprache === "en" ? instanz.banner_text_en : null) || instanz.banner_text;
}

interface SitzungsWert {
  konto: Konto | null;
  laedt: boolean;
  /* Der Server war nicht erreichbar, ob eine Sitzung besteht, ist offen. */
  offline: boolean;
  anmelden: (email: string, passwort: string) => Promise<void>;
  abmelden: () => Promise<void>;
  hatRolle: (rolle: Rolle) => boolean;
}

const Kontext = createContext<SitzungsWert | null>(null);

/* Jedes bestätigte Konto wird für den Feldmodus gemerkt. Ohne Verbindung sieht er so nur die
 * Aufnahmen des Kontos, das zuletzt angemeldet war. */
async function ladeKonto(): Promise<Konto | null> {
  const konto = await api<Konto | null>("/api/v1/interface/session");
  setzeCsrf(konto?.csrf_token ?? null);
  if (konto) kontoMerken(konto.id, konto.display_name);
  return konto;
}

export function SitzungsAnbieter({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const abfrage = useQuery({ queryKey: ["konto"], queryFn: ladeKonto, staleTime: 60_000 });
  const anmelden = useCallback(
    async (email: string, passwort: string) => {
      const konto = await api<Konto>("/api/v1/auth/login", {
        methode: "POST",
        body: { email, password: passwort },
      });
      setzeCsrf(konto.csrf_token);
      kontoMerken(konto.id, konto.display_name);
      client.setQueryData(["konto"], konto);
    },
    [client],
  );
  const abmelden = useCallback(async () => {
    try {
      await api<null>("/api/v1/auth/logout", { methode: "POST" });
    } finally {
      setzeCsrf(null);
      // Aufnahmen im Feldmodus bleiben im Gerät, sichtbar nur nach erneuter Anmeldung ihres Kontos.
      kontoVergessen();
      client.removeQueries({ predicate: (abfrage) => abfrage.queryKey[0] !== "konto" });
      client.setQueryData(["konto"], null);
    }
  }, [client]);
  const konto = abfrage.data ?? null;
  const hatRolle = useCallback((rolle: Rolle) => konto?.roles.includes(rolle) ?? false, [konto]);
  const offline =
    abfrage.fetchStatus === "paused" || (abfrage.error instanceof ApiFehler && abfrage.error.status === 0);
  return (
    <Kontext.Provider value={{ konto, laedt: abfrage.isPending, offline, anmelden, abmelden, hatRolle }}>
      {children}
    </Kontext.Provider>
  );
}

export function useSitzung(): SitzungsWert {
  const wert = useContext(Kontext);
  if (!wert) throw new Error("SitzungsAnbieter fehlt");
  return wert;
}

/* Kontrast nach WCAG zwischen zwei Farben im Format #rrggbb. */
export function kontrast(a: string, b: string): number {
  const hell = (hex: string) => {
    const kanal = (i: number) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * kanal(1) + 0.7152 * kanal(3) + 0.0722 * kanal(5);
  };
  const x = Math.max(hell(a), hell(b));
  const y = Math.min(hell(a), hell(b));
  return (x + 0.05) / (y + 0.05);
}

/* Setzt die Akzentfarbe der Instanz und wählt die lesbarere Schriftfarbe darauf. */
export function wendeAkzentAn(farbe: string): void {
  if (!/^#[0-9a-fA-F]{6}$/.test(farbe)) return;
  const wurzel = document.documentElement.style;
  wurzel.setProperty("--akzent", farbe);
  const weiss = kontrast(farbe, "#ffffff");
  const dunkel = kontrast(farbe, "#161a18");
  wurzel.setProperty("--akzent-text", weiss >= dunkel ? "#ffffff" : "#161a18");
}

/* Gebiet der Grundkarte. Es ändert sich nur mit der Konfiguration des Servers. */
export function useAbdeckung(noetig: boolean) {
  return useQuery({
    queryKey: ["instanz", "abdeckung"],
    queryFn: () => api<Abdeckung | null>("/api/v1/interface/basemap-coverage"),
    enabled: noetig,
    staleTime: 60 * 60_000,
  });
}

export function useInstanz() {
  const abfrage = useQuery({
    queryKey: ["instanz"],
    queryFn: () => api<Instanz>("/api/v1/interface/instance"),
    staleTime: 5 * 60_000,
  });
  useEffect(() => {
    if (abfrage.data) {
      wendeAkzentAn(abfrage.data.accent_color);
      document.title = abfrage.data.instance_name;
    }
  }, [abfrage.data]);
  return abfrage;
}
