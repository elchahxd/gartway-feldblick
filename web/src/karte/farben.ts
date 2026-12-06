import { farbwert } from "./Karte";

/* Datenfarben nach Okabe-Ito für die Klassen von ESA WorldCover, Zuordnung fest je Wert. */
export const LANDFARBE: Record<number, string> = {
  10: "daten-3",
  20: "daten-2",
  30: "daten-7",
  40: "daten-4",
  50: "daten-6",
  80: "daten-1",
  90: "daten-5",
};

export function datenfarbe(name: string): string {
  return farbwert(name, "#84908a");
}

export function landfarbe(code: number): string {
  const name = LANDFARBE[code];
  return name ? datenfarbe(name) : farbwert("grau-300", "#aab2ae");
}
