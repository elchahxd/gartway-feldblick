import { BarChart, CustomChart, HeatmapChart, LineChart, ScatterChart } from "echarts/charts";
import {
  GridComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import type { EChartsCoreOption, EChartsType } from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useSprache } from "../i18n";
import { farbwert } from "../karte/Karte";

/*
 * Diagramme mit ECharts. Gezeichnet wird als SVG, damit Text scharf bleibt und die
 * Inhaltsrichtlinie gilt: Stile setzt ECharts über das CSSOM, nie als Attribut.
 * Tooltips liefern reinen Text mit Klassen, ohne eingebettete Stile.
 */
echarts.use([
  BarChart,
  CustomChart,
  HeatmapChart,
  LineChart,
  ScatterChart,
  GridComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
  VisualMapComponent,
  SVGRenderer,
]);

export type Option = EChartsCoreOption;

/* Farben und Schrift aus den Gestaltungsgrößen. */
export function diagrammFarben() {
  return {
    text: farbwert("text", "#161a18"),
    textZwei: farbwert("text-zwei", "#4b5550"),
    rand: farbwert("rand", "#cdd3d0"),
    randLeise: farbwert("rand-leise", "#e3e7e5"),
    flaeche: farbwert("flaeche", "#ffffff"),
    akzent: farbwert("akzent", "#2a4d80"),
    akzentSchwach: farbwert("akzent-schwach", "#e9edf3"),
    daten: Array.from({ length: 8 }, (_, i) => farbwert(`daten-${i + 1}`, "#0072b2")),
    viridis: Array.from({ length: 9 }, (_, i) => farbwert(`viridis-${i}`, "#21918c")),
    schrift: "Source Sans 3 Variable, Source Sans 3, system-ui, sans-serif",
  };
}

export type DiagrammFarben = ReturnType<typeof diagrammFarben>;

/* Gemeinsame Achsen und Tooltips. Raster und Achsen bleiben leise. */
export function achse(f: DiagrammFarben, name?: string) {
  return {
    name,
    nameLocation: "middle" as const,
    nameGap: 32,
    nameTextStyle: { color: f.textZwei, fontFamily: f.schrift, fontSize: 12 },
    axisLine: { lineStyle: { color: f.rand } },
    axisTick: { lineStyle: { color: f.rand } },
    axisLabel: { color: f.textZwei, fontFamily: f.schrift, fontSize: 12 },
    splitLine: { lineStyle: { color: f.randLeise } },
  };
}

export function tooltip(f: DiagrammFarben, formatter: (p: unknown) => string) {
  return {
    trigger: "item" as const,
    confine: true,
    className: "diagramm-tipp",
    backgroundColor: f.flaeche,
    borderColor: f.rand,
    borderWidth: 1,
    padding: [8, 12],
    textStyle: { color: f.text, fontFamily: f.schrift, fontSize: 13 },
    extraCssText: "box-shadow:none;border-radius:8px",
    formatter,
  };
}

/* Text für Tooltips. Spitze Klammern und Kaufmanns-Und werden ersetzt. */
export function sicher(text: string): string {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

export function tippZeilen(titel: string, zeilen: string[]): string {
  return `<div class="tipp-titel">${sicher(titel)}</div>${zeilen
    .map((z) => `<div class="tipp-zeile">${sicher(z)}</div>`)
    .join("")}`;
}

type Achse = { type?: string; interval?: number; axisLabel?: { formatter?: unknown; show?: boolean } & Record<string, unknown> };

/*
 * Zahlen an Wertachsen im Format der Sprache, also 0,5 statt 0.5 im Deutschen. Achsen mit
 * eigenem Format bleiben unberührt. Ohne Angabe ist die x-Achse eine Kategorieachse.
 */
export function mitZahlformat(option: Option, format: (wert: number) => string): Option {
  const anpassen = (achsen: unknown, vorgabe: string) => {
    if (!achsen) return achsen;
    const liste = (Array.isArray(achsen) ? achsen : [achsen]) as Achse[];
    const neu = liste.map((achse) => {
      const typ = achse.type ?? vorgabe;
      if ((typ !== "value" && typ !== "log") || achse.axisLabel?.formatter) return achse;
      // Negative Werte mit echtem Minuszeichen statt Bindestrich. Hat die Achse einen festen
      // Abstand, bleiben die Ränder einer etwas weiter gefassten Achse ohne Beschriftung.
      const abstand = achse.interval;
      const formatter = (wert: number) =>
        abstand && Math.abs(wert / abstand - Math.round(wert / abstand)) > 1e-6 ? "" : format(wert).replace(/^-/, "\u2212");
      return { ...achse, axisLabel: { ...achse.axisLabel, formatter } };
    });
    return Array.isArray(achsen) ? neu : neu[0];
  };
  const o = option as Record<string, unknown>;
  return { ...o, xAxis: anpassen(o.xAxis, "category"), yAxis: anpassen(o.yAxis, "value") };
}

export function Diagramm({
  option,
  beschriftung,
  hoehe = 320,
  beiKlick,
}: {
  option: Option;
  beschriftung: string;
  hoehe?: number;
  beiKlick?: (daten: { seriesIndex?: number; dataIndex: number; name?: string }) => void;
}) {
  const { sprache } = useSprache();
  const ref = useRef<HTMLDivElement>(null);
  const instanz = useRef<EChartsType | null>(null);
  const klick = useRef(beiKlick);
  useEffect(() => {
    klick.current = beiKlick;
  });
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const diagramm = echarts.init(element, null, { renderer: "svg" });
    instanz.current = diagramm;
    diagramm.on("click", (p) => klick.current?.(p as { seriesIndex?: number; dataIndex: number; name?: string }));
    const beobachter = new ResizeObserver(() => diagramm.resize());
    beobachter.observe(element);
    return () => {
      beobachter.disconnect();
      diagramm.dispose();
      instanz.current = null;
    };
  }, []);
  useEffect(() => {
    const zahlen = new Intl.NumberFormat(sprache === "de" ? "de-DE" : "en-GB", { maximumFractionDigits: 3 });
    instanz.current?.setOption(mitZahlformat(option, (w) => zahlen.format(w)), { notMerge: true });
    // Die Beschriftung trägt der Rahmen, die gezeichnete Grafik bleibt für Vorleser stumm.
    ref.current?.querySelector("svg")?.setAttribute("aria-hidden", "true");
  }, [option, sprache]);
  return <div ref={ref} className="diagramm" role="img" aria-label={beschriftung} style={{ height: hoehe }} />;
}

