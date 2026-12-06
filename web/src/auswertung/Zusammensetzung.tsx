import type { ExpressionSpecification } from "maplibre-gl";
import { useMemo, useState } from "react";
import { Legende, type LegendenEintrag } from "../components/Daten";
import { Auswahl } from "../components/Grundbausteine";
import { Tabelle, type Spalte } from "../components/Struktur";
import { LeerZustand } from "../components/Zustaende";
import { achse, Diagramm, diagrammFarben, DiagrammTafel, tippZeilen, tooltip, type DiagrammFarben, type Option } from "../diagramme/Diagramm";
import { text } from "../foto/Ergebnisse";
import { useSprache } from "../i18n";
import { umfangVon } from "../karte/Gebiet";
import { farbwert, Karte, type KartenEbene, type Umfang } from "../karte/Karte";
import type { Dichteschaetzung, Indizes, Klasse, Zusammensetzung } from "./typen";

// Okabe-Ito ohne Schwarz. Weitere Klassen fallen in „Weitere“.
const HOECHSTENS = 7;
const WEITERE = "weitere";

interface Reihe {
  key: string;
  name: string;
  farbe: string;
}

function reihenAus(klassen: Klasse[], f: DiagrammFarben, sprache: "de" | "en", weitere: string): Reihe[] {
  const reihen = klassen.slice(0, HOECHSTENS).map((k, i) => ({
    key: k.key,
    name: k.kind === "taxon" ? (k.scientific_name ?? text(k.label, sprache)) : text(k.label, sprache),
    farbe: f.daten[i] ?? f.textZwei,
  }));
  if (klassen.length > HOECHSTENS) reihen.push({ key: WEITERE, name: weitere, farbe: farbwert("grau-300", "#aab2ae") });
  return reihen;
}

function anteil(shares: Record<string, number>, reihe: Reihe, klassen: Klasse[]): number {
  if (reihe.key !== WEITERE) return shares[reihe.key] ?? 0;
  return klassen.slice(HOECHSTENS).reduce((s, k) => s + (shares[k.key] ?? 0), 0);
}

function balkenOption(z: Zusammensetzung, reihen: Reihe[], f: DiagrammFarben, texte: { achse: string; tipp: (flaeche: string, reihe: string, wert: number) => string[] }): Option {
  const codes = z.plots.map((p) => p.code);
  return {
    animation: false,
    grid: { left: 56, right: 16, top: 16, bottom: 40 },
    xAxis: { type: "category", data: codes, ...achse(f), splitLine: { show: false } },
    yAxis: { type: "value", min: 0, max: 100, ...achse(f, texte.achse), nameGap: 40 },
    tooltip: tooltip(f, (p) => {
      const q = p as { seriesName: string; name: string; value: number };
      return tippZeilen(q.name, texte.tipp(q.name, q.seriesName, q.value));
    }),
    series: reihen.map((r) => ({
      type: "bar",
      name: r.name,
      stack: "anteile",
      barMaxWidth: 48,
      itemStyle: { color: r.farbe, borderColor: f.flaeche, borderWidth: 1 },
      emphasis: { focus: "series" },
      data: z.plots.map((p) => Math.round(anteil(p.shares, r, z.classes) * 1000) / 10),
    })),
  };
}

