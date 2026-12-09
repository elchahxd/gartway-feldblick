import * as maplibregl from "maplibre-gl";
import type {
  ExpressionSpecification,
  GeoJSONSource,
  ImageSource,
  LngLat,
  Map as Kartenobjekt,
  MapLayerMouseEvent,
  MapMouseEvent,
  StyleSpecification,
} from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { Protocol } from "pmtiles";
import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Info } from "lucide-react";
import { useAbdeckung, useInstanz, type Grundkarte, type Verweis, type Weltkarte } from "../api/sitzung";
import { Kartenrahmen } from "../components/Rahmen";
import { useSprache } from "../i18n";
import { nichtAbgedeckt, type Gebiet } from "./abdeckung";
import { Buendelwahl, type Wahleintrag } from "./Buendelwahl";
import type { Kartenbild } from "./luftbilder";
import { umschliesst } from "./ortsunsicherheit";
import { symbolBild, type KartenSymbol } from "./symbole";

/*
 * Karte mit MapLibre GL. Die Grundkarte kommt aus den Einstellungen der Instanz (Stildatei,
 * auch mit pmtiles://-Quellen). Ist sie abgeschaltet oder nicht erreichbar, bleibt eine leere
 * Fläche, und die Fachebenen erscheinen trotzdem. Bündel werden als Schaltflächen gezeigt,
 * damit sie ohne Schriftdateien der Grundkarte beschriftet und mit der Tastatur bedienbar sind.
 * Gebündelt wird bis zur höchsten Zoomstufe. Punkte am selben Ort bleiben so auf jeder Stufe ein
 * Bündel, und ein Bündel, das sich durch Zoomen nicht teilen lässt, öffnet eine Auswahl.
 *
 * Die Grundkarte deckt oft nur ein Gebiet ab, basemap.de etwa nur Deutschland. Liegt der
 * Ausschnitt nicht ganz darin, wechselt die Karte auf die zweite Grundkarte, wenn deren Dienst
 * freigegeben ist. Sonst erklärt ein Hinweis in der Karte die leere Fläche.
 */

/* Höchste Zoomstufe der Karte. Gebündelte Quellen bündeln bis zu dieser Stufe. */
export const HOECHSTE_STUFE = 22;

/* Abstand der Auswahl eines Bündels zum Kartenrand und ihre kleinste Höhe in Pixeln. */
const WAHL_RAND = 8;
const WAHL_MINDESTHOEHE = 144;

let pmtilesAngemeldet = false;

/* Worker von MapLibre aus dem eigenen Paket und das Protokoll pmtiles:// einmal anmelden. */
function pmtilesAnmelden(): void {
  if (pmtilesAngemeldet) return;
  maplibregl.setWorkerUrl(workerUrl);
  maplibregl.addProtocol("pmtiles", new Protocol().tile);
  pmtilesAngemeldet = true;
}

export const LEERE_KARTE: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: "grund", type: "background", paint: { "background-color": "#eef0ee" } }],
};

/* Welche Grundkarte die Karte gerade zeigt. */
type Unterlage = "grund" | "welt" | "leer";

/* Die zweite Grundkarte gilt außerhalb des Gebiets der ersten, die erste sonst, solange sie
   freigegeben und erreichbar ist. */
export function unterlage(grund: Grundkarte, aussen: boolean, gescheitert: ReadonlySet<Unterlage>): Unterlage {
  if (aussen && grund.world && !gescheitert.has("welt")) return "welt";
  if (grund.enabled && grund.style_url && !gescheitert.has("grund")) return "grund";
  return "leer";
}

function weltStil(welt: Weltkarte): StyleSpecification | string {
  if (welt.kind === "style") return welt.url;
  return {
    version: 8,
    sources: { welt: { type: "raster", tiles: [welt.url], tileSize: 256, maxzoom: welt.maxzoom } },
    layers: [
      { id: "grund", type: "background", paint: { "background-color": "#eef0ee" } },
      { id: "welt", type: "raster", source: "welt" },
    ],
  };
}

function stilFuer(grund: Grundkarte, welche: Unterlage): StyleSpecification | string {
  if (welche === "welt" && grund.world) return weltStil(grund.world);
  if (welche === "grund") return grund.style_url;
  return LEERE_KARTE;
}

/* Namensnennung mit den Verweisen, die der Lizenzgeber verlangt. */
function Namensnennung({ text, verweise }: { text: string; verweise: Verweis[] }) {
  const teile: ReactNode[] = [];
  let rest = text;
  verweise.forEach((verweis, index) => {
    const stelle = rest.indexOf(verweis.text);
    if (stelle < 0) return;
    teile.push(
      <Fragment key={index}>
        {rest.slice(0, stelle)}
        <a href={verweis.url} target="_blank" rel="noreferrer noopener">
          {verweis.text}
        </a>
      </Fragment>,
    );
    rest = rest.slice(stelle + verweis.text.length);
  });
  return (
    <>
      {teile}
      {rest}
    </>
  );
}

export type Farbe = string | ExpressionSpecification;

interface EbeneBasis {
  id: string;
  sichtbar?: boolean;
  deckkraft?: number;
}

/* Bilder, die lagerichtig auf der Karte liegen, etwa die Vorschau georeferenzierter Luftbilder. */
export interface BildEbene extends EbeneBasis {
  art: "bilder";
  bilder: Kartenbild[];
}