/*
 * Unterzeile einer Tafel. Der erste Satz sagt, was das Diagramm zeigt. Die Lesehilfe danach steht
 * eingeklappt, damit Erklärungen das Diagramm nicht nach unten schieben.
 */
function Unterzeile({ text }: { text: ReactNode }) {
  const { t } = useSprache();
  const ende = typeof text === "string" ? text.indexOf(". ") : -1;
  if (typeof text !== "string" || ende < 0) return <p className="diagramm-unterzeile">{text}</p>;
  return (
    <div className="diagramm-unterzeile">
      <p>{text.slice(0, ende + 1)}</p>
      <details className="diagramm-lesehilfe">
        <summary>{t("diagramm.lesehilfe")}</summary>
        <p>{text.slice(ende + 2)}</p>
      </details>
    </div>
  );
}

/* Tafel mit Titel, Umschalter Diagramm oder Tabelle, Legende und Hinweis. */
export function DiagrammTafel({
  titel,
  unterzeile,
  diagramm,
  tabelle,
  legende,
  werkzeuge,
  hinweis,
  start = "diagramm",
  ebene = 3,
  bild,
}: {
  titel: string;
  unterzeile?: ReactNode;
  diagramm: ReactNode;
  tabelle: ReactNode;
  legende?: ReactNode;
  werkzeuge?: ReactNode;
  hinweis?: ReactNode;
  start?: "diagramm" | "tabelle";
  /** Ebene der Überschrift. 2, wenn die Tafel neben Karten mit eigener Überschrift 2 steht. */
  ebene?: 2 | 3;
  /** Name der bildlichen Ansicht im Umschalter, etwa „Karte“. Sonst „Diagramm“. */
  bild?: string;
}) {
  const { t } = useSprache();
  const [ansicht, setzeAnsicht] = useState(start);
  const Ueberschrift = ebene === 2 ? "h2" : "h3";
  const id = useId();
  return (
    <section className="diagramm-tafel" aria-labelledby={id} data-ansicht={ansicht}>
      <div className="diagramm-kopf">
        <div>
          <Ueberschrift id={id}>{titel}</Ueberschrift>
          {unterzeile && <Unterzeile text={unterzeile} />}
        </div>
        <div className="diagramm-werkzeuge">
          {werkzeuge}
          <div className="umschalter" role="group" aria-label={t("diagramm.ansicht", { titel })}>
            <button type="button" aria-pressed={ansicht === "diagramm"} onClick={() => setzeAnsicht("diagramm")}>
              {bild ?? t("diagramm.diagramm")}
            </button>
            <button type="button" aria-pressed={ansicht === "tabelle"} onClick={() => setzeAnsicht("tabelle")}>
              {t("diagramm.tabelle")}
            </button>
          </div>
        </div>
      </div>
      {ansicht === "diagramm" ? (
        <>
          {/* Die Legende steht über dem Diagramm, damit sie mit ihm zusammen im Blick ist. */}
          {legende}
          {diagramm}
        </>
      ) : (
        tabelle
      )}
      {hinweis && <p className="diagramm-hinweis">{hinweis}</p>}
    </section>
  );
}