function waermeOption(bray: NonNullable<Zusammensetzung["bray_curtis"]>, f: DiagrammFarben, texte: { tipp: (a: string, b: string, wert: number) => string[] }, zahl: (w: number, s?: number) => string): Option {
  const n = bray.plots.length;
  const daten: { value: [number, number, number]; label: { color: string } }[] = [];
  bray.dissimilarity.forEach((zeile, i) =>
    zeile.forEach((wert, j) => daten.push({ value: [j, i, wert], label: { color: wert < 0.55 ? "#ffffff" : f.text } })),
  );
  return {
    animation: false,
    grid: { left: 56, right: 16, top: 8, bottom: 40 },
    xAxis: { type: "category", data: bray.plots, ...achse(f), splitLine: { show: false }, axisTick: { show: false } },
    yAxis: { type: "category", data: bray.plots, inverse: true, ...achse(f), splitLine: { show: false }, axisTick: { show: false } },
    visualMap: { show: false, min: 0, max: 1, inRange: { color: f.viridis } },
    tooltip: tooltip(f, (p) => {
      const [x, y, wert] = (p as { value: [number, number, number] }).value;
      return tippZeilen(`${bray.plots[y] ?? ""} · ${bray.plots[x] ?? ""}`, texte.tipp(bray.plots[y] ?? "", bray.plots[x] ?? "", wert));
    }),
    series: [
      {
        type: "heatmap",
        data: daten,
        itemStyle: { borderColor: f.flaeche, borderWidth: 2 },
        label: { show: n <= 10, fontFamily: f.schrift, fontSize: 12, formatter: (p: { value: [number, number, number] }) => zahl(p.value[2], 2) },
      },
    ],
  };
}

/*
 * Pfeile der Ordination. Nur deutliche Richtungen werden gezeigt, fast gleiche zu einem Pfeil
 * zusammengefasst. Diagramm und Legende nutzen dieselbe Reihenfolge, die Nummer an der Spitze
 * führt zum Namen in der Legende.
 */
export function ordinationsPfeile(o: NonNullable<Zusammensetzung["ordination"]>) {
  // Nur deutliche Richtungen als Pfeil. Kurze Pfeile drängen sich am Ursprung und sagen wenig.
  const alleLadungen = [...o.loadings]
    .map((l) => ({ key: l.key, x: l.axes[0] ?? 0, y: l.axes[1] ?? 0 }))
    .sort((a, b) => Math.hypot(b.x, b.y) - Math.hypot(a.x, a.y));
  const laengste = Math.hypot(alleLadungen[0]?.x ?? 0, alleLadungen[0]?.y ?? 0);
  const deutlich = alleLadungen.filter((l, i) => i < 2 || Math.hypot(l.x, l.y) >= laengste * 0.35).slice(0, 6);
  // Fast gleiche Richtungen zeigen einen Pfeil mit beiden Namen. Zwei Spitzen am selben Ort ließen
  // sich ihren Namen nicht zuordnen.
  const ladungen: { key: string; x: number; y: number; namen: string[] }[] = [];
  for (const l of deutlich) {
    const winkel = Math.atan2(l.y, l.x);
    const gleich = ladungen.find((g) => {
      const d = winkel - Math.atan2(g.y, g.x);
      return Math.abs(Math.atan2(Math.sin(d), Math.cos(d))) < 0.2 && Math.hypot(l.x, l.y) >= Math.hypot(g.x, g.y) * 0.75;
    });
    if (gleich) gleich.namen.push(l.key);
    else ladungen.push({ ...l, namen: [l.key] });
  }
  return { ladungen, laengste };
}