export interface MerkmalEbene extends EbeneBasis {
  art: "punkte" | "flaechen" | "linie";
  daten: GeoJSON.FeatureCollection | GeoJSON.Feature;
  farbe: Farbe;
  rand?: Farbe;
  buendeln?: boolean;
  gestrichelt?: boolean;
  klickbar?: boolean;
  radius?: number | ExpressionSpecification;
  /** Breite des hellen Rings um Punkte in Pixeln. */
  randbreite?: number;
  /** Punkte als Symbole mit Form und Farbe. Der Ausdruck wählt den Namen eines Bildes. */
  symbole?: { ausdruck: ExpressionSpecification; bilder: Record<string, KartenSymbol> };
  /** Eigenschaft, deren Wert neben jedem Punkt steht, etwa die Kennung einer Probefläche. */
  etikett?: string;
  /** Eintrag eines Merkmals in der Auswahl eines Bündels, das sich durch Zoomen nicht teilen lässt. */
  wahl?: (eigenschaften: Record<string, unknown>) => Wahleintrag;
}

export type KartenEbene = MerkmalEbene | BildEbene;

function mitMerkmalen(ebene: KartenEbene): ebene is MerkmalEbene {
  return ebene.art !== "bilder";
}

export type Umfang = [number, number, number, number];

/* Liest eine Gestaltungsgröße, damit die Karte dieselben Farben nutzt wie die Oberfläche. */
export function farbwert(name: string, rueckfall: string): string {
  if (typeof window === "undefined") return rueckfall;
  const wert = getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
  return wert || rueckfall;
}

function schichten(ebene: KartenEbene): string[] {
  if (ebene.art === "bilder") return ebene.bilder.map((bild) => `${ebene.id}-${bild.id}`);
  if (ebene.art === "flaechen") return [`${ebene.id}-flaeche`, `${ebene.id}-rand`];
  if (ebene.art === "linie") return [`${ebene.id}-linie`];
  return [`${ebene.id}-punkt`];
}

/* Legt Bilder an, tauscht die Vorschau gegen eine andere Größe und entfernt, was nicht mehr im
   Ausschnitt liegt. Neue Bilder kommen unter die Schicht `davor`, damit die Reihenfolge der
   Ebenen auch dann stimmt, wenn Bilder erst beim Verschieben der Karte hinzukommen. */
function bilderAbgleichen(karte: Kartenobjekt, ebene: BildEbene, davor: string | undefined): void {
  const gewollt = new Set(schichten(ebene));
  const vorsatz = `${ebene.id}-`;
  for (const schicht of karte.getLayersOrder()) {
    if (!schicht.startsWith(vorsatz) || gewollt.has(schicht) || karte.getLayer(schicht)?.type !== "raster") continue;
    karte.removeLayer(schicht);
    karte.removeSource(schicht);
  }
  for (const bild of ebene.bilder) {
    const kennung = `${ebene.id}-${bild.id}`;
    const quelle = karte.getSource(kennung) as ImageSource | undefined;
    if (!quelle) {
      karte.addSource(kennung, { type: "image", url: bild.url, coordinates: bild.ecken });
      karte.addLayer({ id: kennung, type: "raster", source: kennung, paint: { "raster-fade-duration": 0 } }, davor);
    } else if (quelle.url !== bild.url) {
      quelle.updateImage({ url: bild.url, coordinates: bild.ecken });
    }
    karte.setPaintProperty(kennung, "raster-opacity", ebene.deckkraft ?? 1);
    karte.setLayoutProperty(kennung, "visibility", ebene.sichtbar === false ? "none" : "visible");
  }
}

function anlegen(karte: Kartenobjekt, ebene: MerkmalEbene): void {
  karte.addSource(ebene.id, {
    type: "geojson",
    data: ebene.daten,
    // Die Quelle reicht eine Stufe über die höchste der Karte, damit auch dort noch gebündelt wird.
    ...(ebene.buendeln ? { cluster: true, clusterRadius: 44, clusterMaxZoom: HOECHSTE_STUFE, maxzoom: HOECHSTE_STUFE + 1 } : {}),
  });
  const weiss = farbwert("grau-0", "#ffffff");
  if (ebene.art === "flaechen") {
    karte.addLayer({
      id: `${ebene.id}-flaeche`,
      type: "fill",
      source: ebene.id,
      paint: { "fill-color": ebene.farbe, "fill-opacity": ebene.deckkraft ?? 0.2 },
    });
    karte.addLayer({
      id: `${ebene.id}-rand`,
      type: "line",
      source: ebene.id,
      paint: {
        "line-color": ebene.rand ?? ebene.farbe,
        "line-width": 1.5,
        ...(ebene.gestrichelt ? { "line-dasharray": [3, 2] } : {}),
      },
    });
  } else if (ebene.art === "linie") {
    karte.addLayer({
      id: `${ebene.id}-linie`,
      type: "line",
      source: ebene.id,
      paint: {
        "line-color": ebene.farbe,
        "line-width": 2,
        ...(ebene.gestrichelt ? { "line-dasharray": [2, 2] } : {}),
      },
    });
  } else if (ebene.symbole) {
    for (const [name, symbol] of Object.entries(ebene.symbole.bilder)) {
      const bild = karte.hasImage(name) ? null : symbolBild(symbol, weiss);
      if (bild) karte.addImage(name, bild, { pixelRatio: 2 });
    }
    karte.addLayer({
      id: `${ebene.id}-punkt`,
      type: "symbol",
      source: ebene.id,
      filter: ["!", ["has", "point_count"]],
      layout: { "icon-image": ebene.symbole.ausdruck, "icon-allow-overlap": true, "icon-ignore-placement": true },
    });
  } else {
    karte.addLayer({
      id: `${ebene.id}-punkt`,
      type: "circle",
      source: ebene.id,
      filter: ["!", ["has", "point_count"]],
      paint: {
        "circle-radius": ebene.radius ?? 6,
        "circle-color": ebene.farbe,
        "circle-stroke-color": ebene.rand ?? weiss,
        "circle-stroke-width": ebene.randbreite ?? 2,
      },
    });
  }
}

