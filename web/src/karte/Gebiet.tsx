import { Eraser, FileUp, PenLine, Undo2 } from "lucide-react";
import { useId, useMemo, useState, type ChangeEvent } from "react";
import { Knopf, Meldung } from "../components/Grundbausteine";
import { useSprache } from "../i18n";
import { farbwert, Karte, type KartenEbene, type Umfang } from "./Karte";

export type Flaeche = GeoJSON.Polygon | GeoJSON.MultiPolygon;

/* Umfang einer Geometrie als West, Süd, Ost, Nord. */
export function umfangVon(geometrie: GeoJSON.Geometry | null | undefined): Umfang | null {
  if (!geometrie) return null;
  const punkte: number[][] = [];
  const sammeln = (k: unknown): void => {
    if (Array.isArray(k) && typeof k[0] === "number") punkte.push(k as number[]);
    else if (Array.isArray(k)) k.forEach(sammeln);
  };
  if (geometrie.type === "GeometryCollection") geometrie.geometries.forEach((g) => sammeln("coordinates" in g ? g.coordinates : []));
  else sammeln(geometrie.coordinates);
  if (!punkte.length) return null;
  const x = punkte.map((p) => p[0] ?? 0);
  const y = punkte.map((p) => p[1] ?? 0);
  return [Math.min(...x), Math.min(...y), Math.max(...x), Math.max(...y)];
}

/* Eckpunkte der äußeren Ringe aller Polygone, ohne den wiederholten Schlusspunkt. */
export function eckpunkte(flaeche: Flaeche): number {
  const polygone = flaeche.type === "Polygon" ? [flaeche.coordinates] : flaeche.coordinates;
  return polygone.reduce((summe, ringe) => summe + Math.max((ringe[0]?.length ?? 1) - 1, 0), 0);
}

/* Liest Polygon oder Multipolygon aus GeoJSON (Geometrie, Feature oder Sammlung). */
export function flaecheAus(text: string): Flaeche | null {
  let daten: unknown;
  try {
    daten = JSON.parse(text);
  } catch {
    return null;
  }
  const polygone: GeoJSON.Position[][][] = [];
  const nehmen = (g: unknown): void => {
    if (!g || typeof g !== "object") return;
    const objekt = g as { type?: string; coordinates?: unknown; geometry?: unknown; features?: unknown[] };
    if (objekt.type === "Polygon") polygone.push(objekt.coordinates as GeoJSON.Position[][]);
    else if (objekt.type === "MultiPolygon") polygone.push(...(objekt.coordinates as GeoJSON.Position[][][]));
    else if (objekt.type === "Feature") nehmen(objekt.geometry);
    else if (objekt.type === "FeatureCollection") (objekt.features ?? []).forEach(nehmen);
  };
  nehmen(daten);
  if (!polygone.length) return null;
  return polygone.length === 1 && polygone[0]
    ? { type: "Polygon", coordinates: polygone[0] }
    : { type: "MultiPolygon", coordinates: polygone };
}

/*
 * Gebiet zeichnen oder laden. Jeder Klick setzt einen Eckpunkt, „Fläche schließen“ beendet die
 * Fläche. Gleichwertig ohne Maus ist das Laden einer GeoJSON-Datei.
 */
