import * as maplibregl from "maplibre-gl";
import type {
  ExpressionSpecification,
  GeoJSONSource,
  LngLat,
  Map as Kartenobjekt,
  MapLayerMouseEvent,
  MapMouseEvent,
  StyleSpecification,
} from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { Protocol } from "pmtiles";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useInstanz } from "../api/sitzung";
import { Kartenrahmen } from "../components/Rahmen";
import { useSprache } from "../i18n";
import { symbolBild, type KartenSymbol } from "./symbole";

/*
 * Karte mit MapLibre GL. Die Grundkarte kommt aus den Einstellungen der Instanz (Stildatei,
 * auch mit pmtiles://-Quellen). Ist sie abgeschaltet oder nicht erreichbar, bleibt eine leere
 * Fläche, und die Fachebenen erscheinen trotzdem. Bündel werden als Schaltflächen gezeigt,
 * damit sie ohne Schriftdateien der Grundkarte beschriftet und mit der Tastatur bedienbar sind.
 */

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

export type Farbe = string | ExpressionSpecification;

export interface KartenEbene {
  id: string;
  art: "punkte" | "flaechen" | "linie";
  daten: GeoJSON.FeatureCollection | GeoJSON.Feature;
  sichtbar?: boolean;
  farbe: Farbe;
  rand?: Farbe;
  deckkraft?: number;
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
}

export type Umfang = [number, number, number, number];

/* Liest eine Gestaltungsgröße, damit die Karte dieselben Farben nutzt wie die Oberfläche. */
export function farbwert(name: string, rueckfall: string): string {
  if (typeof window === "undefined") return rueckfall;
  const wert = getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
  return wert || rueckfall;
}

function schichten(ebene: KartenEbene): string[] {
  if (ebene.art === "flaechen") return [`${ebene.id}-flaeche`, `${ebene.id}-rand`];
  if (ebene.art === "linie") return [`${ebene.id}-linie`];
  return [`${ebene.id}-punkt`];
}