/* `stand` merkt je Quelle die zuletzt gesetzten Daten. Unveränderte Daten setzt der Abgleich nicht
   neu, damit ein Regler oder ein neues Bild die Bündel nicht neu rechnen lässt. */
function aktualisieren(
  karte: Kartenobjekt,
  ebene: KartenEbene,
  davor: string | undefined,
  stand: Map<string, MerkmalEbene["daten"]>,
): void {
  if (ebene.art === "bilder") {
    bilderAbgleichen(karte, ebene, davor);
    return;
  }
  const quelle = karte.getSource(ebene.id) as GeoJSONSource | undefined;
  if (!quelle) {
    anlegen(karte, ebene);
    stand.set(ebene.id, ebene.daten);
  } else {
    if (stand.get(ebene.id) !== ebene.daten) {
      quelle.setData(ebene.daten);
      stand.set(ebene.id, ebene.daten);
    }
    if (ebene.art === "flaechen") {
      karte.setPaintProperty(`${ebene.id}-flaeche`, "fill-color", ebene.farbe);
      karte.setPaintProperty(`${ebene.id}-flaeche`, "fill-opacity", ebene.deckkraft ?? 0.2);
      karte.setPaintProperty(`${ebene.id}-rand`, "line-color", ebene.rand ?? ebene.farbe);
    } else if (ebene.art === "punkte" && ebene.symbole) {
      karte.setLayoutProperty(`${ebene.id}-punkt`, "icon-image", ebene.symbole.ausdruck);
    } else if (ebene.art === "punkte") {
      karte.setPaintProperty(`${ebene.id}-punkt`, "circle-color", ebene.farbe);
    } else {
      karte.setPaintProperty(`${ebene.id}-linie`, "line-color", ebene.farbe);
    }
  }
  for (const schicht of schichten(ebene)) {
    karte.setLayoutProperty(schicht, "visibility", ebene.sichtbar === false ? "none" : "visible");
  }
}

/* Heller Schleier über der Grundkarte. Die Fachebenen kommen danach und liegen darüber. */
function schleier(karte: Kartenobjekt): void {
  if (karte.getLayer("schleier")) return;
  const weiss = farbwert("grau-0", "#ffffff");
  karte.addLayer({ id: "schleier", type: "background", paint: { "background-color": weiss, "background-opacity": 0.55 } });
}

interface Buendel {
  marke: maplibregl.Marker;
  knopf: HTMLButtonElement;
  ebene: string;
  nummer: number;
  anzahl: number;
  ort: [number, number];
  /** Lässt sich das Bündel durch Zoomen teilen. Steht erst nach der Antwort der Quelle fest. */
  teilbar: boolean | null;
}

/* Offene Auswahl eines Bündels: sein Ort und die Schlüssel seiner Merkmale. */
interface Wahl {
  ebene: string;
  ort: [number, number];
  /** Abstand der Auswahl vom Ort in Pixeln, damit sie das Bündel nicht verdeckt. */
  abstand: number;
  schluessel: string[];
}

function merkmaleVon(ebene: MerkmalEbene): GeoJSON.Feature[] {
  return ebene.daten.type === "FeatureCollection" ? ebene.daten.features : [ebene.daten];
}

