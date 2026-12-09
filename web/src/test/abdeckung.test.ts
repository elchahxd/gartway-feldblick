// @vitest-environment node
/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { lage, nichtAbgedeckt, type Gebiet, type Rechteck } from "../karte/abdeckung";

const UMRISS = JSON.parse(
  readFileSync(new URL("../../../app/src/feldblick/geo/daten/basemap-de.geojson", import.meta.url), "utf8"),
) as GeoJSON.Feature<GeoJSON.MultiPolygon>;
const DEUTSCHLAND = UMRISS.geometry;

/* Gebiete und Fotoorte der drei Erhebungen der Demo aus dem Manifest. */
const DEMO = JSON.parse(readFileSync(new URL("../../../daten/demo/manifest.json", import.meta.url), "utf8")) as {
  erhebungen: { schluessel: string; gebiet: [number, number][] | null }[];
  fotos: { erhebung: string; ort: { lat: number; lon: number } | null }[];
};

function umfang(schluessel: string): Rechteck {
  const erhebung = DEMO.erhebungen.find((e) => e.schluessel === schluessel);
  const punkte: [number, number][] = [
    ...(erhebung?.gebiet ?? []),
    ...DEMO.fotos.filter((f) => f.erhebung === schluessel && f.ort).map((f): [number, number] => [f.ort?.lon ?? 0, f.ort?.lat ?? 0]),
  ];
  const x = punkte.map((p) => p[0]);
  const y = punkte.map((p) => p[1]);
  return [Math.min(...x), Math.min(...y), Math.max(...x), Math.max(...y)];
}

function um(lon: number, lat: number, halb: number): Rechteck {
  return [lon - halb, lat - halb, lon + halb, lat + halb];
}

const QUADRAT: Gebiet = {
  type: "Polygon",
  coordinates: [
    [
      [0, 0],
      [10, 0],
      [10, 10],
      [0, 10],
      [0, 0],
    ],
    [
      [4, 4],
      [6, 4],
      [6, 6],
      [4, 6],
      [4, 4],
    ],
  ],
};

describe("Lage eines Ausschnitts zum Gebiet der Grundkarte", () => {
  it("unterscheidet innen, teilweise und außerhalb", () => {
    expect(lage([1, 1, 3, 3], QUADRAT)).toBe("innen");
    expect(lage([8, 8, 12, 12], QUADRAT)).toBe("teilweise");
    expect(lage([20, 20, 30, 30], QUADRAT)).toBe("ausserhalb");
  });

  it("zählt ein Loch im Gebiet nicht zur Abdeckung", () => {
    expect(lage([4.5, 4.5, 5.5, 5.5], QUADRAT)).toBe("ausserhalb");
    expect(lage([3, 3, 5, 5], QUADRAT)).toBe("teilweise");
    // Der Ausschnitt umschließt das Loch ganz, ohne dass eine Ecke darin liegt.
    expect(lage([3, 3, 7, 7], QUADRAT)).toBe("teilweise");
  });

  it("erkennt einen Ausschnitt, der das ganze Gebiet umschließt", () => {
    expect(lage([-5, -5, 15, 15], QUADRAT)).toBe("teilweise");
  });

  it("erkennt eine Grenze, die den Ausschnitt ohne Eckpunkt darin durchquert", () => {
    // Schmaler Streifen quer über das Quadrat: keine Ecke des Gebiets liegt im Ausschnitt und
    // keine Ecke des Ausschnitts im Gebiet.
    expect(lage([-2, 2, 12, 3], QUADRAT)).toBe("teilweise");
  });

  it("prüft jede Fläche eines Multipolygons", () => {
    const zwei: Gebiet = {
      type: "MultiPolygon",
      coordinates: [QUADRAT.coordinates.slice(0, 1), [[[20, 20], [22, 20], [22, 22], [20, 22], [20, 20]]]],
    };
    expect(lage([20.5, 20.5, 21.5, 21.5], zwei)).toBe("innen");
    expect(lage([12, 12, 18, 18], zwei)).toBe("ausserhalb");
  });

  it("rechnet einen Ausschnitt auf einer Wiederholung der Weltkarte zurück", () => {
    expect(lage([361, 1, 363, 3], QUADRAT)).toBe("innen");
    expect(lage([-359, 1, -357, 3], QUADRAT)).toBe("innen");
  });

  it("braucht ohne Gebiet oder ohne Ausschnitt keine Erklärung", () => {
    expect(nichtAbgedeckt([20, 20, 30, 30], null)).toBe(false);
    expect(nichtAbgedeckt(null, QUADRAT)).toBe(false);
    expect(nichtAbgedeckt([20, 20, 30, 30], QUADRAT)).toBe(true);
    expect(nichtAbgedeckt([1, 1, 3, 3], QUADRAT)).toBe(false);
  });
});

describe("Gebiet von basemap.de", () => {
  it("deckt die Erhebung bei Leipzig ab, die bei Eindhoven und San Joaquin nicht", () => {
    expect(lage(umfang("saum"), DEUTSCHLAND)).toBe("innen");
    expect(lage(um(5.45, 51.45, 0.02), DEUTSCHLAND)).toBe("ausserhalb");
    expect(lage(umfang("bluehflaeche"), DEUTSCHLAND)).toBe("ausserhalb");
    expect(lage(umfang("kronen"), DEUTSCHLAND)).toBe("ausserhalb");
  });

  it("zählt Küstenmeer, Inseln und den deutschen Teil des Bodensees dazu", () => {
    expect(lage(um(7.89, 54.18, 0.01), DEUTSCHLAND)).toBe("innen"); // Helgoland
    expect(lage(um(8.31, 54.91, 0.01), DEUTSCHLAND)).toBe("innen"); // Sylt
    expect(lage(um(13.4, 54.4, 0.05), DEUTSCHLAND)).toBe("innen"); // Rügen
    expect(lage(um(9.18, 47.68, 0.004), DEUTSCHLAND)).toBe("innen"); // Konstanz nördlich des Rheins
    expect(lage(um(9.45, 47.63, 0.01), DEUTSCHLAND)).toBe("innen"); // Bodensee vor Friedrichshafen
  });

  it("meldet Ausschnitte über die Grenze als teilweise abgedeckt", () => {
    expect(lage([5.9, 50.7, 6.2, 50.85], DEUTSCHLAND)).toBe("teilweise"); // Aachen und Vaals
    expect(lage([12.9, 47.7, 13.1, 47.85], DEUTSCHLAND)).toBe("teilweise"); // Salzburg und Freilassing
    expect(lage([-10, 35, 30, 60], DEUTSCHLAND)).toBe("teilweise"); // Europa
  });

  it("liegt in den Nachbarländern außerhalb", () => {
    expect(lage(um(4.9, 52.37, 0.05), DEUTSCHLAND)).toBe("ausserhalb"); // Amsterdam
    expect(lage(um(16.37, 48.21, 0.05), DEUTSCHLAND)).toBe("ausserhalb"); // Wien
    expect(lage(um(8.54, 47.37, 0.05), DEUTSCHLAND)).toBe("ausserhalb"); // Zürich
    expect(lage(um(14.55, 53.43, 0.03), DEUTSCHLAND)).toBe("ausserhalb"); // Stettin
  });
});