function anlegen(karte: Kartenobjekt, ebene: KartenEbene): void {
  karte.addSource(ebene.id, {
    type: "geojson",
    data: ebene.daten,
    cluster: Boolean(ebene.buendeln),
    clusterRadius: 44,
    clusterMaxZoom: 17,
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

function aktualisieren(karte: Kartenobjekt, ebene: KartenEbene): void {
  const quelle = karte.getSource(ebene.id) as GeoJSONSource | undefined;
  if (!quelle) {
    anlegen(karte, ebene);
  } else {
    quelle.setData(ebene.daten);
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
}) {
  const { t, zahl } = useSprache();
  const instanz = useInstanz();
  const behaelter = useRef<HTMLDivElement>(null);
  const karteRef = useRef<Kartenobjekt | null>(null);
  const [geladen, setzeGeladen] = useState(false);
  const [ohneGrundkarte, setzeOhneGrundkarte] = useState(false);
  // Solange Kacheln laden, sagt die Karte das. Fehlen Kacheln, bietet sie einen neuen Versuch an.
  const [laedt, setzeLaedt] = useState(true);
  const [kachelFehler, setzeKachelFehler] = useState(false);
  const rueckrufe = useRef({ beiKlick, beiMerkmal, beiAusschnitt });
  const daempfen = useRef(gedaempft);
  const ebenenRef = useRef(ebenen);
  const buendel = useRef(new Map<string, Buendel>());
  const grund = instanz.data?.basemap;

  useEffect(() => {
    rueckrufe.current = { beiKlick, beiMerkmal, beiAusschnitt };
    ebenenRef.current = ebenen;
    daempfen.current = gedaempft;
  });

  useEffect(() => {
    if (!behaelter.current || !grund) return;
    pmtilesAnmelden();
    const mitGrundkarte = grund.enabled && Boolean(grund.style_url);
    const karte = new maplibregl.Map({
      container: behaelter.current,
      style: mitGrundkarte ? grund.style_url : LEERE_KARTE,
      center: [10.45, 51.16],
      zoom: 5,
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
    });
    karte.touchZoomRotate.disableRotation();
    karte.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
    karte.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
    let bereit = false;
    karte.on("load", () => {
      bereit = true;
      if (mitGrundkarte && daempfen.current) schleier(karte);
      setzeGeladen(true);
    });
    karte.on("error", (ereignis) => {
      const quelle = (ereignis as { sourceId?: unknown }).sourceId;
      const eigene = ebenenRef.current.some((e) => e.id === quelle);
      if (bereit && mitGrundkarte && !eigene) setzeKachelFehler(true);
      if (bereit || !mitGrundkarte) return;
      bereit = true;
      setzeOhneGrundkarte(true);
      karte.setStyle(LEERE_KARTE);
      karte.once("style.load", () => setzeGeladen(true));
    });
    karte.on("click", (ereignis: MapMouseEvent) => rueckrufe.current.beiKlick?.(ereignis.lngLat));
    karte.on("moveend", () => {
      const b = karte.getBounds();
      rueckrufe.current.beiAusschnitt?.(
        [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()],
        karte.getZoom(),
      );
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
        const anzahl = vorhanden.length ? karte.queryRenderedFeatures({ layers: vorhanden }).length : 0;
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
      karte.remove();
      karteRef.current = null;
      setzeGeladen(false);
    };
  }, [grund]);

  /* Fachebenen anlegen oder nachführen. */
  useEffect(() => {
    const karte = karteRef.current;
    if (!karte || !geladen) return;
    for (const ebene of ebenen) aktualisieren(karte, ebene);
  }, [geladen, ebenen]);

  /* Klicks auf Merkmale, einmal je Schicht angemeldet. */
  useEffect(() => {
    const karte = karteRef.current;
    if (!karte || !geladen) return;
    const abmelden: (() => void)[] = [];
    for (const ebene of ebenen) {
      if (!ebene.klickbar) continue;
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
  }, [geladen, ebenen, zeiger]);

  /* Bündel als beschriftete Schaltflächen über der Karte. */
  useEffect(() => {
    const karte = karteRef.current;
    if (!karte || !geladen) return;
    const gebuendelt = ebenen.filter((e) => e.buendeln);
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
          let eintrag = buendel.current.get(schluessel);
          if (!eintrag) {
            const knopf = document.createElement("button");
            knopf.type = "button";
            knopf.className = "karten-buendel";
            knopf.addEventListener("click", (ereignis) => {
              ereignis.stopPropagation();
              const quelle = karte.getSource(ebene.id) as GeoJSONSource;
              void quelle.getClusterExpansionZoom(Number(p.cluster_id)).then((stufe) => {
                karte.easeTo({ center: ort, zoom: stufe });
              });
            });
            eintrag = { knopf, marke: new maplibregl.Marker({ element: knopf }).setLngLat(ort).addTo(karte) };
            buendel.current.set(schluessel, eintrag);
          }
          eintrag.knopf.textContent = zahl(anzahl);
          eintrag.knopf.dataset.groesse = anzahl >= 100 ? "gross" : anzahl >= 10 ? "mittel" : "klein";
          eintrag.knopf.setAttribute("aria-label", t("karte.buendel", { anzahl }));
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
  }, [geladen, ebenen, t, zahl]);

  /* Etiketten neben Punkten als HTML, weil die Karte ohne Schriftdateien auskommt. */
  useEffect(() => {
    const karte = karteRef.current;
    if (!karte || !geladen) return;
    const marken: maplibregl.Marker[] = [];
    for (const ebene of ebenen) {
      if (!ebene.etikett || ebene.sichtbar === false) continue;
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
  }, [geladen, ebenen]);

  useEffect(() => {
    const karte = karteRef.current;
    if (!karte || !geladen || !umfang) return;
    karte.fitBounds(umfang, { padding: 48, maxZoom: 17, duration: 0 });
  }, [geladen, umfang]);

  useEffect(() => {
    const karte = karteRef.current;
    if (!karte) return;
    karte.getCanvas().style.cursor = zeiger ?? "";
  }, [zeiger, geladen]);

  // Lädt die Grundkarte neu. Die eigenen Ebenen legt der Abgleich danach wieder an.
  const erneutLaden = () => {
    const karte = karteRef.current;
    if (!karte || !grund?.style_url) return;
    setzeKachelFehler(false);
    setzeGeladen(false);
    karte.setStyle(grund.style_url);
    karte.once("style.load", () => {
      if (daempfen.current) schleier(karte);
      setzeGeladen(true);
    });
  };

  const grundQuelle = grund?.enabled && !ohneGrundkarte ? grund.attribution : null;
  const quelle = [grundQuelle, ...quellen].filter(Boolean).join(" · ") || t("karte.keineQuelle");
  return (
    <Kartenrahmen
      beschriftung={beschriftung}
      quelle={quelle}
      hoehe={hoehe}
      werkzeuge={werkzeuge}
      grundkarteAus={!grund?.enabled}
      grundkarteFehlt={Boolean(grund?.enabled) && ohneGrundkarte}
    >
      <div ref={behaelter} className="karte" data-zeiger={zeiger ?? undefined} />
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
      {kinder}
    </Kartenrahmen>
  );
}