export function GebietWahl({
  wert,
  aendern,
  zusatz = [],
}: {
  wert: Flaeche | null;
  aendern: (flaeche: Flaeche | null) => void;
  zusatz?: KartenEbene[];
}) {
  const { t, zahl } = useSprache();
  const dateiId = useId();
  const [punkte, setzePunkte] = useState<[number, number][]>([]);
  const [zeichnet, setzeZeichnet] = useState(false);
  const [fehler, setzeFehler] = useState<string | null>(null);
  const [umfang, setzeUmfang] = useState<Umfang | null>(() => umfangVon(wert));

  const ebenen = useMemo<KartenEbene[]>(() => {
    const akzent = farbwert("akzent", "#2a4d80");
    const linie: GeoJSON.Feature = {
      type: "Feature",
      properties: {},
      geometry: { type: "LineString", coordinates: punkte },
    };
    const ecken: GeoJSON.FeatureCollection = {
      type: "FeatureCollection",
      features: punkte.map((p) => ({ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: p } })),
    };
    const gebiet: GeoJSON.FeatureCollection = {
      type: "FeatureCollection",
      features: wert ? [{ type: "Feature", properties: {}, geometry: wert }] : [],
    };
    return [
      { id: "gebiet", art: "flaechen", daten: gebiet, farbe: akzent, deckkraft: 0.12 },
      ...zusatz,
      { id: "skizze", art: "linie", daten: linie, farbe: akzent, gestrichelt: true },
      { id: "ecken", art: "punkte", daten: ecken, farbe: akzent },
    ];
  }, [punkte, wert, zusatz]);

  const schliessen = () => {
    const erster = punkte[0];
    if (punkte.length < 3 || !erster) return;
    const flaeche: Flaeche = { type: "Polygon", coordinates: [[...punkte, erster]] };
    setzePunkte([]);
    setzeZeichnet(false);
    aendern(flaeche);
  };

  const laden = async (ereignis: ChangeEvent<HTMLInputElement>) => {
    const datei = ereignis.target.files?.[0];
    ereignis.target.value = "";
    if (!datei) return;
    const flaeche = flaecheAus(await datei.text());
    if (!flaeche) {
      setzeFehler(t("gebiet.ungueltig"));
      return;
    }
    setzeFehler(null);
    setzePunkte([]);
    setzeZeichnet(false);
    aendern(flaeche);
    setzeUmfang(umfangVon(flaeche));
  };

  const ecken = wert ? eckpunkte(wert) : 0;
  return (
    <div className="gebiet">
      <Karte
        beschriftung={t("gebiet.karte")}
        ebenen={ebenen}
        umfang={umfang}
        hoehe={440}
        zeiger={zeichnet ? "crosshair" : null}
        beiKlick={(ort) => {
          if (zeichnet) setzePunkte((alt) => [...alt, [ort.lng, ort.lat]]);
        }}
        werkzeuge={
          <div className="karten-werkzeuge">
            {zeichnet ? (
              <>
                <Knopf art="haupt" groesse="klein" onClick={schliessen} disabled={punkte.length < 3}>
                  {t("gebiet.schliessen")}
                </Knopf>
                <Knopf
                  art="zweit"
                  groesse="klein"
                  symbol={<Undo2 aria-hidden="true" />}
                  onClick={() => setzePunkte((alt) => alt.slice(0, -1))}
                  disabled={!punkte.length}
                >
                  {t("gebiet.zurueck")}
                </Knopf>
              </>
            ) : (
              <Knopf
                art="zweit"
                groesse="klein"
                symbol={<PenLine aria-hidden="true" />}
                onClick={() => {
                  setzeZeichnet(true);
                  setzePunkte([]);
                }}
              >
                {wert ? t("gebiet.neuZeichnen") : t("gebiet.zeichnen")}
              </Knopf>
            )}
          </div>
        }
      />
      <div className="gebiet-leiste">
        <p className="gebiet-stand" aria-live="polite">
          {zeichnet
            ? t("gebiet.zeichnetHinweis", { anzahl: punkte.length })
            : wert
              ? t("gebiet.gesetzt", { anzahl: zahl(ecken) })
              : t("gebiet.leer")}
        </p>
        <input
          id={dateiId}
          className="nur-vorleser datei-wahl"
          type="file"
          accept=".geojson,.json,application/geo+json,application/json"
          onChange={(e) => void laden(e)}
        />
        <label className="knopf" data-art="zweit" data-groesse="klein" htmlFor={dateiId}>
          <FileUp aria-hidden="true" />
          {t("gebiet.laden")}
        </label>
        {wert && (
          <Knopf art="leise" groesse="klein" symbol={<Eraser aria-hidden="true" />} onClick={() => aendern(null)}>
            {t("gebiet.entfernen")}
          </Knopf>
        )}
      </div>
      {fehler && <Meldung art="fehler">{fehler}</Meldung>}
    </div>
  );
}
