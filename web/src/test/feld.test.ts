import type { Position } from "geojson";
import { describe, expect, it } from "vitest";
import { abstaende, zuordnung, type Flaechen } from "../feld/geo";
import {
  bewerten,
  faellig,
  formular,
  LAENGSTE_WARTEZEIT_MS,
  ortFuerAufnahme,
  wartezeit,
  type Auftrag,
} from "../feld/warteschlange";

/* Quadrat mit Kantenlänge in Metern, Südwestecke um Meter nach Osten und Norden verschoben. */
const BREITE = 51.34;
const LAENGE = 12.37;
const GRAD_NORD = 1 / 111_195;
const GRAD_OST = 1 / (111_195 * Math.cos((BREITE * Math.PI) / 180));

function ring(ost: number, nord: number, kante: number): Position[] {
  const x0 = LAENGE + ost * GRAD_OST;
  const y0 = BREITE + nord * GRAD_NORD;
  const x1 = x0 + kante * GRAD_OST;
  const y1 = y0 + kante * GRAD_NORD;
  return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]];
}

function quadrat(id: string, code: string, ost: number, nord: number, kante = 2): Flaechen["features"][number] {
  return {
    type: "Feature",
    id,
    geometry: { type: "Polygon", coordinates: [ring(ost, nord, kante)] },
    properties: { code, area_m2: kante * kante, origin: "PLAN", photos: 0 },
  };
}

const FLAECHEN: Flaechen = {
  type: "FeatureCollection",
  features: [quadrat("a", "P1", 0, 0), quadrat("b", "P2", 20, 0), quadrat("c", "P3", 26, 0)],
};

function ort(ost: number, nord: number, genauigkeit: number | null = null) {
  return { lat: BREITE + nord * GRAD_NORD, lon: LAENGE + ost * GRAD_OST, genauigkeit };
}

describe("Lage zu den Probeflächen", () => {
  it("misst Abstände in Metern und erkennt einen Ort in der Fläche", () => {
    const liste = abstaende(FLAECHEN, ort(1, 1));
    expect(liste[0]).toMatchObject({ code: "P1", meter: 0 });
    expect(liste[1]?.code).toBe("P2");
    expect(liste[1]?.meter).toBeCloseTo(19, 0);
    expect(zuordnung(liste, 5)).toEqual({ art: "darin", flaeche: liste[0] });
  });

  it("ordnet im Puffer der Genauigkeit zu, höchstens 30 m", () => {
    const nah = abstaende(FLAECHEN, ort(5, 1));
    expect(nah[0]?.meter).toBeCloseTo(3, 1);
    expect(zuordnung(nah, 5)).toMatchObject({ art: "puffer", flaeche: { code: "P1" }, mehrdeutig: false });
    expect(zuordnung(nah, 2)).toMatchObject({ art: "ausserhalb", naechste: { code: "P1" } });
    const weit = abstaende(FLAECHEN, ort(-40, 1));
    expect(zuordnung(weit, 500)).toMatchObject({ art: "ausserhalb" });
    expect(zuordnung(weit, null)).toMatchObject({ art: "ausserhalb", naechste: { code: "P1" } });
  });

  it("meldet Mehrdeutigkeit wie der Server", () => {
    const zwischen = abstaende(FLAECHEN, ort(24.5, 1));
    expect(zuordnung(zwischen, 10)).toMatchObject({ art: "puffer", flaeche: { code: "P3" }, mehrdeutig: true });
    // In genau einer Fläche gilt sie, auch wenn eine andere im Puffer liegt.
    const innen = abstaende(FLAECHEN, ort(27, 1));
    expect(zuordnung(innen, 10)).toMatchObject({ art: "darin", flaeche: { code: "P3" } });
    expect(zuordnung([], 10)).toEqual({ art: "ausserhalb", naechste: null });
  });

  it("rechnet Multipolygone und Löcher", () => {
    const loch = ring(4, 4, 2).reverse();
    const mit: Flaechen = {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          id: "m",
          geometry: { type: "MultiPolygon", coordinates: [[ring(0, 0, 10), loch], [ring(50, 0, 2)]] },
          properties: { code: "M", area_m2: 100, origin: "IMPORT", photos: 0 },
        },
      ],
    };
    expect(abstaende(mit, ort(2, 2))[0]?.meter).toBe(0);
    expect(abstaende(mit, ort(5, 5))[0]?.meter).toBeCloseTo(1, 1);
    expect(abstaende(mit, ort(51, 1))[0]?.meter).toBe(0);
  });
});

