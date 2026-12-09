/*
 * Lage eines Kartenausschnitts zum Gebiet, das die Grundkarte abdeckt. Liegt der Ausschnitt
 * nicht ganz im Gebiet, zeigt die Karte einen Hinweis oder die zweite Grundkarte, damit nie
 * eine leere Fläche ohne Erklärung erscheint.
 */

export type Rechteck = [west: number, sued: number, ost: number, nord: number];
export type Gebiet = GeoJSON.Polygon | GeoJSON.MultiPolygon;
export type Lage = "innen" | "teilweise" | "ausserhalb";

type Ring = GeoJSON.Position[];

/* Schneidet die Strecke von a nach b das Rechteck oder liegt sie darin (Liang und Barsky). */
function beruehrt(a: GeoJSON.Position, b: GeoJSON.Position, [west, sued, ost, nord]: Rechteck): boolean {
  const ax = a[0] ?? 0;
  const ay = a[1] ?? 0;
  const dx = (b[0] ?? 0) - ax;
  const dy = (b[1] ?? 0) - ay;
  const richtung = [-dx, dx, -dy, dy];
  const abstand = [ax - west, ost - ax, ay - sued, nord - ay];
  let von = 0;
  let bis = 1;
  for (let i = 0; i < 4; i += 1) {
    const p = richtung[i] ?? 0;
    const q = abstand[i] ?? 0;
    if (p === 0) {
      if (q < 0) return false;
      continue;
    }
    const r = q / p;
    if (p < 0) {
      if (r > bis) return false;
      if (r > von) von = r;
    } else {
      if (r < von) return false;
      if (r < bis) bis = r;
    }
  }
  return true;
}

function imRing(x: number, y: number, ring: Ring): boolean {
  let innen = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
    const xi = ring[i]?.[0] ?? 0;
    const yi = ring[i]?.[1] ?? 0;
    const xj = ring[j]?.[0] ?? 0;
    const yj = ring[j]?.[1] ?? 0;
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) innen = !innen;
  }
  return innen;
}

function polygone(gebiet: Gebiet): Ring[][] {
  return gebiet.type === "Polygon" ? [gebiet.coordinates] : gebiet.coordinates;
}

/* Rückt einen Ausschnitt auf einer Wiederholung der Weltkarte in den Bereich von −180 bis 180. */
function normal([west, sued, ost, nord]: Rechteck): Rechteck {
  const mitte = (west + ost) / 2;
  const versatz = Math.floor((mitte + 180) / 360) * 360;
  return [west - versatz, sued, ost - versatz, nord];
}

export function lage(ausschnitt: Rechteck, gebiet: Gebiet): Lage {
  const rechteck = normal(ausschnitt);
  const flaechen = polygone(gebiet);
  for (const ringe of flaechen) {
    for (const ring of ringe) {
      for (let i = 1; i < ring.length; i += 1) {
        const a = ring[i - 1];
        const b = ring[i];
        if (a && b && beruehrt(a, b, rechteck)) return "teilweise";
      }
    }
  }
  // Keine Grenze läuft durch den Ausschnitt. Er liegt also ganz in einer Fläche oder ganz
  // außerhalb, und ein Punkt entscheidet für alle.
  const x = (rechteck[0] + rechteck[2]) / 2;
  const y = (rechteck[1] + rechteck[3]) / 2;
  for (const [aussen, ...loecher] of flaechen) {
    if (aussen && imRing(x, y, aussen) && !loecher.some((loch) => imRing(x, y, loch))) return "innen";
  }
  return "ausserhalb";
}

/* Der Ausschnitt braucht eine Erklärung oder die zweite Grundkarte. Ohne Gebiet gilt keine Grenze. */
export function nichtAbgedeckt(ausschnitt: Rechteck | null | undefined, gebiet: Gebiet | null | undefined): boolean {
  if (!ausschnitt || !gebiet) return false;
  return lage(ausschnitt, gebiet) !== "innen";
}