function ordinationOption(o: NonNullable<Zusammensetzung["ordination"]>, f: DiagrammFarben, texte: { x: string; y: string; tipp: (code: string, a: number, b: number) => string[] }): Option {
  const punkte = o.plots.map((p) => [p.axes[0] ?? 0, p.axes[1] ?? 0, p.code] as [number, number, string]);
  const weite = Math.max(...punkte.map((p) => Math.max(Math.abs(p[0]), Math.abs(p[1]))), 1e-6);
  const { ladungen, laengste } = ordinationsPfeile(o);
  const lang = Math.max(laengste, 1e-6);
  const faktor = (weite * 0.85) / lang;
  // Symmetrische Achsen mit runden Marken, gleicher Maßstab in beiden Richtungen.
  const stufe = weite * 1.3 > 1 ? 0.5 : 0.25;
  const grenze = Math.ceil((weite * 1.3) / stufe) * stufe;
  /*
   * Beschriftungen der Pfeile liegen hinter der Spitze. Überdecken sie einen Punkt, dessen
   * Kennung oder eine andere Beschriftung, rücken sie in Schritten von 16 Pixeln nach oben oder
   * unten, bis sie frei stehen.
   */
  type Kasten = { links: number; oben: number; rechts: number; unten: number };
  const schneidet = (a: Kasten, b: Kasten) => a.links < b.rechts && b.links < a.rechts && a.oben < b.unten && b.oben < a.unten;
  const beschriftungen = (coord: (v: [number, number]) => [number, number]) => {
    const start = coord([0, 0]);
    const belegt: Kasten[] = punkte.flatMap((p) => {
      const [x, y] = coord([p[0], p[1]]);
      return [
        { links: x - 8, oben: y - 8, rechts: x + 8, unten: y + 8 },
        { links: x + 10, oben: y - 9, rechts: x + 18 + p[2].length * 7.5, unten: y + 9 },
      ];
    });
    return ladungen.map((l, i) => {
      const ende = coord([l.x * faktor, l.y * faktor]);
      const winkel = Math.atan2(ende[1] - start[1], ende[0] - start[0]);
      // An der Spitze steht nur die Nummer. Der Name steht in der Legende unter dem Diagramm.
      const text = String(i + 1);
      const rechts = ende[0] >= start[0];
      const breite = text.length * 7.5 + 8;
      const kasten = ([x, y]: [number, number]): Kasten => ({
        links: rechts ? x : x - breite,
        oben: y - 9,
        rechts: rechts ? x + breite : x,
        unten: y + 9,
      });
      // Zuerst weiter in Pfeilrichtung, dann seitlich, damit der Name an seiner Spitze bleibt.
      const entlang = [8, 20, 32, 44].map((d): [number, number] => [ende[0] + Math.cos(winkel) * d, ende[1] + Math.sin(winkel) * d]);
      const grund = entlang[0] ?? [ende[0], ende[1]];
      const seitlich = [16, -16, 32, -32].map((d): [number, number] => [grund[0], grund[1] + d]);
      const lage = [...entlang, ...seitlich].find((v) => !belegt.some((b) => schneidet(b, kasten(v)))) ?? grund;
      belegt.push(kasten(lage));
      // Rückt ein Name seitlich von seiner Spitze ab, führt eine feine Linie zu ihm zurück.
      return { i, text, x: lage[0], y: lage[1], rechts, abgerueckt: !entlang.includes(lage) };
    });
  };
  return {
    animation: false,
    grid: { left: 56, right: 24, top: 16, bottom: 48 },
    xAxis: { type: "value", min: -grenze, max: grenze, interval: grenze / 2, ...achse(f, texte.x) },
    yAxis: { type: "value", min: -grenze, max: grenze, interval: grenze / 2, ...achse(f, texte.y), nameGap: 40 },
    tooltip: tooltip(f, (p) => {
      const q = p as { seriesName: string; value: [number, number, string] };
      if (q.seriesName !== "flaechen") return "";
      return tippZeilen(q.value[2], texte.tipp(q.value[2], q.value[0], q.value[1]));
    }),
    series: [
      {
        type: "custom",
        name: "ladungen",
        silent: true,
        renderItem: (_p: unknown, api: { value: (i: number) => number; coord: (v: [number, number]) => [number, number] }) => {
          const index = api.value(2);
          const l = ladungen[index];
          if (!l) return null;
          const start = api.coord([0, 0]);
          const ende = api.coord([l.x * faktor, l.y * faktor]);
          const winkel = Math.atan2(ende[1] - start[1], ende[0] - start[0]);
          const spitze = (seite: number): [number, number] => [
            ende[0] - Math.cos(winkel + seite * 0.45) * 8,
            ende[1] - Math.sin(winkel + seite * 0.45) * 8,
          ];
          const lage = beschriftungen(api.coord)[index];
          return {
            type: "group",
            children: [
              { type: "line", shape: { x1: start[0], y1: start[1], x2: ende[0], y2: ende[1] }, style: { stroke: f.textZwei, lineWidth: 1.5 } },
              ...(lage?.abgerueckt
                ? [{ type: "line", shape: { x1: ende[0], y1: ende[1], x2: lage.x, y2: lage.y }, style: { stroke: f.textZwei, lineWidth: 1, lineDash: [2, 2] } }]
                : []),
              { type: "polygon", shape: { points: [ende, spitze(1), spitze(-1)] }, style: { fill: f.textZwei } },
              {
                type: "text",
                x: lage?.x ?? ende[0],
                y: lage?.y ?? ende[1],
                // Über allen Pfeilen und hinterlegt, damit kein Pfeil den Namen kreuzt.
                z2: 10,
                style: {
                  text: lage?.text ?? l.key,
                  fill: f.textZwei,
                  // Fett und grau, damit Pfeilnummern nicht wie Namen der Probeflächen wirken.
                  font: `600 12px ${f.schrift}`,
                  align: lage?.rechts === false ? "right" : "left",
                  verticalAlign: "middle",
                  backgroundColor: f.flaeche,
                  padding: [1, 3],
                },
              },
            ],
          };
        },
        data: ladungen.map((l, i) => [l.x * faktor, l.y * faktor, i]),
        z: 1,
      },
      {
        type: "scatter",
        name: "flaechen",
        symbolSize: 12,
        itemStyle: { color: f.akzent, borderColor: f.flaeche, borderWidth: 2 },
        label: { show: true, position: "right", distance: 6, formatter: (p: { value: [number, number, string] }) => p.value[2], color: f.text, fontFamily: f.schrift, fontSize: 12, fontWeight: 600, backgroundColor: f.flaeche, padding: [1, 3] },
        data: punkte,
        z: 3,
      },
    ],
  };
}

