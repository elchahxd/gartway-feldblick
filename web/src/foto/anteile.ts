/*
 * Rundet Anteile auf ganze Prozent nach dem Verfahren der größten Reste. Die gerundeten Werte
 * ergeben zusammen die gerundete Summe der Anteile, bei vollständiger Aufteilung also 100.
 */
export function ganzeProzente<K>(anteile: readonly (readonly [K, number])[]): Map<K, number> {
  const roh = anteile.map(([k, w]) => ({ k, w: Math.max(0, w) * 100 }));
  const ergebnis = new Map(roh.map(({ k, w }) => [k, Math.floor(w)]));
  const ziel = Math.round(roh.reduce((s, { w }) => s + w, 0));
  const rest = Math.max(0, ziel - [...ergebnis.values()].reduce((s, w) => s + w, 0));
  [...roh].sort((a, b) => (b.w % 1) - (a.w % 1)).slice(0, rest).forEach(({ k }) => ergebnis.set(k, (ergebnis.get(k) ?? 0) + 1));
  return ergebnis;
}
