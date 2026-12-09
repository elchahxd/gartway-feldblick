/*
 * Georeferenzierte Luftbilder als Bilder auf der Karte. Die Karte lädt nur Vorschaubilder, die im
 * Ausschnitt liegen und groß genug erscheinen, und höchstens eine feste Zahl zugleich. So bleibt
 * auch eine Erhebung mit vielen Luftbildern leicht, und die Umrisse zeigen den Rest.
 */

export type Ecke = [number, number];

export interface Kartenbild {
  id: string;
  url: string;
  /** Ecken des Bildes als Länge und Breite: oben links, oben rechts, unten rechts, unten links. */
  ecken: [Ecke, Ecke, Ecke, Ecke];
}

export interface Ausschnitt {
  /** Westen, Süden, Osten, Norden. */
  umfang: [number, number, number, number];
  zoom: number;
}

export type Luftbildumriss = GeoJSON.Feature<GeoJSON.Polygon, { id: string; file_name: string }>;

/** Unter dieser Kantenlänge in Pixeln zeigt die Karte nur den Umriss. */
export const KLEINSTE_KANTE = 24;
/** Über dieser Kantenlänge lädt die Karte die mittlere statt der kleinen Vorschau. */
export const KANTE_MITTEL = 480;
/** So viele Vorschaubilder liegen höchstens zugleich auf der Karte. */
export const HOECHSTENS = 24;

function eckenVon(umriss: Luftbildumriss): [Ecke, Ecke, Ecke, Ecke] | null {
  const ring = umriss.geometry.coordinates[0] ?? [];
  const ecken = ring.slice(0, 4).map((p) => [p[0], p[1]]);
  if (ecken.length < 4 || ecken.some((e) => !Number.isFinite(e[0]) || !Number.isFinite(e[1]))) return null;
  return ecken as [Ecke, Ecke, Ecke, Ecke];
}

/* Pixel je Grad Länge bei Kacheln mit 512 Pixeln, der Zählung der Zoomstufen von MapLibre. */
function pixelJeGrad(zoom: number): number {
  return (512 * 2 ** zoom) / 360;
}

/** Vorschaubilder der Luftbilder, die im Ausschnitt liegen, die nächsten zur Mitte zuerst. */
export function luftbilderImAusschnitt(
  umrisse: Luftbildumriss[],
  ausschnitt: Ausschnitt | null,
  hoechstens = HOECHSTENS,
): Kartenbild[] {
  if (!ausschnitt) return [];
  const [west, sued, ost, nord] = ausschnitt.umfang;
  const mitte: Ecke = [(west + ost) / 2, (sued + nord) / 2];
  const jeGrad = pixelJeGrad(ausschnitt.zoom);
  const treffer: { bild: Kartenbild; abstand: number }[] = [];
  for (const umriss of umrisse) {
    const ecken = eckenVon(umriss);
    if (!ecken) continue;
    const laengen = ecken.map((e) => e[0]);
    const breiten = ecken.map((e) => e[1]);
    const w = Math.min(...laengen);
    const o = Math.max(...laengen);
    const s = Math.min(...breiten);
    const n = Math.max(...breiten);
    if (o < west || w > ost || n < sued || s > nord) continue;
    const breite = (s + n) / 2;
    const kante = Math.max((o - w) * jeGrad, ((n - s) * jeGrad) / Math.max(Math.cos((breite * Math.PI) / 180), 0.01));
    if (kante < KLEINSTE_KANTE) continue;
    const groesse = kante > KANTE_MITTEL ? "mittel" : "klein";
    treffer.push({
      bild: { id: umriss.properties.id, url: `/api/v1/photos/${umriss.properties.id}/image/${groesse}`, ecken },
      abstand: Math.hypot((w + o) / 2 - mitte[0], breite - mitte[1]),
    });
  }
  treffer.sort((a, b) => a.abstand - b.abstand);
  // Nach Kennung geordnet bleibt die Auswahl beim Verschieben gleich, solange sich nichts ändert.
  return treffer
    .slice(0, hoechstens)
    .map((t) => t.bild)
    .sort((a, b) => a.id.localeCompare(b.id));
}
