import { achse, diagrammFarben, tippZeilen, tooltip, type DiagrammFarben, type Option } from "../diagramme/Diagramm";
import type { Mengenstufe, Zuverlaessigkeitsklasse } from "./typen";

/*
 * Diagramme des Validierungsberichts. Farben nach Okabe-Ito, jede Bedeutung hat auf der Seite
 * ihre eigene Farbe. Vor der Kalibrierung Blau (daten-1), nach der Kalibrierung Zinnober
 * (daten-6), Vorhersagemengen ohne Vorwissen Rotpurpur (daten-4) mit runden Punkten, mit
 * Vorwissen Blaugrün (daten-3) mit Rauten. Rotpurpur und Blaugrün liegen bei Grünschwäche nah
 * beieinander, die Form der Punkte trennt sie zusätzlich. Diagonale und Soll bleiben grau.
 */

export const REIHE = { vorher: 0, nachher: 5, ohne: 3, mit: 2 } as const;

export interface Reihe<T> {
  name: string;
  farbe: string;
  punkte: T[];
  /** Form der Punkte, wenn die Farbe allein bei Farbfehlsichtigkeit nicht genügt. */
  form?: "circle" | "diamond";
}

const grundgitter = { left: 56, right: 24, top: 16, bottom: 48, containLabel: false };

function mitDeckkraft(farbe: string, deckkraft: number): string {
  const wert = farbe.replace("#", "");
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(wert.slice(i, i + 2), 16));
  return `rgb(${r} ${g} ${b} / ${deckkraft})`;
}

/* Zuverlässigkeit mit Diagonale und darunter die Zahl der Bilder je Klasse. */
/* Klassen mit weniger Bildern tragen keine Aussage über den Verlauf. */
export const MINDESTENS_BILDER = 5;

const Z_95 = 1.959963984540054;

/* 95-%-Intervall nach Wilson für einen Anteil aus k Treffern unter n, wie auf dem Server. */
export function wilson(treffer: number, n: number): [number, number] {
  const p = treffer / n;
  const nenner = 1 + (Z_95 * Z_95) / n;
  const mitte = (p + (Z_95 * Z_95) / (2 * n)) / nenner;
  const breite = (Z_95 * Math.sqrt((p * (1 - p)) / n + (Z_95 * Z_95) / (4 * n * n))) / nenner;
  return [treffer === 0 ? 0 : Math.max(0, mitte - breite), treffer === n ? 1 : Math.min(1, mitte + breite)];
}

/* Intervall der Trefferquote einer Klasse. Die Quote ist ein Anteil ganzer Bilder. */
export function klassenIntervall(k: Zuverlaessigkeitsklasse): [number, number] {
  return wilson(Math.round(k.trefferquote * k.anzahl), k.anzahl);
}

