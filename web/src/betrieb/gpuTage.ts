/* Tage des GPU-Verlaufs in der Abrechnungszone Europe/Berlin, unabhängig von der Zeitzone des Browsers. */

export const ABRECHNUNGSZONE = "Europe/Berlin";

const TAG = new Intl.DateTimeFormat("en-CA", { timeZone: ABRECHNUNGSZONE, year: "numeric", month: "2-digit", day: "2-digit" });

export interface Tageswerte {
  stunden: number;
  kosten: number;
  sitzungen: number;
}

export interface VerlaufSitzung {
  requested_at: string;
  stopped_at: string | null;
  cost_eur: number;
}

/* Tag eines Zeitpunkts als JJJJ-MM-TT in Europe/Berlin. */
export function tagSchluessel(zeit: Date | number): string {
  const teile = Object.fromEntries(TAG.formatToParts(zeit).map((t) => [t.type, t.value]));
  return `${teile.year}-${teile.month}-${teile.day}`;
}

/*
 * Die letzten `anzahl` Tage bis einschließlich heute mit Stunden, Kosten und Zahl der Sitzungen.
 * Eine Sitzung zählt am Tag ihrer Startanforderung.
 */
export function tagesreihe(sitzungen: VerlaufSitzung[], jetzt: string, anzahl = 90): [string, Tageswerte][] {
  const ende = Date.parse(jetzt);
  const [jahr, monat, tag] = tagSchluessel(ende).split("-").map(Number) as [number, number, number];
  const tage = new Map<string, Tageswerte>();
  for (let i = anzahl - 1; i >= 0; i -= 1) {
    // Reine Kalenderrechnung in UTC, die Zeitzone spielt hier keine Rolle mehr.
    tage.set(new Date(Date.UTC(jahr, monat - 1, tag - i)).toISOString().slice(0, 10), { stunden: 0, kosten: 0, sitzungen: 0 });
  }
  for (const s of sitzungen) {
    const beginn = Date.parse(s.requested_at);
    const eintrag = tage.get(tagSchluessel(beginn));
    if (!eintrag) continue;
    const schluss = s.stopped_at ? Date.parse(s.stopped_at) : ende;
    eintrag.stunden += Math.max(0, schluss - beginn) / 3_600_000;
    eintrag.kosten += s.cost_eur;
    eintrag.sitzungen += 1;
  }
  return [...tage.entries()];
}
