/*
 * Das zuletzt angemeldete Konto des Feldmodus im lokalen Speicher. Ohne Verbindung gilt es für
 * neue Aufnahmen und bestimmt, welche Aufnahmen der Warteschlange sichtbar sind. Abmelden
 * entfernt es, die Aufnahmen bleiben ihrem Konto zugeordnet im Gerät.
 */

const SCHLUESSEL = "feldblick.feld.konto";

export function letztesKonto(): { id: string | null; name: string } {
  try {
    const wert = JSON.parse(window.localStorage.getItem(SCHLUESSEL) ?? "null") as { id?: string; name?: string } | null;
    return { id: wert?.id ?? null, name: wert?.name ?? "" };
  } catch {
    return { id: null, name: "" };
  }
}

export function kontoMerken(id: string, name: string): void {
  try {
    window.localStorage.setItem(SCHLUESSEL, JSON.stringify({ id, name }));
  } catch {
    /* Ohne Speicher gilt das Konto nur, solange die Seite offen ist. */
  }
}

export function kontoVergessen(): void {
  try {
    window.localStorage.removeItem(SCHLUESSEL);
  } catch {
    /* Ohne Speicher ist nichts gemerkt. */
  }
}