export function zuverlaessigkeitOption(
  reihen: Reihe<Zuverlaessigkeitsklasse>[],
  texte: { x: string; y: string; anzahl: string; tipp: (r: string, k: Zuverlaessigkeitsklasse) => string[] },
  f: DiagrammFarben = diagrammFarben(),
): Option {
  const zaehlung = reihen[reihen.length - 1];
  const groesste = Math.max(1, ...reihen.flatMap((r) => r.punkte.map((k) => k.anzahl)));
  const teile = reihen.flatMap((reihe) => [
    { reihe, duenn: false, klassen: reihe.punkte.filter((k) => k.anzahl >= MINDESTENS_BILDER) },
    { reihe, duenn: true, klassen: reihe.punkte.filter((k) => k.anzahl < MINDESTENS_BILDER) },
  ]);
  return {
    animation: false,
    grid: [
      { ...grundgitter, bottom: 116 },
      { left: 56, right: 24, height: 44, bottom: 40 },
    ],
    xAxis: [
      { type: "value", min: 0, max: 1, gridIndex: 0, ...achse(f), axisLabel: { show: false }, name: undefined },
      { type: "value", min: 0, max: 1, gridIndex: 1, ...achse(f, texte.x), splitLine: { show: false } },
    ],
    yAxis: [
      {
        type: "value",
        min: 0,
        max: 1,
        interval: 0.2,
        gridIndex: 0,
        ...achse(f, texte.y),
        nameGap: 40,
      },
      {
        type: "value",
        gridIndex: 1,
        ...achse(f),
        min: 0,
        splitNumber: 1,
        splitLine: { show: false },
        name: texte.anzahl,
        nameLocation: "end",
        nameGap: 12,
        nameRotate: 0,
        nameTextStyle: { color: f.textZwei, fontFamily: f.schrift, fontSize: 12, align: "left", padding: [0, 0, 0, -48] },
      },
    ],
    tooltip: tooltip(f, (p) => {
      const { seriesIndex = 0, dataIndex } = p as { seriesIndex?: number; dataIndex: number };
      const teil = teile[seriesIndex];
      const klasse = teil?.klassen[dataIndex];
      return teil && klasse ? tippZeilen(teil.reihe.name, texte.tipp(teil.reihe.name, klasse)) : "";
    }),
    series: [
      // Die Linie verbindet nur Klassen mit mindestens fünf Bildern. Dünner belegte Klassen stehen
      // als hohle Punkte ohne Linie, damit ein Ausreißer aus wenigen Bildern keinen Verlauf vortäuscht.
      ...teile.map(({ reihe: r, klassen, duenn }) => ({
        type: duenn ? "scatter" : "line",
        name: r.name,
        xAxisIndex: 0,
        yAxisIndex: 0,
        data: klassen.map((k) => [k.wahrscheinlichkeit, k.trefferquote, k.anzahl]),
        symbol: "circle",
        // Hohle Punkte sind klein und treten zurück. Sie liegen hinter den Linien, damit der Verlauf
        // der gut belegten Klassen lesbar bleibt, auch wo hohle Punkte beider Reihen bei 0 oder 1 liegen.
        symbolSize: duenn ? 7 : (wert: number[]) => 6 + 10 * Math.sqrt((wert[2] ?? 0) / groesste),
        ...(duenn ? {} : { lineStyle: { color: r.farbe, width: 2, opacity: 0.7 } }),
        itemStyle: duenn
          ? { color: mitDeckkraft(r.farbe, 0.08), borderColor: mitDeckkraft(r.farbe, 0.7), borderWidth: 1.25 }
          : { color: r.farbe, borderColor: f.flaeche, borderWidth: 2 },
        // Punkte mit Anteil 0 oder 1 ragen über den Rand der Fläche, statt halbiert zu werden.
        clip: false,
        z: duenn ? 2 : 3,
      })),
      {
        type: "line",
        name: "diagonale",
        silent: true,
        xAxisIndex: 0,
        yAxisIndex: 0,
        data: [
          [0, 0],
          [1, 1],
        ],
        symbol: "none",
        lineStyle: { color: f.textZwei, type: "dashed", width: 1.5, opacity: 0.8 },
        z: 1,
      },
      {
        type: "custom",
        name: "anzahl",
        silent: true,
        xAxisIndex: 1,
        yAxisIndex: 1,
        renderItem: (
          _params: unknown,
          api: { value: (i: number) => number; coord: (v: [number, number]) => [number, number] },
        ) => {
          const links = api.coord([api.value(0), 0]);
          const rechts = api.coord([api.value(1), api.value(2)]);
          return {
            type: "rect",
            shape: { x: links[0] + 1, y: rechts[1], width: Math.max(rechts[0] - links[0] - 2, 1), height: links[1] - rechts[1] },
            style: { fill: f.textZwei, opacity: 0.55 },
          };
        },
        encode: { x: [0, 1], y: 2 },
        data: (zaehlung?.punkte ?? []).map((k) => [k.von ?? k.wahrscheinlichkeit - 0.05, k.bis ?? k.wahrscheinlichkeit + 0.05, k.anzahl]),
      },
      // 95-%-Intervalle nach Wilson als Fehlerbalken, nur für Klassen mit genug Bildern. Die
      // hohlen Punkte dünner Klassen tragen ihr Intervall in Tooltip und Tabelle.
      ...reihen.map((r) => ({
        type: "custom",
        name: `${r.name} intervall`,
        silent: true,
        xAxisIndex: 0,
        yAxisIndex: 0,
        renderItem: (
          _params: unknown,
          api: { value: (i: number) => number; coord: (v: [number, number]) => [number, number] },
        ) => {
          const [x, oben] = api.coord([api.value(0), api.value(2)]);
          const unten = api.coord([api.value(0), api.value(1)])[1];
          const stil = { stroke: r.farbe, lineWidth: 1.25, opacity: 0.6 };
          return {
            type: "group",
            children: [
              { type: "line", shape: { x1: x, y1: oben, x2: x, y2: unten }, style: stil },
              { type: "line", shape: { x1: x - 4, y1: oben, x2: x + 4, y2: oben }, style: stil },
              { type: "line", shape: { x1: x - 4, y1: unten, x2: x + 4, y2: unten }, style: stil },
            ],
          };
        },
        encode: { x: 0, y: [1, 2] },
        data: r.punkte
          .filter((k) => k.anzahl >= MINDESTENS_BILDER)
          .map((k) => [k.wahrscheinlichkeit, ...klassenIntervall(k)]),
        clip: false,
        z: 2,
      })),
    ],
  };
}

