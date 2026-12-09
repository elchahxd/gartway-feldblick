import { describe, expect, it } from "vitest";
import {
  HOECHSTENS,
  KANTE_MITTEL,
  KLEINSTE_KANTE,
  luftbilderImAusschnitt,
  type Ausschnitt,
  type Luftbildumriss,
} from "../karte/luftbilder";

/* Umriss eines Luftbilds mit der Kante `grad` um die Mitte, die Ecken in der Reihenfolge des
   Bildes: oben links, oben rechts, unten rechts, unten links. */
function umriss(id: string, lon: number, lat: number, grad = 0.0004): Luftbildumriss {
  const h = grad / 2;
  const ring = [
    [lon - h, lat + h],
    [lon + h, lat + h],
    [lon + h, lat - h],
    [lon - h, lat - h],
    [lon - h, lat + h],
  ];
  return { type: "Feature", properties: { id, file_name: `${id}.tif` }, geometry: { type: "Polygon", coordinates: [ring] } };
}

/* Ausschnitt um einen Punkt, so breit wie eine Karte mit 1000 Pixeln auf dieser Zoomstufe. */
function ausschnitt(lon: number, lat: number, zoom: number): Ausschnitt {
  const halb = (1000 / ((512 * 2 ** zoom) / 360)) / 2;
  return { umfang: [lon - halb, lat - halb, lon + halb, lat + halb], zoom };
}

describe("Luftbilder im Ausschnitt der Karte", () => {
  const bild = umriss("a", -119.73, 37.11);

  it("legt die Vorschau mit den Ecken in der Reihenfolge des Bildes auf die Karte", () => {
    const [treffer] = luftbilderImAusschnitt([bild], ausschnitt(-119.73, 37.11, 17));
    expect(treffer?.id).toBe("a");
    expect(treffer?.url).toBe("/api/v1/photos/a/image/klein");
    expect(treffer?.ecken).toEqual(bild.geometry.coordinates[0]?.slice(0, 4));
    // Oben links liegt im Nordwesten, unten rechts im Südosten.
    expect(treffer?.ecken[0][0]).toBeLessThan(treffer?.ecken[2][0] ?? NaN);
    expect(treffer?.ecken[0][1]).toBeGreaterThan(treffer?.ecken[2][1] ?? NaN);
  });

  it("lädt nichts, solange die Karte keinen Ausschnitt gemeldet hat", () => {
    expect(luftbilderImAusschnitt([bild], null)).toEqual([]);
  });

  it("lässt Luftbilder außerhalb des Ausschnitts aus", () => {
    expect(luftbilderImAusschnitt([bild], ausschnitt(-119.6, 37.11, 17))).toEqual([]);
    expect(luftbilderImAusschnitt([bild], ausschnitt(-119.73, 37.3, 17))).toEqual([]);
  });

  it("zeigt in der Übersicht nur den Umriss und lädt die Vorschau erst ab einer lesbaren Größe", () => {
    // Bei Stufe 12 ist das Bild mit 0,0004 Grad Kante etwa 2 Pixel breit, bei Stufe 16 etwa 37.
    expect(luftbilderImAusschnitt([bild], ausschnitt(-119.73, 37.11, 12))).toEqual([]);
    expect(luftbilderImAusschnitt([bild], ausschnitt(-119.73, 37.11, 16))).toHaveLength(1);
    const kante = (zoom: number) => (0.0004 * 512 * 2 ** zoom) / 360;
    expect(kante(12)).toBeLessThan(KLEINSTE_KANTE);
    expect(kante(16)).toBeGreaterThan(KLEINSTE_KANTE);
  });

  it("nimmt die mittlere Vorschau, sobald das Bild groß erscheint", () => {
    const zoom = 21;
    expect(((0.0004 * 512 * 2 ** zoom) / 360) * 1).toBeGreaterThan(KANTE_MITTEL);
    const [treffer] = luftbilderImAusschnitt([bild], ausschnitt(-119.73, 37.11, zoom));
    expect(treffer?.url).toBe("/api/v1/photos/a/image/mittel");
  });

  it("begrenzt die Zahl der Vorschaubilder und behält die nächsten zur Mitte", () => {
    const viele = Array.from({ length: 60 }, (_, i) => umriss(`b${String(i).padStart(2, "0")}`, -119.73 + i * 0.0005, 37.11));
    // Ein breiter Ausschnitt, in dem alle 60 liegen. Bei Stufe 16 ist keines mehr zu klein.
    const sicht: Ausschnitt = { umfang: [-119.74, 37.1, -119.69, 37.12], zoom: 16 };
    const alle = luftbilderImAusschnitt(viele, sicht, 100);
    expect(alle).toHaveLength(60);
    const treffer = luftbilderImAusschnitt(viele, sicht);
    expect(treffer).toHaveLength(HOECHSTENS);
    const nummern = treffer.map((t) => Number(t.id.slice(1)));
    // Die Mitte des Ausschnitts liegt bei -119,715, also beim Bild mit der Nummer 30.
    expect(Math.min(...nummern)).toBeGreaterThanOrEqual(30 - HOECHSTENS / 2 - 1);
    expect(Math.max(...nummern)).toBeLessThanOrEqual(30 + HOECHSTENS / 2 + 1);
  });

  it("liefert beim Verschieben dieselbe Auswahl in derselben Reihenfolge", () => {
    const drei = [umriss("c", -119.7302, 37.11), umriss("a", -119.73, 37.11), umriss("b", -119.7298, 37.11)];
    const links = luftbilderImAusschnitt(drei, ausschnitt(-119.7303, 37.11, 17));
    const rechts = luftbilderImAusschnitt(drei, ausschnitt(-119.7297, 37.11, 17));
    expect(links.map((t) => t.id)).toEqual(["a", "b", "c"]);
    expect(JSON.stringify(links)).toBe(JSON.stringify(rechts));
  });

  it("übergeht Umrisse ohne vier gültige Ecken", () => {
    const kaputt: Luftbildumriss = {
      type: "Feature",
      properties: { id: "x", file_name: "x.tif" },
      geometry: { type: "Polygon", coordinates: [[[1, 2], [3, 4]]] },
    };
    expect(luftbilderImAusschnitt([kaputt], { umfang: [-180, -85, 180, 85], zoom: 20 })).toEqual([]);
  });
});