export function Karte({
  beschriftung,
  ebenen,
  umfang,
  quellen = [],
  hoehe = 480,
  werkzeuge,
  zeiger,
  beiKlick,
  beiMerkmal,
  beiAusschnitt,
  kinder,
  gedaempft = false,
  markiert,
  blick,
}: {
  beschriftung: string;
  ebenen: KartenEbene[];
  umfang?: Umfang | null;
  quellen?: string[];
  hoehe?: number | string;
  werkzeuge?: ReactNode;
  zeiger?: "crosshair" | null;
  beiKlick?: (ort: LngLat) => void;
  beiMerkmal?: (ebene: string, merkmal: Record<string, unknown>) => void;
  beiAusschnitt?: (umfang: Umfang, zoom: number) => void;
  kinder?: ReactNode;
  /** Hellt die Grundkarte auf, damit kleine Karten ihre Fachebenen lesbar zeigen. */
  gedaempft?: boolean;
  /** Schlüssel des gewählten Merkmals, in der Auswahl eines Bündels hervorgehoben. */
  markiert?: string | null;
  /** Umfang, den die Karte zeigen soll. Liegt er schon ganz im Ausschnitt, bleibt die Karte stehen. */
  blick?: Umfang | null;
}) {
  const { t, zahl, sprache } = useSprache();
  const instanz = useInstanz();
  const behaelter = useRef<HTMLDivElement>(null);
  const karteRef = useRef<Kartenobjekt | null>(null);
  const [geladen, setzeGeladen] = useState(false);
  // Zählt geladene Stile. Ein Wechsel der Grundkarte entfernt die eigenen Ebenen, und der Zähler
  // legt sie auch dann neu an, wenn React das Aus und Ein von `geladen` zu einem Schritt bündelt.
  const [stilStand, setzeStilStand] = useState(0);
  // Solange Kacheln laden, sagt die Karte das. Fehlen Kacheln, bietet sie einen neuen Versuch an.
  const [laedt, setzeLaedt] = useState(true);
  const [kachelFehler, setzeKachelFehler] = useState(false);
  const rueckrufe = useRef({ beiKlick, beiMerkmal, beiAusschnitt });
  const daempfen = useRef(gedaempft);
  const ebenenRef = useRef(ebenen);
  const buendel = useRef(new Map<string, Buendel>());
  const [wahl, setzeWahl] = useState<Wahl | null>(null);
  // Fenster der Auswahl über der Karte. Ein Effekt legt es an den Ort des Bündels.
  const wahlFenster = useRef<HTMLDivElement>(null);
  // Schaltfläche, die die Auswahl geöffnet hat. Dorthin kehrt der Fokus beim Schließen zurück.
  const wahlOeffner = useRef<HTMLButtonElement | null>(null);
  const gezeigt = useRef("");
  const buendelDaten = useRef(new Map<string, MerkmalEbene["daten"]>());
  const datenStand = useRef(new Map<string, MerkmalEbene["daten"]>());
  const grund = instanz.data?.basemap;
  // Das Gebiet der Grundkarte braucht die Karte nur, wenn es eine Grenze gibt und eine der
  // beiden Grundkarten etwas zeigen kann.
  const mitGrenze = Boolean(grund && grund.coverage !== "welt" && (grund.enabled || grund.world));
  const abdeckung = useAbdeckung(mitGrenze);
  const gebiet: Gebiet | null = (mitGrenze && abdeckung.data?.geometry) || null;
  const gebietOffen = mitGrenze && abdeckung.isPending;
  const gebietRef = useRef(gebiet);
  const umfangRef = useRef(umfang);
  // Der Ausschnitt liegt nicht ganz im Gebiet der Grundkarte.
  const [aussen, setzeAussen] = useState(false);
  const [aktiv, setzeAktiv] = useState<Unterlage>("leer");
  const aktivRef = useRef<Unterlage>("leer");
  // Grundkarten, deren Stildatei sich nicht laden ließ. Sie gelten bis zum nächsten Versuch nicht.
  const [gescheitert, setzeGescheitert] = useState<ReadonlySet<Unterlage>>(new Set());
  const stilBereit = useRef(false);
  const eingepasst = useRef("");

  useEffect(() => {
    rueckrufe.current = { beiKlick, beiMerkmal, beiAusschnitt };
    ebenenRef.current = ebenen;
    daempfen.current = gedaempft;
    gebietRef.current = gebiet;
    umfangRef.current = umfang;
  });

  // Setzt eine andere Grundkarte. Die eigenen Ebenen legt der Abgleich danach wieder an.
  const setzeUnterlage = (karte: Kartenobjekt, basis: Grundkarte, welche: Unterlage) => {
    aktivRef.current = welche;
    setzeAktiv(welche);
    setzeKachelFehler(false);
    setzeGeladen(false);
    stilBereit.current = false;
    delete behaelter.current?.dataset.bereit;
    karte.setStyle(stilFuer(basis, welche), { diff: false });
    karte.once("style.load", () => {
      if (aktivRef.current !== welche) return;
      stilBereit.current = true;
      if (welche !== "leer" && daempfen.current) schleier(karte);
      setzeGeladen(true);
      setzeStilStand((stand) => stand + 1);
    });
  };

  useEffect(() => {
    if (!behaelter.current || !grund || gebietOffen) return;
    pmtilesAnmelden();
    // Die erste Unterlage folgt dem Umfang, auf den die Karte gleich einpasst. So lädt eine
    // Erhebung außerhalb des Gebiets die erste Grundkarte gar nicht erst.
    const zuBeginnAussen = nichtAbgedeckt(umfangRef.current, gebietRef.current);
    const start = unterlage(grund, zuBeginnAussen, new Set());
    aktivRef.current = start;
    stilBereit.current = false;
    setzeAktiv(start);
    setzeAussen(zuBeginnAussen);
    setzeGescheitert(new Set());
    setzeKachelFehler(false);
    const karte = new maplibregl.Map({
      container: behaelter.current,
      style: stilFuer(grund, start),
      center: [10.45, 51.16],
      zoom: 5,
      maxZoom: HOECHSTE_STUFE,
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
    });
    karte.touchZoomRotate.disableRotation();
    karte.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
    karte.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
    // Mit der Stildatei steht fest, dass die Grundkarte erreichbar ist. Die Fachebenen warten
    // nicht auf die Kacheln.
    karte.once("style.load", () => {
      if (aktivRef.current !== start) return;
      stilBereit.current = true;
      if (start !== "leer" && daempfen.current) schleier(karte);
      setzeGeladen(true);
    });
    karte.on("error", (ereignis) => {
      const quelle = (ereignis as { sourceId?: unknown }).sourceId;
      const eigene = ebenenRef.current.some(
        (e) => e.id === quelle || (e.art === "bilder" && typeof quelle === "string" && quelle.startsWith(`${e.id}-`)),
      );
      const welche = aktivRef.current;
      if (eigene || welche === "leer") return;
      if (stilBereit.current) {
        // Nur Fehler einer Quelle der Grundkarte zählen als fehlende Kacheln. Meldungen des Stils
        // selbst, etwa zu Ebenen, die eine Quelle nicht führt, ändern am Kartenbild nichts.
        if (typeof quelle !== "string") return;
        // Außerhalb ihres Gebiets hat die Grundkarte keine Kacheln. Das erklärt der Hinweis in
        // der Karte, ein Fehler ist es nicht.
        const b = karte.getBounds();
        const ausschnitt: Umfang = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
        if (welche === "grund" && nichtAbgedeckt(ausschnitt, gebietRef.current)) return;
        setzeKachelFehler(true);
        return;
      }
      // Die Stildatei selbst fehlt. Die Karte bleibt ohne diese Grundkarte benutzbar.
      setzeGescheitert((bisher) => new Set(bisher).add(welche));
      setzeUnterlage(karte, grund, "leer");
    });
    karte.on("click", (ereignis: MapMouseEvent) => rueckrufe.current.beiKlick?.(ereignis.lngLat));
    karte.on("moveend", () => {
      const b = karte.getBounds();
      const ausschnitt: Umfang = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
      setzeAussen(nichtAbgedeckt(ausschnitt, gebietRef.current));
      rueckrufe.current.beiAusschnitt?.(ausschnitt, karte.getZoom());
    });
    karte.on("dataloading", () => setzeLaedt(true));
    karte.on("idle", () => {
      setzeLaedt(false);
      const element = behaelter.current;
      if (!element) return;
      const zaehlung: string[] = [];
      for (const ebene of ebenenRef.current) {
        if (ebene.sichtbar === false) continue;
        const vorhanden = schichten(ebene).filter((s) => karte.getLayer(s));
        // Bilder zählen, sobald sie geladen sind, Merkmale, sobald sie gezeichnet sind.
        const anzahl =
          ebene.art === "bilder"
            ? vorhanden.filter((s) => karte.isSourceLoaded(s)).length
            : vorhanden.length
              ? karte.queryRenderedFeatures({ layers: vorhanden }).length
              : 0;
        zaehlung.push(`${ebene.id}:${anzahl}`);
      }
      element.dataset.bereit = "ja";
      element.dataset.ebenen = zaehlung.join(" ");
    });
    karteRef.current = karte;
    const marken = buendel.current;
    return () => {
      for (const b of marken.values()) b.marke.remove();
      marken.clear();
      setzeWahl(null);
      karte.remove();
      karteRef.current = null;
      eingepasst.current = "";
      setzeGeladen(false);
    };
    // Die Karte entsteht neu, wenn sich die Einstellungen der Grundkarte ändern oder ihr Gebiet
    // eintrifft. `setzeUnterlage` liest nur Referenzen und bleibt deshalb außen vor.
  }, [grund, gebietOffen, gebiet]);

  /* Wechsel der Grundkarte, sobald der Ausschnitt das Gebiet verlässt oder wieder darin liegt. */
  useEffect(() => {
    const karte = karteRef.current;
    if (!karte || !grund) return;
    const soll = unterlage(grund, aussen, gescheitert);
    if (soll !== aktivRef.current) setzeUnterlage(karte, grund, soll);
  }, [aussen, grund, gescheitert]);

  /* Fachebenen anlegen oder nachführen. */
  useEffect(() => {
    const karte = karteRef.current;
    if (!karte || !geladen) return;
    ebenen.forEach((ebene, index) => {
      // Die erste schon vorhandene Schicht einer späteren Ebene. Davor ordnet sich die Ebene ein.
      const davor = ebenen
        .slice(index + 1)
        .flatMap(schichten)
        .find((schicht) => karte.getLayer(schicht));
      aktualisieren(karte, ebene, davor, datenStand.current);
    });
  }, [geladen, stilStand, ebenen]);

  /* Klicks auf Merkmale, einmal je Schicht angemeldet. */
  useEffect(() => {
    const karte = karteRef.current;
    if (!karte || !geladen) return;
    const abmelden: (() => void)[] = [];
    for (const ebene of ebenen) {
      if (!mitMerkmalen(ebene) || !ebene.klickbar) continue;
      for (const schicht of schichten(ebene)) {
        const klick = (ereignis: MapLayerMouseEvent) => {
          const merkmal = ereignis.features?.[0];
          if (merkmal) rueckrufe.current.beiMerkmal?.(ebene.id, merkmal.properties);
        };
        const hinein = () => {
          karte.getCanvas().style.cursor = "pointer";
        };
        const hinaus = () => {
          karte.getCanvas().style.cursor = zeiger ?? "";
        };
        karte.on("click", schicht, klick);
        karte.on("mouseenter", schicht, hinein);
        karte.on("mouseleave", schicht, hinaus);
        abmelden.push(() => {
          karte.off("click", schicht, klick);
          karte.off("mouseenter", schicht, hinein);
          karte.off("mouseleave", schicht, hinaus);
        });
      }
    }
    return () => abmelden.forEach((f) => f());
  }, [geladen, stilStand, ebenen, zeiger]);

  /* Bündel als beschriftete Schaltflächen über der Karte. */
  useEffect(() => {
    const karte = karteRef.current;
    if (!karte || !geladen) return;
    const gebuendelt = ebenen.filter((e): e is MerkmalEbene => mitMerkmalen(e) && Boolean(e.buendeln));
    const beschriften = (eintrag: Buendel) => {
      const amOrt = eintrag.teilbar === false;
      eintrag.knopf.textContent = zahl(eintrag.anzahl);
      eintrag.knopf.dataset.groesse = eintrag.anzahl >= 100 ? "gross" : eintrag.anzahl >= 10 ? "mittel" : "klein";
      eintrag.knopf.dataset.teilbar = eintrag.teilbar === null ? "offen" : amOrt ? "nein" : "ja";
      eintrag.knopf.setAttribute("aria-label", t(amOrt ? "karte.buendelOrt" : "karte.buendel", { anzahl: eintrag.anzahl }));
      if (amOrt) eintrag.knopf.setAttribute("aria-haspopup", "dialog");
      else eintrag.knopf.removeAttribute("aria-haspopup");
    };
    // Fragt die Quelle, ab welcher Stufe sich das Bündel teilt. Liegt sie über der höchsten
    // Stufe der Karte, liegen seine Punkte am selben Ort.
    const pruefen = (eintrag: Buendel) => {
      const quelle = karte.getSource(eintrag.ebene) as GeoJSONSource | undefined;
      const { nummer, anzahl } = eintrag;
      if (!quelle) return;
      quelle
        .getClusterExpansionZoom(nummer)
        .then((stufe) => {
          if (eintrag.nummer !== nummer || eintrag.anzahl !== anzahl) return;
          eintrag.teilbar = stufe <= karte.getMaxZoom();
          beschriften(eintrag);
        })
        .catch(() => undefined);
    };
    const imBild = (ort: [number, number]) => {
      const { x, y } = karte.project(ort);
      const rahmen = karte.getContainer();
      return x >= 0 && y >= 0 && x <= rahmen.clientWidth && y <= rahmen.clientHeight;
    };
    const oeffnen = (eintrag: Buendel) => {
      const quelle = karte.getSource(eintrag.ebene) as GeoJSONSource | undefined;
      const ebene = ebenenRef.current.find((e) => e.id === eintrag.ebene);
      if (!quelle || !ebene || !mitMerkmalen(ebene)) return;
      const { nummer, anzahl, ort } = eintrag;
      const eintragVon = ebene.wahl;
      quelle
        .getClusterExpansionZoom(nummer)
        .then(async (stufe) => {
          if (stufe <= karte.getMaxZoom() || !eintragVon) {
            karte.easeTo({ center: ort, zoom: Math.min(stufe, karte.getMaxZoom()) });
            return;
          }
          const blaetter = await quelle.getClusterLeaves(nummer, anzahl, 0);
          // Die Auswahl steht am Bündel. Liegt es außerhalb des Ausschnitts, kommt es zuerst ins Bild.
          if (!imBild(ort)) karte.jumpTo({ center: ort });
          wahlOeffner.current = eintrag.knopf;
          setzeWahl({
            ebene: ebene.id,
            ort,
            abstand: Math.round(eintrag.knopf.offsetHeight / 2) + 6,
            schluessel: blaetter.map((blatt) => eintragVon(blatt.properties ?? {}).schluessel),
          });
        })
        .catch(() => undefined);
    };
    // Nach neuen Daten kann dieselbe Nummer für ein anderes Bündel stehen. Die Schaltflächen
    // bleiben, damit der Fokus nicht verloren geht, und fragen ihre Teilbarkeit neu ab.
    for (const ebene of gebuendelt) {
      if (buendelDaten.current.get(ebene.id) === ebene.daten) continue;
      buendelDaten.current.set(ebene.id, ebene.daten);
      for (const eintrag of buendel.current.values()) if (eintrag.ebene === ebene.id) pruefen(eintrag);
    }
    const zeichnen = () => {
      const gesehen = new Set<string>();
      for (const ebene of gebuendelt) {
        if (ebene.sichtbar === false || !karte.getSource(ebene.id)) continue;
        for (const merkmal of karte.querySourceFeatures(ebene.id)) {
          const p = merkmal.properties;
          if (!p.cluster) continue;
          const schluessel = `${ebene.id}:${String(p.cluster_id)}`;
          if (gesehen.has(schluessel)) continue;
          gesehen.add(schluessel);
          const anzahl = Number(p.point_count);
          const ort = (merkmal.geometry as GeoJSON.Point).coordinates as [number, number];
          const bekannt = buendel.current.get(schluessel);
          if (!bekannt) {
            const knopf = document.createElement("button");
            knopf.type = "button";
            knopf.className = "karten-buendel";
            const marke = new maplibregl.Marker({ element: knopf }).setLngLat(ort).addTo(karte);
            const neu: Buendel = { knopf, marke, ebene: ebene.id, nummer: Number(p.cluster_id), anzahl, ort, teilbar: null };
            knopf.addEventListener("click", (ereignis) => {
              ereignis.stopPropagation();
              // Ein zweiter Klick auf das offene Bündel schließt seine Auswahl wieder.
              if (knopf.getAttribute("aria-expanded") === "true") setzeWahl(null);
              else oeffnen(neu);
            });
            // Mit der Tastatur erreicht der Fokus auch Bündel neben dem Ausschnitt. Die Karte
            // holt sie ins Bild, sonst bliebe der Fokus unsichtbar.
            knopf.addEventListener("focus", () => {
              if (knopf.matches(":focus-visible") && !imBild(neu.ort)) karte.easeTo({ center: neu.ort });
            });
            buendel.current.set(schluessel, neu);
            beschriften(neu);
            pruefen(neu);
            continue;
          }
          if (bekannt.ort[0] !== ort[0] || bekannt.ort[1] !== ort[1]) {
            bekannt.ort = ort;
            bekannt.marke.setLngLat(ort);
          }
          if (bekannt.anzahl !== anzahl) {
            bekannt.anzahl = anzahl;
            bekannt.teilbar = null;
            beschriften(bekannt);
            pruefen(bekannt);
          }
        }
      }
      for (const [schluessel, eintrag] of buendel.current) {
        if (!gesehen.has(schluessel)) {
          eintrag.marke.remove();
          buendel.current.delete(schluessel);
        }
      }
    };
    karte.on("render", zeichnen);
    zeichnen();
    return () => {
      karte.off("render", zeichnen);
    };
  }, [geladen, stilStand, ebenen, t, zahl]);

  /* Auswahl eines Bündels am selben Ort. Die Einträge folgen den aktuellen Daten der Ebene,
     damit ein neuer Status erscheint und gefilterte Merkmale verschwinden. */
  const wahlEbene = wahl ? ebenen.find((e): e is MerkmalEbene => e.id === wahl.ebene && mitMerkmalen(e)) : undefined;
  const wahlEintraege = useMemo(() => {
    const eintragVon = wahlEbene?.wahl;
    if (!wahl || !wahlEbene || !eintragVon || wahlEbene.sichtbar === false) return [];
    const alle = new Map(merkmaleVon(wahlEbene).map((merkmal) => [eintragVon(merkmal.properties ?? {}).schluessel, merkmal.properties ?? {}]));
    return wahl.schluessel.flatMap((schluessel) => {
      const eigenschaften = alle.get(schluessel);
      return eigenschaften ? [{ eintrag: eintragVon(eigenschaften), eigenschaften }] : [];
    });
  }, [wahl, wahlEbene]);
  const wahlOffen = wahlEintraege.length > 0;
  const wahlOrt = wahl?.ort;
  const wahlAbstand = wahl?.abstand ?? 20;
  const wahlSchliessen = () => {
    setzeWahl(null);
    const knopf = wahlOeffner.current;
    if (knopf?.isConnected) knopf.focus({ preventScroll: true });
    else karteRef.current?.getCanvas().focus({ preventScroll: true });
  };

  // Die Lage steht vor dem ersten Bild fest, damit die Auswahl nicht erst in der Ecke aufblitzt.
  useLayoutEffect(() => {
    const karte = karteRef.current;
    const fenster = wahlFenster.current;
    if (!karte || !wahlOffen || !wahlOrt || !fenster) return;
    const rahmen = karte.getContainer();
    // Die Auswahl steht über oder unter dem Bündel, wo mehr Platz ist, und rückt seitlich so weit
    // ein, dass sie ganz in der Karte liegt. Ihre Spitze zeigt weiter auf das Bündel.
    const legen = () => {
      const { x, y } = karte.project(wahlOrt);
      const breiteKarte = rahmen.clientWidth;
      const hoeheKarte = rahmen.clientHeight;
      // Liegt der Ort nicht mehr im Ausschnitt, gibt es nichts, worauf die Auswahl zeigen könnte.
      if (x < 0 || y < 0 || x > breiteKarte || y > hoeheKarte) {
        setzeWahl(null);
        return;
      }
      const oben = y - wahlAbstand - WAHL_RAND;
      const unten = hoeheKarte - y - wahlAbstand - WAHL_RAND;
      const darunter = unten >= oben;
      fenster.style.setProperty("--wahl-hoehe", `${Math.max(WAHL_MINDESTHOEHE, Math.floor(Math.max(oben, unten)))}px`);
      fenster.style.setProperty("--wahl-breite", `${Math.max(0, breiteKarte - 2 * WAHL_RAND)}px`);
      const breite = fenster.offsetWidth;
      const hoehe = fenster.offsetHeight;
      const links = Math.min(Math.max(x - breite / 2, WAHL_RAND), Math.max(WAHL_RAND, breiteKarte - breite - WAHL_RAND));
      const kante = darunter ? y + wahlAbstand : y - wahlAbstand - hoehe;
      fenster.dataset.lage = darunter ? "unten" : "oben";
      fenster.style.setProperty("--wahl-spitze", `${Math.min(Math.max(x - links, 16), Math.max(16, breite - 16))}px`);
      fenster.style.transform = `translate(${Math.round(links)}px, ${Math.round(kante)}px)`;
    };
    legen();
    karte.on("move", legen);
    karte.on("resize", legen);
    const oeffner = wahlOeffner.current;
    oeffner?.setAttribute("aria-expanded", "true");
    // Ein Klick in die Karte schließt die Auswahl, der Fokus bleibt dann bei der Karte.
    const schliessen = () => setzeWahl(null);
    karte.on("click", schliessen);
    return () => {
      karte.off("click", schliessen);
      karte.off("move", legen);
      karte.off("resize", legen);
      oeffner?.removeAttribute("aria-expanded");
    };
  }, [wahlOffen, wahlOrt, wahlAbstand]);

  /* Bringt einen Umfang in den Blick, etwa den Unsicherheitskreis des gewählten Fotos. Die Karte
     zoomt dafür nur heraus oder verschiebt sich, sie zoomt nie hinein. */
  const blickWert = blick?.join(",") ?? "";
  useEffect(() => {
    const karte = karteRef.current;
    // Derselbe Umfang gilt nur einmal. Neue Daten mit gleichem Kreis holen einen Ausschnitt, den
    // jemand inzwischen verschoben hat, nicht zurück.
    if (!karte || !geladen || gezeigt.current === blickWert) return;
    gezeigt.current = blickWert;
    if (!blickWert) return;
    const ziel = blickWert.split(",").map(Number) as Umfang;
    const grenzen = karte.getBounds();
    if (umschliesst([grenzen.getWest(), grenzen.getSouth(), grenzen.getEast(), grenzen.getNorth()], ziel)) return;
    karte.fitBounds(ziel, { padding: 48, maxZoom: karte.getZoom() });
  }, [geladen, blickWert]);

  /* Etiketten neben Punkten als HTML, weil die Karte ohne Schriftdateien auskommt. */
  useEffect(() => {
    const karte = karteRef.current;
    if (!karte || !geladen) return;
    const marken: maplibregl.Marker[] = [];
    for (const ebene of ebenen) {
      if (!mitMerkmalen(ebene) || !ebene.etikett || ebene.sichtbar === false) continue;
      const merkmale = ebene.daten.type === "FeatureCollection" ? ebene.daten.features : [ebene.daten];
      for (const merkmal of merkmale) {
        const text: unknown = merkmal.properties?.[ebene.etikett];
        if (typeof text !== "string" && typeof text !== "number") continue;
        const element = document.createElement("span");
        element.className = "karten-etikett";
        element.textContent = String(text);
        element.setAttribute("aria-hidden", "true");
        if (merkmal.geometry.type === "Point") {
          const ort = merkmal.geometry.coordinates as [number, number];
          marken.push(new maplibregl.Marker({ element, anchor: "left", offset: [12, 0] }).setLngLat(ort).addTo(karte));
        } else if (merkmal.geometry.type === "Polygon") {
          // Flächen tragen ihre Kennung an der oberen rechten Ecke, mit einem Quadrat als Zeichen
          // der Fläche. So deckt der Fotopunkt in der Mitte sie nicht zu.
          const ecken = merkmal.geometry.coordinates[0] ?? [];
          if (!ecken.length) continue;
          const ost = Math.max(...ecken.map((e) => e[0] ?? 0));
          const nord = Math.max(...ecken.map((e) => e[1] ?? 0));
          element.dataset.flaeche = "ja";
          element.style.setProperty("--etikett-farbe", typeof ebene.rand === "string" ? ebene.rand : "currentcolor");
          marken.push(new maplibregl.Marker({ element, anchor: "bottom-left", offset: [8, -6] }).setLngLat([ost, nord]).addTo(karte));
        }
      }
    }
    return () => marken.forEach((marke) => marke.remove());
  }, [geladen, stilStand, ebenen]);

  /* Einpassen auf den Umfang, einmal je Umfang. Ein Wechsel der Grundkarte verschiebt nichts.
     Der Vergleich geht nach den Werten. Neu geladene Angaben mit demselben Umfang lassen den
     Ausschnitt, den jemand eingestellt hat, wie er ist. */
  const umfangWert = umfang?.join(",") ?? "";
  useEffect(() => {
    const karte = karteRef.current;
    if (!karte || !geladen || !umfangWert || eingepasst.current === umfangWert) return;
    eingepasst.current = umfangWert;
    const ziel = umfangWert.split(",").map(Number) as Umfang;
    // Unter dem Hinweis zur Abdeckung bleibt oben mehr Rand, damit er nichts vom Umfang verdeckt.
    const mitHinweis = aktivRef.current === "grund" && nichtAbgedeckt(ziel, gebietRef.current);
    const rand = { top: mitHinweis ? 88 : 48, bottom: 48, left: 48, right: 48 };
    karte.fitBounds(ziel, { padding: rand, maxZoom: 17, duration: 0 });
  }, [geladen, umfangWert]);

  useEffect(() => {
    const karte = karteRef.current;
    if (!karte) return;
    karte.getCanvas().style.cursor = zeiger ?? "";
  }, [zeiger, geladen]);

  // Lädt die Grundkarte neu, auch eine, deren Stildatei zuvor fehlte.
  const erneutLaden = () => {
    const karte = karteRef.current;
    if (!karte || !grund) return;
    setzeGescheitert(new Set());
    setzeUnterlage(karte, grund, unterlage(grund, aussen, new Set()));
  };

  const welt = grund?.world ?? null;
  const grundQuelle =
    aktiv === "welt" && welt ? (
      <Namensnennung
        text={sprache === "en" ? welt.attribution_en : welt.attribution}
        verweise={sprache === "en" ? welt.attribution_links_en : welt.attribution_links}
      />
    ) : aktiv === "grund" && grund ? (
      <Namensnennung text={grund.attribution} verweise={grund.attribution_links} />
    ) : null;
  const angaben: ReactNode[] = [grundQuelle, ...quellen].filter(Boolean);
  const quelle = angaben.length
    ? angaben.map((angabe, index) => (
        <Fragment key={index}>
          {index > 0 && " · "}
          {angabe}
        </Fragment>
      ))
    : t("karte.keineQuelle");
  // Außerhalb ihres Gebiets liefert die Grundkarte nichts. Zeigt dort keine zweite Grundkarte
  // etwas, erklärt die Karte die leere Fläche. Fehlende Kacheln sind dann kein Fehler.
  const ohneAbdeckung = aussen && aktiv === "grund";
  const fehlt = Boolean(grund) && (gescheitert.has("grund") || (aktiv === "leer" && gescheitert.has("welt")));
  return (
    <Kartenrahmen
      beschriftung={beschriftung}
      quelle={quelle}
      hoehe={hoehe}
      werkzeuge={werkzeuge}
      grundkarteAus={!grund?.enabled && aktiv !== "welt"}
      grundkarteFehlt={fehlt && aktiv === "leer"}
    >
      <div ref={behaelter} className="karte" data-zeiger={zeiger ?? undefined} data-grundkarte={aktiv} />
      <div className="karte-meldungen">
        {kachelFehler ? (
          <div className="karte-zustand" data-zustand="fehler" role="status">
            {t("karte.kachelFehler")}
            <button type="button" className="karte-zustand-knopf" onClick={erneutLaden}>
              {t("zustand.erneut")}
            </button>
          </div>
        ) : (
          laedt && (
            <div className="karte-zustand" data-zustand="laedt" role="status">
              {t("karte.laedt")}
            </div>
          )
        )}
        {ohneAbdeckung && (
          <p className="karte-hinweis" role="note">
            <Info aria-hidden="true" />
            <span>
              {grund?.coverage === "deutschland"
                ? grund.name
                  ? t("karte.nurDeutschlandName", { name: grund.name })
                  : t("karte.nurDeutschland")
                : t("karte.nichtAbgedeckt")}
            </span>
          </p>
        )}
      </div>
      {kinder}
      {wahl && wahlOffen && (
        <div ref={wahlFenster} className="karten-wahl-fenster">
          <Buendelwahl
            titel={t("karte.wahlTitel", { anzahl: zahl(wahlEintraege.length) })}
            eintraege={wahlEintraege.map((e) => e.eintrag)}
            markiert={markiert}
            waehlen={(schluessel) => {
              const gewaehlt = wahlEintraege.find((e) => e.eintrag.schluessel === schluessel);
              if (gewaehlt) rueckrufe.current.beiMerkmal?.(wahl.ebene, gewaehlt.eigenschaften);
            }}
            schliessen={wahlSchliessen}
          />
        </div>
      )}
    </Kartenrahmen>
  );
}