/* Abdeckung gegen mittlere Größe der Vorhersagemengen, mit dem Soll je Niveau. */
export function mengenOption(
  reihen: Reihe<Mengenstufe>[],
  texte: { x: string; y: string; soll: string; niveau?: (wert: number) => string; tipp: (r: string, m: Mengenstufe) => string[] },
  f: DiagrammFarben = diagrammFarben(),
): Option {
  const alle = reihen.flatMap((r) => r.punkte);
  const groesste = Math.max(1, ...alle.map((m) => m.mittlere_groesse ?? 0));
  const kleinsteMenge = Math.min(groesste, ...alle.map((m) => m.mittlere_groesse ?? 0));
  const kleinste = Math.min(...alle.map((m) => Math.min(m.abdeckung ?? 1, m.niveau)));
  // Die Achsen umschließen die Punkte eng, sonst kleben sie in einer Ecke.
  const unten = Math.max(0, Math.floor((kleinste - 0.05) * 20) / 20);
  // Volle Schritte an der Achse, damit keine Teilmarke wie 21 neben der 20 steht.
  const schritt = groesste - kleinsteMenge > 10 ? 5 : groesste - kleinsteMenge > 3 ? 1 : 0.5;
  const links = Math.max(0, Math.floor((kleinsteMenge - schritt / 2) / schritt) * schritt);
  const rechts = Math.ceil((groesste + schritt / 2) / schritt) * schritt;
  const beschriftung = (r: Reihe<Mengenstufe>) => (p: { dataIndex: number }) => {
    const niveau = r.punkte[p.dataIndex]?.niveau ?? 0;
    return texte.niveau ? texte.niveau(niveau) : `${Math.round(niveau * 100)} %`;
  };
  return {
    animation: false,
    grid: { ...grundgitter, top: 28, right: 56 },
    xAxis: { type: "value", min: links, max: rechts, interval: schritt, ...achse(f, texte.x) },
    // Die Achse zeigt Prozent wie die Beschriftung der Punkte.
    yAxis: {
      type: "value",
      min: unten,
      max: 1,
      ...achse(f, texte.y),
      axisLabel: { ...achse(f, texte.y).axisLabel, formatter: (wert: number) => (texte.niveau ? texte.niveau(wert) : `${Math.round(wert * 100)} %`) },
      nameGap: 48,
    },
    tooltip: tooltip(f, (p) => {
      const { seriesIndex = 0, dataIndex } = p as { seriesIndex?: number; dataIndex: number };
      const reihe = reihen[Math.floor(seriesIndex / 2)];
      const stufe = reihe?.punkte[dataIndex];
      return reihe && stufe ? tippZeilen(reihe.name, texte.tipp(reihe.name, stufe)) : "";
    }),
    series: reihen.flatMap((r) => [
      {
        type: "line",
        name: r.name,
        data: r.punkte.map((m) => [m.mittlere_groesse ?? 0, m.abdeckung ?? 0]),
        symbol: r.form ?? "circle",
        symbolSize: r.form === "diamond" ? 13 : 10,
        lineStyle: { color: r.farbe, width: 2 },
        itemStyle: { color: r.farbe, borderColor: f.flaeche, borderWidth: 2 },
        // Jeder Punkt trägt sein Niveau, so ist er ohne den Umweg über das Soll zuzuordnen.
        label: {
          show: true,
          position: "top",
          distance: 8,
          formatter: beschriftung(r),
          color: f.textZwei,
          fontFamily: f.schrift,
          fontSize: 12,
        },
        z: 3,
      },
      {
        // Das Soll als kurzer grauer Strich auf der Höhe des Niveaus, mit einer feinen
        // gepunkteten Linie zum gemessenen Punkt. So ist der Abstand zum Soll direkt zu sehen.
        type: "scatter",
        name: `${r.name} ${texte.soll}`,
        silent: true,
        data: r.punkte.map((m) => [m.mittlere_groesse ?? 0, m.niveau]),
        symbol: "rect",
        symbolSize: [18, 3],
        itemStyle: { color: f.textZwei },
        markLine: {
          silent: true,
          symbol: "none",
          label: { show: false },
          lineStyle: { color: f.rand, width: 1.5, type: "dotted" },
          data: r.punkte
            .filter((m) => m.abdeckung !== null)
            .map((m) => [
              { coord: [m.mittlere_groesse ?? 0, m.niveau] },
              { coord: [m.mittlere_groesse ?? 0, m.abdeckung ?? m.niveau] },
            ]),
        },
        z: 2,
      },
    ]),
  };
}