type Kennzahl = "shannon" | "simpson" | "richness" | "evenness" | "dichte";

/* Mittelpunkt des äußeren Rings einer Fläche, für Punkt und Beschriftung. */
function mittelpunkt(geometrie: GeoJSON.Geometry | null): [number, number] | null {
  const ring =
    geometrie?.type === "Polygon" ? geometrie.coordinates[0] : geometrie?.type === "MultiPolygon" ? geometrie.coordinates[0]?.[0] : null;
  if (geometrie?.type === "Point") return [geometrie.coordinates[0] ?? 0, geometrie.coordinates[1] ?? 0];
  if (!ring?.length) return null;
  const punkte = ring.slice(0, -1).length ? ring.slice(0, -1) : ring;
  let x = 0;
  let y = 0;
  for (const p of punkte) {
    x += p[0] ?? 0;
    y += p[1] ?? 0;
  }
  return [x / punkte.length, y / punkte.length];
}

function Flaechenkarte({
  zusammensetzung,
  flaechen,
  gebiet,
  dichte,
}: {
  zusammensetzung: Zusammensetzung;
  flaechen: GeoJSON.FeatureCollection;
  gebiet: GeoJSON.Geometry | null;
  dichte: Dichteschaetzung | undefined;
}) {
  const { t, zahl } = useSprache();
  const [kennzahl, setzeKennzahl] = useState<Kennzahl>("shannon");
  const werte = useMemo(() => {
    const karte = new Map<string, number | null>();
    for (const p of zusammensetzung.plots) {
      karte.set(p.plot_id, kennzahl === "dichte" ? null : (p.indices[kennzahl as keyof Indizes] ?? null));
    }
    if (kennzahl === "dichte") for (const p of dichte?.plots ?? []) karte.set(p.plot_id, p.density);
    return karte;
  }, [zusammensetzung, kennzahl, dichte]);
  const kennungen = useMemo(() => new Map(zusammensetzung.plots.map((p) => [p.plot_id, p.code])), [zusammensetzung]);
  const zahlen = [...werte.values()].filter((w): w is number => w !== null);
  /*
   * Die Skala beginnt bei null und reicht bis zum möglichen Höchstwert, damit kleine Unterschiede
   * nicht als Gegensatz erscheinen. Für Shannon ist das der Logarithmus der größten Klassenzahl.
   */
  const groessteZahl = Math.max(1, ...zusammensetzung.plots.map((p) => p.indices.richness ?? 0));
  const min = 0;
  const max =
    kennzahl === "simpson" || kennzahl === "evenness"
      ? 1
      : kennzahl === "shannon"
        ? Math.max(Math.log(Math.max(2, groessteZahl)), ...zahlen)
        : Math.max(1, ...zahlen);
  const viridis = diagrammFarben().viridis;
  const daten: GeoJSON.FeatureCollection = useMemo(
    () => ({
      type: "FeatureCollection",
      features: flaechen.features.map((m) => ({
        ...m,
        properties: { ...m.properties, wert: werte.get(String(m.id)) ?? null, kennung: kennungen.get(String(m.id)) ?? null },
      })),
    }),
    [flaechen, werte, kennungen],
  );
  const stufen: (number | string)[] = [];
  viridis.forEach((farbe, i) => stufen.push(min + ((max - min || 1) * i) / (viridis.length - 1), farbe));
  const grau = farbwert("grau-300", "#aab2ae");
  const fuellung = (zahlen.length
    ? ["case", ["==", ["typeof", ["get", "wert"]], "number"], ["interpolate", ["linear"], ["get", "wert"], ...stufen], grau]
    : grau) as unknown as ExpressionSpecification;
  const stellen = kennzahl === "richness" ? 0 : 2;
  // Probeflächen sind im Maßstab der Erhebung oft nur wenige Pixel groß. Ein Kreis in der Mitte
  // trägt die Farbe in lesbarer Größe, die Fläche selbst bleibt als Umriss. Die Beschriftung nennt
  // Kennung und Wert, damit die Karte auch ohne feine Farbunterschiede lesbar ist.
  const mitten: GeoJSON.FeatureCollection = useMemo(
    () => ({
      type: "FeatureCollection",
      features: daten.features.flatMap((m) => {
        const mitte = mittelpunkt(m.geometry);
        const wert = m.properties?.wert as unknown;
        const etikett = typeof wert === "number" ? `${String(m.properties?.kennung ?? "")} ${zahl(wert, stellen)}` : m.properties?.kennung;
        return mitte
          ? [{ type: "Feature" as const, id: m.id, geometry: { type: "Point" as const, coordinates: mitte }, properties: { ...m.properties, etikett } }]
          : [];
      }),
    }),
    [daten, zahl, stellen],
  );
  const ebenen: KartenEbene[] = [
    ...(gebiet ? [{ id: "gebiet", art: "flaechen" as const, daten: { type: "Feature" as const, geometry: gebiet, properties: {} }, farbe: farbwert("text-zwei", "#4b5550"), deckkraft: 0.04, gestrichelt: true }] : []),
    { id: "kennzahl", art: "flaechen", daten, farbe: fuellung, rand: farbwert("text", "#161a18"), deckkraft: 0.9 },
    { id: "kennzahl-mitte", art: "punkte", daten: mitten, farbe: fuellung, rand: farbwert("text", "#161a18"), radius: 9, etikett: "etikett" },
  ];
  // Ausschnitt über Gebiet und Probeflächen, damit die Grenze der Erhebung ganz zu sehen ist.
  const umfang: Umfang | null = useMemo(() => {
    const geometrien = [...flaechen.features.map((m) => m.geometry), gebiet].filter(Boolean) as GeoJSON.Geometry[];
    const alle = umfangVon({ type: "GeometryCollection", geometries: geometrien });
    if (!alle) return null;
    const rand = Math.max(alle[2] - alle[0], alle[3] - alle[1], 0.0004) * 0.05;
    return [alle[0] - rand, alle[1] - rand, alle[2] + rand, alle[3] + rand];
  }, [flaechen, gebiet]);
  const namen: Record<Kennzahl, string> = {
    shannon: t("kennzahl.shannon"),
    simpson: t("kennzahl.simpson"),
    richness: t("kennzahl.klassenzahl"),
    evenness: t("kennzahl.gleichmaessigkeit"),
    dichte: t("kennzahl.dichte"),
  };
  const zeilen = [...werte.entries()].map(([id, wert]) => ({ id, code: kennungen.get(id) ?? id, wert }));
  return (
    <DiagrammTafel
      titel={t("zusammensetzung.karte")}
      bild={t("diagramm.karte")}
      unterzeile={t("zusammensetzung.karteText", { kennzahl: namen[kennzahl] })}
      werkzeuge={
        <Auswahl
          beschriftung={t("zusammensetzung.kennzahl")}
          value={kennzahl}
          onChange={(e) => setzeKennzahl(e.target.value as Kennzahl)}
          optionen={(Object.keys(namen) as Kennzahl[]).filter((k) => k !== "dichte" || dichte?.plots.length).map((k) => ({ wert: k, text: namen[k] }))}
        />
      }
      diagramm={<Karte beschriftung={t("zusammensetzung.karteBeschriftung", { kennzahl: namen[kennzahl] })} ebenen={ebenen} umfang={umfang} hoehe={320} />}
      legende={
        <Legende
          titel={namen[kennzahl]}
          verlauf={{ von: zahlen.length ? zahl(min, stellen) : "", bis: zahlen.length ? zahl(max, stellen) : "" }}
          eintraege={[{ text: t("zusammensetzung.ohneWert"), farbe: grau }]}
        />
      }
      tabelle={
        <Tabelle
          spalten={[
            { id: "code", titel: t("dichte.probeflaeche"), wert: (z) => z.code },
            { id: "wert", titel: namen[kennzahl], wert: (z) => z.wert, anzeige: (z) => (z.wert === null ? t("zusammensetzung.ohneWert") : zahl(z.wert, stellen)), zahl: true },
          ]}
          zeilen={zeilen}
          schluessel={(z) => z.id}
          beschriftung={t("zusammensetzung.karte")}
        />
      }
    />
  );
}

