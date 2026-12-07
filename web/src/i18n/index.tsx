import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { de, type Schluessel } from "./de";
import { en } from "./en";

export type Sprache = "de" | "en";
const KATALOGE = { de, en } as const;
const SPEICHER = "feldblick.sprache";

type Werte = Record<string, string | number>;

export interface Uebersetzung {
  sprache: Sprache;
  setzeSprache: (sprache: Sprache) => void;
  t: (schluessel: Schluessel, werte?: Werte) => string;
  zahl: (wert: number, stellen?: number) => string;
  prozent: (wert: number, stellen?: number) => string;
  datum: (wert: string | Date) => string;
  zeit: (wert: string | Date) => string;
  datumZeit: (wert: string | Date) => string;
}

const Kontext = createContext<Uebersetzung | null>(null);

function ersetze(text: string, werte?: Werte): string {
  if (!werte) return text;
  return text.replace(/\{(\w+)\}/g, (_, name: string) =>
    name in werte ? String(werte[name]) : `{${name}}`,
  );
}

/* Ein reines Datum wie „2026-06-01“ ist ein Kalendertag und gilt in jeder Zeitzone für diesen Tag.
   Zeitpunkte mit Uhrzeit bleiben Zeitpunkte. */
export function datumAus(wert: string): Date {
  const tag = /^(\d{4})-(\d{2})-(\d{2})$/.exec(wert);
  if (!tag) return new Date(wert);
  return new Date(Number(tag[1]), Number(tag[2]) - 1, Number(tag[3]));
}

function gespeicherteSprache(): Sprache {
  try {
    const wert = window.localStorage.getItem(SPEICHER);
    if (wert === "de" || wert === "en") return wert;
  } catch {
    /* Ohne Speicher gilt Deutsch, bis eine Sprache gewählt wird. */
  }
  return "de";
}

export function uebersetzungFuer(sprache: Sprache, setzeSprache: (s: Sprache) => void): Uebersetzung {
  const katalog: Record<string, string | undefined> = KATALOGE[sprache];
  const andere: Record<string, string | undefined> = KATALOGE[sprache === "de" ? "en" : "de"];
  const gebiet = sprache === "de" ? "de-DE" : "en-GB";
  const zahlen = new Map<number, Intl.NumberFormat>();
  const zahlFormat = (stellen: number) => {
    let format = zahlen.get(stellen);
    if (!format) {
      format = new Intl.NumberFormat(gebiet, {
        minimumFractionDigits: stellen,
        maximumFractionDigits: stellen,
      });
      zahlen.set(stellen, format);
    }
    return format;
  };
  const datumFormat = new Intl.DateTimeFormat(gebiet, { dateStyle: "medium" });
  const zeitFormat = new Intl.DateTimeFormat(gebiet, { timeStyle: "short" });
  const beidesFormat = new Intl.DateTimeFormat(gebiet, { dateStyle: "medium", timeStyle: "short" });
  const alsDatum = (wert: string | Date) => (typeof wert === "string" ? datumAus(wert) : wert);
  return {
    sprache,
    setzeSprache,
    // Fehlt ein Text, gilt die andere Sprache und zuletzt der Schlüssel selbst.
    t: (schluessel, werte) => ersetze(katalog[schluessel] ?? andere[schluessel] ?? schluessel, werte),
    zahl: (wert, stellen = 0) => zahlFormat(stellen).format(wert),
    prozent: (wert, stellen = 0) => {
      const format = new Intl.NumberFormat(gebiet, {
        style: "percent",
        minimumFractionDigits: stellen,
        maximumFractionDigits: stellen,
      });
      // Gerundet sähen fast sichere Werte wie Gewissheit aus und kleine wie null.
      const schritt = 10 ** -(stellen + 2);
      if (wert > 1 - schritt / 2 && wert < 1) return `> ${format.format(1 - schritt)}`;
      if (wert > 0 && wert < schritt / 2) return `< ${format.format(schritt)}`;
      return format.format(wert);
    },
    datum: (wert) => datumFormat.format(alsDatum(wert)),
    zeit: (wert) => zeitFormat.format(alsDatum(wert)),
    datumZeit: (wert) => beidesFormat.format(alsDatum(wert)),
  };
}

export function SprachAnbieter({ children, start }: { children: ReactNode; start?: Sprache }) {
  const [sprache, setzeZustand] = useState<Sprache>(() => start ?? gespeicherteSprache());
  const setzeSprache = useCallback((neu: Sprache) => {
    setzeZustand(neu);
    try {
      window.localStorage.setItem(SPEICHER, neu);
    } catch {
      /* Die Wahl gilt dann nur für diese Sitzung. */
    }
    document.documentElement.lang = neu;
  }, []);
  const wert = useMemo(() => uebersetzungFuer(sprache, setzeSprache), [sprache, setzeSprache]);
  return <Kontext.Provider value={wert}>{children}</Kontext.Provider>;
}

export function useSprache(): Uebersetzung {
  const wert = useContext(Kontext);
  if (!wert) throw new Error("SprachAnbieter fehlt");
  return wert;
}

export type { Schluessel };