/* Genauigkeit der sichersten Anteile, wenn die Anwendung sich bei den übrigen enthält. */
export function enthaltungOption(
  punkte: { abdeckung: number; genauigkeit: number }[],
  texte: { x: string; y: string; reihe: string; tipp: (p: { abdeckung: number; genauigkeit: number }) => string[] },
  f: DiagrammFarben = diagrammFarben(),
): Option {
  const kleinste = Math.min(...punkte.map((p) => p.genauigkeit), 1);
  return {
    animation: false,
    grid: grundgitter,
    xAxis: { type: "value", min: 0, max: 1, ...achse(f, texte.x) },
    yAxis: { type: "value", min: Math.max(0, Math.floor((kleinste - 0.05) * 10) / 10), max: 1, ...achse(f, texte.y), nameGap: 40 },
    tooltip: tooltip(f, (p) => {
      const punkt = punkte[(p as { dataIndex: number }).dataIndex];
      return punkt ? tippZeilen(texte.reihe, texte.tipp(punkt)) : "";
    }),
    series: [
      {
        type: "line",
        name: texte.reihe,
        data: punkte.map((p) => [p.abdeckung, p.genauigkeit]),
        symbol: "circle",
        symbolSize: 8,
        lineStyle: { color: f.akzent, width: 2 },
        itemStyle: { color: f.akzent, borderColor: f.flaeche, borderWidth: 2 },
        areaStyle: { color: f.akzentSchwach, opacity: 0.6 },
      },
    ],
  };
}

/* Verwechslungsmatrix, Zeilen richtig, Spalten vorhergesagt, Anteil je Zeile in viridis. */
export function matrixOption(
  klassen: string[],
  namen: string[],
  matrix: number[][],
  texte: { x: string; y: string; tipp: (richtig: string, vorhergesagt: string, anzahl: number, anteil: number) => string[] },
  f: DiagrammFarben = diagrammFarben(),
): Option {
  const daten: [number, number, number, number][] = [];
  matrix.forEach((zeile, i) => {
    const summe = zeile.reduce((a, b) => a + b, 0) || 1;
    zeile.forEach((wert, j) => daten.push([j, i, wert / summe, wert]));
  });
  return {
    animation: false,
    grid: { left: 112, right: 24, top: 16, bottom: 72 },
    xAxis: { type: "category", data: namen, ...achse(f, texte.x), nameGap: 52, splitLine: { show: false }, axisLabel: { ...achse(f).axisLabel, interval: 0, rotate: 30 } },
    yAxis: { type: "category", data: namen, inverse: true, ...achse(f, texte.y), nameGap: 96, splitLine: { show: false } },
    visualMap: { show: false, min: 0, max: 1, dimension: 2, inRange: { color: f.viridis } },
    tooltip: tooltip(f, (p) => {
      const wert = (p as { value: [number, number, number, number] }).value;
      return tippZeilen(`${namen[wert[1]] ?? ""}`, texte.tipp(klassen[wert[1]] ?? "", namen[wert[0]] ?? "", wert[3], wert[2]));
    }),
    series: [
      {
        type: "heatmap",
        data: daten,
        itemStyle: { borderColor: f.flaeche, borderWidth: 2, borderRadius: 2 },
        label: {
          show: true,
          formatter: (p: { value: [number, number, number, number] }) => String(p.value[3]),
          fontFamily: f.schrift,
          fontSize: 12,
          color: "#ffffff",
          textBorderColor: "rgba(0,0,0,0.45)",
          textBorderWidth: 2,
        },
      },
    ],
  };
}