function auftrag(werte: Partial<Auftrag> = {}): Auftrag {
  return {
    id: "a1",
    kontoId: "k1",
    projektId: "p1",
    erhebungId: "e1",
    erhebungName: "Mahd",
    datei: new Blob(["x"], { type: "image/jpeg" }),
    name: "feld.jpg",
    aufgenommen: "2026-06-14T10:00:00.000Z",
    ort: null,
    flaecheId: null,
    lizenz: "CC-BY-4.0",
    urheber: "Team",
    zustand: "wartet",
    versuche: 0,
    naechsterVersuch: 0,
    meldung: null,
    ...werte,
  };
}

describe("Warteschlange", () => {
  it("wiederholt bei fehlender Antwort, Überlast und Serverfehlern, sonst nicht", () => {
    expect(bewerten(201, null)).toBe("fertig");
    for (const status of [0, 408, 429, 500, 502, 503, 504]) expect(bewerten(status, null)).toBe("wiederholen");
    expect(bewerten(409, "idempotenz_laeuft")).toBe("wiederholen");
    expect(bewerten(409, "erhebung_abgeschlossen")).toBe("fehler");
    expect(bewerten(401, "anmeldung")).toBe("anmeldung");
    expect(bewerten(403, "csrf")).toBe("fehler");
    expect(bewerten(413, "datei_zu_gross")).toBe("fehler");
    expect(bewerten(422, "eingabe_ungueltig")).toBe("fehler");
  });

  it("verdoppelt die Wartezeit bis höchstens zwei Minuten", () => {
    expect([1, 2, 3, 4, 5, 6].map(wartezeit)).toEqual([2_000, 4_000, 8_000, 16_000, 32_000, 64_000]);
    expect(wartezeit(7)).toBe(LAENGSTE_WARTEZEIT_MS);
    expect(wartezeit(40)).toBe(LAENGSTE_WARTEZEIT_MS);
  });

  it("nimmt nur fällige, wartende Aufnahmen des angemeldeten Kontos, die älteste zuerst", () => {
    const liste = [
      auftrag({ id: "spaet", aufgenommen: "2026-06-14T10:05:00Z" }),
      auftrag({ id: "frueh", aufgenommen: "2026-06-14T09:00:00Z" }),
      auftrag({ id: "spaeter-dran", naechsterVersuch: 5_000 }),
      auftrag({ id: "fehler", zustand: "fehler" }),
      auftrag({ id: "fremd", kontoId: "k2" }),
    ];
    expect(faellig(liste, "k1", 1_000).map((a) => a.id)).toEqual(["frueh", "spaet"]);
    expect(faellig(liste, "k1", 6_000).map((a) => a.id)).toContain("spaeter-dran");
  });

  it("übernimmt nur einen frischen Ort und schickt ihn mit Genauigkeit", () => {
    const frisch = { lat: 51.34, lon: 12.37, genauigkeit: 6, zeit: "2026-06-14T10:00:00.000Z" };
    const jetzt = Date.parse("2026-06-14T10:01:00.000Z");
    expect(ortFuerAufnahme(frisch, jetzt)).toEqual(frisch);
    expect(ortFuerAufnahme(frisch, jetzt + 120_000)).toBeNull();
    expect(ortFuerAufnahme(null, jetzt)).toBeNull();
    const form = formular(auftrag({ ort: frisch, flaecheId: "f1" }));
    expect(form.get("lat")).toBe("51.34");
    expect(form.get("lon")).toBe("12.37");
    expect(form.get("location_accuracy_m")).toBe("6");
    expect(form.get("plot_id")).toBe("f1");
    expect(form.get("survey_id")).toBe("e1");
    expect(form.get("creator")).toBe("Team");
    const ohne = formular(auftrag());
    expect(ohne.has("lat")).toBe(false);
    expect(ohne.has("plot_id")).toBe(false);
  });
});