export function ZusammensetzungTafel({
  zusammensetzung: z,
  flaechen,
  gebiet,
  dichte,
}: {
  zusammensetzung: Zusammensetzung;
  flaechen: GeoJSON.FeatureCollection | undefined;
  gebiet: GeoJSON.Geometry | null;
  dichte: Dichteschaetzung | undefined;
}) {
  const { t, sprache, zahl, prozent } = useSprache();
  const f = useMemo(() => diagrammFarben(), []);
  const reihen = useMemo(() => reihenAus(z.classes, f, sprache, t("zusammensetzung.weitere")), [z.classes, f, sprache, t]);
  const alleNamen = useMemo(
    () => new Map(z.classes.map((k) => [k.key, k.kind === "taxon" ? (k.scientific_name ?? text(k.label, sprache)) : text(k.label, sprache)])),
    [z.classes, sprache],
  );
  const balken = useMemo(
    () =>
      balkenOption(z, reihen, f, {
        achse: t("zusammensetzung.anteilAchse"),
        tipp: (_flaeche, reihe, wert) => [t("zusammensetzung.tippAnteil", { klasse: reihe, wert: zahl(wert, 1) })],
      }),
    [z, reihen, f, t, zahl],
  );
  const waerme = useMemo(
    () =>
      z.bray_curtis
        ? waermeOption(z.bray_curtis, f, { tipp: (_a, _b, wert) => [t("zusammensetzung.tippBray", { wert: zahl(wert, 2) })] }, zahl)
        : null,
    [z, f, t, zahl],
  );
  const ordination = useMemo(
    () =>
      z.ordination
        ? ordinationOption(z.ordination, f, {
            x: t("zusammensetzung.achse", { nummer: 1, anteil: prozent(z.ordination.explained[0] ?? 0) }),
            y: t("zusammensetzung.achse", { nummer: 2, anteil: prozent(z.ordination.explained[1] ?? 0) }),
            tipp: (_code, a, b) => [t("zusammensetzung.tippOrdination", { a: zahl(a, 2), b: zahl(b, 2) })],
          })
        : null,
    [z, f, t, zahl, prozent],
  );
  const legende: LegendenEintrag[] = reihen.map((r) => ({ text: r.name, farbe: r.farbe }));
  const anteilSpalten: Spalte<Zusammensetzung["plots"][number]>[] = [
    { id: "code", titel: t("dichte.probeflaeche"), wert: (p) => p.code },
    { id: "fotos", titel: t("zusammensetzung.draufsichten"), wert: (p) => p.analysed_photos, zahl: true },
    ...z.classes.map((k) => ({
      id: k.key,
      titel: alleNamen.get(k.key) ?? k.key,
      wert: (p: Zusammensetzung["plots"][number]) => p.shares[k.key] ?? 0,
      anzeige: (p: Zusammensetzung["plots"][number]) => prozent(p.shares[k.key] ?? 0, 1),
      zahl: true,
    })),
    { id: "shannon", titel: t("kennzahl.shannon"), wert: (p) => p.indices.shannon, anzeige: (p) => (p.indices.shannon === null ? "" : zahl(p.indices.shannon, 2)), zahl: true },
  ];
  const gefuellt = z.plots.filter((p) => Object.keys(p.shares).length > 0);
  return (
    <section id="zusammensetzung" className="tafel auswertung-abschnitt" aria-labelledby="titel-zusammensetzung">
      <div className="abschnitt-kopf">
        <div>
          <h2 id="titel-zusammensetzung">{t("auswertung.zusammensetzung")}</h2>
          <p className="abschnitt-text">{text(z.share_note, sprache)}</p>
        </div>
        <dl className="kennzahlen-klein" aria-label={t("zusammensetzung.gamma")}>
          <div>
            <dt>{t("kennzahl.klassenzahl")}</dt>
            <dd>{zahl(z.gamma.richness)}</dd>
          </div>
          <div>
            <dt>{t("kennzahl.shannon")}</dt>
            <dd>{z.gamma.shannon === null ? t("arten.keineAngabe") : zahl(z.gamma.shannon, 2)}</dd>
          </div>
          <div>
            <dt>{t("kennzahl.simpson")}</dt>
            <dd>{z.gamma.simpson === null ? t("arten.keineAngabe") : zahl(z.gamma.simpson, 2)}</dd>
          </div>
        </dl>
      </div>
      {!gefuellt.length ? (
        <LeerZustand titel={t("zusammensetzung.keine")} text={t("zusammensetzung.keineText")} />
      ) : (
        <div className="diagramm-raster">
          <DiagrammTafel
            titel={t("zusammensetzung.balken")}
            unterzeile={t("zusammensetzung.balkenText")}
            diagramm={<Diagramm option={balken} beschriftung={t("zusammensetzung.balken")} hoehe={300} />}
            legende={<Legende titel={t("zusammensetzung.klassen")} eintraege={legende} />}
            tabelle={<Tabelle spalten={anteilSpalten} zeilen={z.plots} schluessel={(p) => p.plot_id} beschriftung={t("zusammensetzung.balken")} />}
            hinweis={text(z.index_note, sprache)}
          />
          <DiagrammTafel
            titel={t("zusammensetzung.bray")}
            unterzeile={t("zusammensetzung.brayText")}
            diagramm={
              waerme && z.bray_curtis ? (
                <Diagramm option={waerme} beschriftung={t("zusammensetzung.bray")} hoehe={Math.min(360, 64 + z.bray_curtis.plots.length * 48)} />
              ) : (
                <p className="leiste-hinweis">{t("zusammensetzung.brayZuWenig")}</p>
              )
            }
            legende={waerme ? <Legende titel={t("zusammensetzung.unaehnlichkeit")} verlauf={{ von: zahl(0), bis: zahl(1) }} /> : undefined}
            tabelle={
              z.bray_curtis ? (
                <Tabelle
                  spalten={[
                    { id: "code", titel: t("dichte.probeflaeche"), wert: (r: { code: string; werte: number[] }) => r.code },
                    ...z.bray_curtis.plots.map((code, j) => ({
                      id: `b-${code}`,
                      titel: code,
                      wert: (r: { code: string; werte: number[] }) => r.werte[j] ?? null,
                      anzeige: (r: { code: string; werte: number[] }) => zahl(r.werte[j] ?? 0, 2),
                      zahl: true,
                    })),
                  ]}
                  zeilen={z.bray_curtis.plots.map((code, i) => ({ code, werte: z.bray_curtis?.dissimilarity[i] ?? [] }))}
                  schluessel={(r) => r.code}
                  beschriftung={t("zusammensetzung.bray")}
                />
              ) : (
                <p className="leiste-hinweis">{t("zusammensetzung.brayZuWenig")}</p>
              )
            }
          />
          <DiagrammTafel
            titel={t("zusammensetzung.ordination")}
            unterzeile={z.ordination ? t("zusammensetzung.ordinationText") : undefined}
            diagramm={
              ordination ? (
                <>
                  <div className="ordination-quadrat">
                    <Diagramm option={ordination} beschriftung={t("zusammensetzung.ordination")} hoehe={400} />
                  </div>
                  {z.ordination && (
                    <ol className="pfeil-legende" aria-label={t("zusammensetzung.pfeile")}>
                      {ordinationsPfeile(z.ordination).ladungen.map((l, i) => (
                        <li key={l.key}>
                          <span className="pfeil-nummer" aria-hidden="true">{i + 1}</span>
                          {l.namen.map((k) => alleNamen.get(k) ?? k).join(", ")}
                        </li>
                      ))}
                    </ol>
                  )}
                </>
              ) : (
                <p className="leiste-hinweis">{t("zusammensetzung.ordinationZuWenig")}</p>
              )
            }
            tabelle={
              z.ordination ? (
                <Tabelle
                  spalten={[
                    { id: "code", titel: t("dichte.probeflaeche"), wert: (p: { code: string; axes: number[] }) => p.code },
                    { id: "a1", titel: t("zusammensetzung.achseKurz", { nummer: 1 }), wert: (p: { axes: number[] }) => p.axes[0] ?? null, anzeige: (p: { axes: number[] }) => zahl(p.axes[0] ?? 0, 3), zahl: true },
                    { id: "a2", titel: t("zusammensetzung.achseKurz", { nummer: 2 }), wert: (p: { axes: number[] }) => p.axes[1] ?? null, anzeige: (p: { axes: number[] }) => zahl(p.axes[1] ?? 0, 3), zahl: true },
                  ]}
                  zeilen={z.ordination.plots}
                  schluessel={(p) => p.code}
                  beschriftung={t("zusammensetzung.ordination")}
                />
              ) : (
                <p className="leiste-hinweis">{t("zusammensetzung.ordinationZuWenig")}</p>
              )
            }
            hinweis={
              z.ordination
                ? `${t("zusammensetzung.ordinationHinweis")}${z.ordination.plots.length === 3 ? ` ${t("zusammensetzung.ordinationDrei")}` : ""}`
                : undefined
            }
          />
          {flaechen && flaechen.features.length > 0 && <Flaechenkarte zusammensetzung={z} flaechen={flaechen} gebiet={gebiet} dichte={dichte} />}
        </div>
      )}
    </section>
  );
}
