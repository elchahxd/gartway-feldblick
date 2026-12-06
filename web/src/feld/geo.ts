import type { FeatureCollection, MultiPolygon, Polygon, Position } from "geojson";

/*
 * Lage des Standorts zu den Probeflächen einer Erhebung. Gerechnet wird in einer Ebene um den
 * Standort, das reicht für Abstände bis zu einigen Kilometern auf wenige Dezimeter. Die Regeln
 * folgen der Zuordnung des Servers (feldblick.surveys.assign), damit die Anzeige vor dem Upload
 * dasselbe erwartet, was der Server danach festlegt.
 */

export interface Ort {
  lat: number;
  lon: number;
  /* Radius in Metern, in dem der wahre Ort mit hoher Wahrscheinlichkeit liegt. */
  genauigkeit: number | null;
}

export interface FlaechenAngaben {
  code: string;
  area_m2: number;
  origin: string;
  photos: number;
}

export type Flaechen = FeatureCollection<Polygon | MultiPolygon, FlaechenAngaben>;

export interface Abstand {
  id: string;
  code: string;
  /* 0, wenn der Ort in der Fläche liegt. */
  meter: number;
}

export type Zuordnung =
  | { art: "darin"; flaeche: Abstand }
  | { art: "puffer"; flaeche: Abstand; mehrdeutig: boolean }
  | { art: "ausserhalb"; naechste: Abstand | null };

/* Größter Puffer aus der Ortsgenauigkeit wie auf dem Server (MAX_BUFFER_M). */
export const GROESSTER_PUFFER_M = 30;
const ERDRADIUS_M = 6_371_008.8;

type Punkt = [number, number];

function ebene(ort: Ort): (p: Position) => Punkt {
  const rad = Math.PI / 180;
  const breite = Math.cos(ort.lat * rad);
  return (p) => [((p[0] ?? 0) - ort.lon) * rad * ERDRADIUS_M * breite, ((p[1] ?? 0) - ort.lat) * rad * ERDRADIUS_M];
}

/* Abstand des Nullpunkts zur Strecke von a nach b. */
function streckenabstand(a: Punkt, b: Punkt): number {
  const [dx, dy] = [b[0] - a[0], b[1] - a[1]];
  const laenge = dx * dx + dy * dy;
  const t = laenge === 0 ? 0 : Math.max(0, Math.min(1, -(a[0] * dx + a[1] * dy) / laenge));
  return Math.hypot(a[0] + t * dx, a[1] + t * dy);
}

/* Strahlprobe vom Nullpunkt nach rechts, ungerade Zahl von Schnitten heißt innen. */
function enthaeltNullpunkt(ring: Punkt[]): boolean {
  let innen = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i] as Punkt;
    const [xj, yj] = ring[j] as Punkt;
    if (yi > 0 !== yj > 0 && 0 < ((xj - xi) * -yi) / (yj - yi) + xi) innen = !innen;
  }
  return innen;
}

function polygonAbstand(ringe: Punkt[][]): number {
  const [aussen, ...loecher] = ringe;
  if (!aussen) return Infinity;
  if (enthaeltNullpunkt(aussen) && !loecher.some(enthaeltNullpunkt)) return 0;
  let kleinster = Infinity;
  for (const ring of ringe) {
    for (let i = 0; i + 1 < ring.length; i += 1) {
      kleinster = Math.min(kleinster, streckenabstand(ring[i] as Punkt, ring[i + 1] as Punkt));
    }
  }
  return kleinster;
}

/* Alle Probeflächen mit Abstand zum Ort, die nächste zuerst, bei Gleichstand nach Kennung. */
export function abstaende(flaechen: Flaechen, ort: Ort): Abstand[] {
  const nach = ebene(ort);
  return flaechen.features
    .map((f) => {
      const polygone = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
      const meter = Math.min(...polygone.map((p) => polygonAbstand(p.map((ring) => ring.map(nach)))));
      return { id: String(f.id), code: f.properties.code, meter };
    })
    .sort((a, b) => a.meter - b.meter || a.code.localeCompare(b.code));
}

/* Erwartete Zuordnung eines Fotos an diesem Ort, nach denselben Regeln wie auf dem Server. */
export function zuordnung(liste: Abstand[], genauigkeit: number | null): Zuordnung {
  const [erste] = liste;
  if (!erste) return { art: "ausserhalb", naechste: null };
  const puffer = Math.min(genauigkeit ?? 0, GROESSTER_PUFFER_M);
  const darin = liste.filter((a) => a.meter === 0);
  if (darin.length === 1) return { art: "darin", flaeche: erste };
  const imPuffer = liste.filter((a) => a.meter <= puffer);
  if (imPuffer.length) return { art: "puffer", flaeche: erste, mehrdeutig: imPuffer.length > 1 };
  return { art: "ausserhalb", naechste: erste };
}
