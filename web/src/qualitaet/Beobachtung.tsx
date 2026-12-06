import { useQuery } from "@tanstack/react-query";
import { GitCompareArrows } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { Auswahl, Meldung } from "../components/Grundbausteine";
import { Legende } from "../components/Daten";
import { Tabelle } from "../components/Struktur";
import { FehlerZustand, LeerZustand, Skelett } from "../components/Zustaende";
import { achse, Diagramm, diagrammFarben, DiagrammTafel, tippZeilen, tooltip, type Option } from "../diagramme/Diagramm";
import { useSprache } from "../i18n";
import type { Projekt } from "../pages/Projekte";
import { Statusabzeichen } from "./Laeufe";
import { useFormat } from "./gemeinsam";
import type { Beobachtung, Beobachtungswoche, Nachtest } from "./typen";

/** Aktive Fassungen je Modell zum Zeitpunkt des Nachtests, auch aus älteren Einträgen. */
function staende(n: Nachtest): { modell: string; revision: string | null; fassung: number | null }[] {
  if (n.state.modelle) return n.state.modelle;
  return n.state.modell ? [{ modell: n.state.modell, revision: n.state.revision ?? null, fassung: n.state.fassung ?? null }] : [];
}

/*
 * Beobachtung im Betrieb: je Woche Median und Spanne der Wahrscheinlichkeit der ersten Art und
 * die mittlere Größe der Vorhersagemengen. Darunter die Nachtests auf dem Begutachtungs-Prüfsatz
 * nach jeder neuen Modellkonfiguration, jeweils mit dem Vorgänger zum Vergleich.
 */

export function beobachtungOption(
  wochen: Beobachtungswoche[],
  referenz: number | null,
  texte: { median: string; spanne: string; menge: string; bezug: string; wahrscheinlichkeit: string; arten: string; tipp: (w: Beobachtungswoche) => string[]; woche: (w: string) => string },
): Option {
  const f = diagrammFarben();
  const namen = wochen.map((w) => texte.woche(w.week));
  const median = f.daten[0] ?? f.akzent;
  const menge = f.daten[5] ?? f.akzent;
  return {
    animation: false,
    grid: { left: 56, right: 56, top: 24, bottom: 40 },
    xAxis: { type: "category", data: namen, ...achse(f), boundaryGap: false },
    yAxis: [
      { type: "value", min: 0, max: 1, interval: 0.2, ...achse(f, texte.wahrscheinlichkeit), nameGap: 40 },
      { type: "value", min: 0, ...achse(f, texte.arten), nameGap: 36, splitLine: { show: false } },
    ],
    tooltip: tooltip(f, (p) => {
      const liste = Array.isArray(p) ? p : [p];
      const index = (liste[0] as { dataIndex?: number } | undefined)?.dataIndex ?? 0;
      const w = wochen[index];
      return w ? tippZeilen(texte.woche(w.week), texte.tipp(w)) : "";
    }),
    series: [
      // Die Spanne vom 10. bis zum 90. Perzentil als gestapelte Fläche über einem unsichtbaren Sockel.
      { type: "line", name: "sockel", stack: "spanne", data: wochen.map((w) => w.p10), lineStyle: { opacity: 0 }, symbol: "none", silent: true },
      {
        type: "line",
        name: texte.spanne,
        stack: "spanne",
        data: wochen.map((w) => (w.p90 !== null && w.p10 !== null ? w.p90 - w.p10 : null)),
        lineStyle: { opacity: 0 },
        areaStyle: { color: median, opacity: 0.14 },
        symbol: "none",
        silent: true,
      },
      {
        type: "line",
        name: texte.median,
        data: wochen.map((w) => w.median),
        lineStyle: { color: median, width: 2 },
        itemStyle: { color: median },
        symbol: "circle",
        symbolSize: 7,
        markLine:
          referenz === null
            ? undefined
            : {
                silent: true,
                symbol: "none",
                label: { formatter: texte.bezug, color: f.textZwei, position: "insideEndTop" },
                lineStyle: { color: f.textZwei, type: "dashed", width: 1.5 },
                data: [{ yAxis: referenz }],
              },
      },
      {
        type: "line",
        name: texte.menge,
        yAxisIndex: 1,
        data: wochen.map((w) => w.set_size),
        lineStyle: { color: menge, width: 2, type: [6, 4] },
        itemStyle: { color: menge },
        symbol: "diamond",
        symbolSize: 8,
      },
    ],
  };
}

function Verlauf({ projekt }: { projekt: string }) {
  const { t, datum, zahl } = useSprache();
  const { anteil } = useFormat();
  const f = diagrammFarben();
  const abfrage = useQuery({
    queryKey: ["qualitaet", "beobachtung", projekt],
    queryFn: () => api<Beobachtung>(`/api/v1/quality/monitoring?project_id=${projekt}`),
  });
  if (abfrage.isPending) return <Skelett zeilen={1} hoehe={320} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  const b = abfrage.data;
  if (b.weeks.length === 0) return <LeerZustand titel={t("beobachtung.leer")} text={t("beobachtung.leerText")} />;
  const tipp = (w: Beobachtungswoche) => [
    t("beobachtung.tippFotos", { anzahl: zahl(w.photos) }),
    t("beobachtung.tippMedian", { wert: anteil(w.median, 0) }),
    t("beobachtung.tippSpanne", { unten: anteil(w.p10, 0), oben: anteil(w.p90, 0) }),
    t("beobachtung.tippMenge", { wert: w.set_size === null ? "" : zahl(w.set_size, 1) }),
    t("beobachtung.tippPruefung", { wert: anteil(w.review_share, 0) }),
  ];
  const option = beobachtungOption(b.weeks, b.reference?.median ?? null, {
    median: t("beobachtung.median"),
    spanne: t("beobachtung.spanne"),
    menge: t("beobachtung.menge"),
    bezug: t("beobachtung.bezug"),
    wahrscheinlichkeit: t("beobachtung.achseWahrscheinlichkeit"),
    arten: t("beobachtung.achseArten"),
    tipp,
    woche: (w) => datum(w),
  });
  return (
    <>
      {b.warnings.length > 0 ? (
        <Meldung art="warnung" titel={t("beobachtung.warnungTitel")}>
          <ul>
            {b.warnings.map((w) => (
              <li key={`${w.code}-${w.week}`}>
                {w.code === "median_gesunken"
                  ? t("beobachtung.medianGesunken", { woche: datum(w.week), wert: anteil(w.value, 0), bezug: anteil(w.reference, 0) })
                  : t("beobachtung.mengenGewachsen", { woche: datum(w.week), wert: zahl(w.value, 1), bezug: zahl(w.reference, 1) })}
              </li>
            ))}
          </ul>
        </Meldung>
      ) : (
        b.reference && <p className="beobachtung-ruhig">{t("beobachtung.ruhig", { wochen: zahl(b.thresholds.recent_weeks) })}</p>
      )}
      <DiagrammTafel
        ebene={2}
        titel={t("beobachtung.titelVerlauf")}
        unterzeile={t("beobachtung.textVerlauf", {
          abfall: anteil(b.thresholds.median_drop, 0),
          wachstum: zahl(b.thresholds.set_growth, 1),
          fotos: zahl(b.thresholds.min_photos),
        })}
        diagramm={<Diagramm option={option} beschriftung={t("beobachtung.titelVerlauf")} hoehe={320} />}
        legende={
          <Legende
            eintraege={[
              { text: t("beobachtung.median"), farbe: f.daten[0] ?? f.akzent, form: "linie" },
              { text: t("beobachtung.spanne"), farbe: f.daten[0] ?? f.akzent, form: "flaeche" },
              { text: t("beobachtung.menge"), farbe: f.daten[5] ?? f.akzent, form: "raute" },
              ...(b.reference ? [{ text: t("beobachtung.bezug"), farbe: f.textZwei, form: "strich" as const }] : []),
            ]}
          />
        }
        tabelle={
          <Tabelle
            spalten={[
              { id: "woche", titel: t("beobachtung.woche"), wert: (w: Beobachtungswoche) => w.week, anzeige: (w) => datum(w.week) },
              { id: "fotos", titel: t("beobachtung.fotos"), wert: (w) => w.photos, zahl: true },
              { id: "median", titel: t("beobachtung.median"), wert: (w) => w.median ?? -1, anzeige: (w) => anteil(w.median, 0), zahl: true },
              { id: "spanne", titel: t("beobachtung.spanne"), wert: (w) => w.p10 ?? -1, anzeige: (w) => t("bericht.intervallBis", { unten: anteil(w.p10, 0), oben: anteil(w.p90, 0) }), zahl: true },
              { id: "menge", titel: t("beobachtung.menge"), wert: (w) => w.set_size ?? -1, anzeige: (w) => (w.set_size === null ? "" : zahl(w.set_size, 1)), zahl: true },
              { id: "pruefung", titel: t("beobachtung.pruefung"), wert: (w) => w.review_share ?? -1, anzeige: (w) => anteil(w.review_share, 0), zahl: true },
            ]}
            zeilen={b.weeks}
            schluessel={(w) => w.week}
            beschriftung={t("beobachtung.titelVerlauf")}
          />
        }
      />
    </>
  );
}

function Nachtests({ projekt }: { projekt: string }) {
  const { t, datum, zahl } = useSprache();
  const { anteil } = useFormat();
  const abfrage = useQuery({
    queryKey: ["qualitaet", "nachtests", projekt],
    queryFn: () => api<Nachtest[]>(`/api/v1/quality/retests?project_id=${projekt}`),
  });
  const differenz = (wert: number | null, alsAnteil = true) => {
    if (wert === null) return t("qualitaet.nichtBestimmt");
    const text = alsAnteil ? zahl(wert * 100, 1) : zahl(wert, 3);
    return t(alsAnteil ? "nachtest.punkte" : "nachtest.wert", { wert: wert > 0 ? `+${text}` : text });
  };
  return (
    <section className="tafel nachtests" aria-labelledby="nachtests-titel">
      <h2 id="nachtests-titel">{t("nachtest.titel")}</h2>
      <p className="abschnitt-text">{t("nachtest.text")}</p>
      {abfrage.isPending ? (
        <Skelett zeilen={3} />
      ) : abfrage.isError ? (
        <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />
      ) : abfrage.data.length === 0 ? (
        <LeerZustand titel={t("nachtest.leer")} text={t("nachtest.leerText")} />
      ) : (
        <Tabelle
          spalten={[
            { id: "zeit", titel: t("nachtest.angelegt"), wert: (n: Nachtest) => n.run.created_at, anzeige: (n) => <Link to={`/qualitaet/laeufe/${n.run.id}`}>{datum(n.run.created_at)}</Link> },
            {
              id: "stand",
              titel: t("nachtest.stand"),
              wert: (n) => staende(n).map((s) => `${s.modell} ${s.revision ?? ""}`).join(" "),
              anzeige: (n) =>
                staende(n).length > 0
                  ? staende(n).map((s) => (
                      <code key={s.modell} className="nachtest-stand">{`${s.modell}@${(s.revision ?? "").slice(0, 8)}, ${t("nachtest.fassung", { fassung: String(s.fassung ?? "") })}`}</code>
                    ))
                  : t("nachtest.ohneModell"),
            },
            { id: "status", titel: t("nachtest.status"), wert: (n) => n.run.status, anzeige: (n) => <Statusabzeichen lauf={n.run} /> },
            { id: "top1", titel: t("nachtest.top1"), wert: (n) => n.run.headline?.value ?? -1, anzeige: (n) => anteil(n.run.headline?.value), zahl: true },
            { id: "d_top1", titel: t("nachtest.deltaTop1"), wert: (n) => n.deltas.top1 ?? 0, anzeige: (n) => (n.previous ? differenz(n.deltas.top1) : t("nachtest.bezugslauf")), zahl: true },
            { id: "d_ece", titel: t("nachtest.deltaEce"), wert: (n) => n.deltas.ece_nachher ?? 0, anzeige: (n) => (n.previous ? differenz(n.deltas.ece_nachher, false) : ""), zahl: true },
            {
              id: "vergleich",
              titel: t("nachtest.vergleich"),
              wert: (n) => (n.previous ? 1 : 0),
              anzeige: (n) =>
                n.previous ? (
                  <Link className="mit-symbol" to={`/qualitaet/vergleich?a=${n.previous.id}&b=${n.run.id}`}>
                    <GitCompareArrows aria-hidden="true" />
                    {t("nachtest.mitVorher")}
                  </Link>
                ) : null,
            },
          ]}
          zeilen={abfrage.data}
          schluessel={(n) => n.run.id}
          beschriftung={t("nachtest.titel")}
        />
      )}
    </section>
  );
}

export function BeobachtungBereich() {
  const { t } = useSprache();
  const projekte = useQuery({ queryKey: ["projekte"], queryFn: () => api<Projekt[]>("/api/v1/projects") });
  const [gewaehlt, setzeGewaehlt] = useState("");
  if (projekte.isPending) return <Skelett zeilen={2} hoehe={200} />;
  if (projekte.isError) return <FehlerZustand fehler={projekte.error} erneut={() => void projekte.refetch()} />;
  const erstes = projekte.data[0];
  if (!erstes) return <LeerZustand titel={t("beobachtung.keinProjekt")} text={t("beobachtung.keinProjektText")} />;
  const projekt = gewaehlt || erstes.id;
  return (
    <div className="beobachtung">
      <div className="beobachtung-wahl">
        <Auswahl
          beschriftung={t("fehleranalyse.projekt")}
          optionen={projekte.data.map((p) => ({ wert: p.id, text: p.name }))}
          value={projekt}
          onChange={(e) => setzeGewaehlt(e.target.value)}
        />
      </div>
      <Verlauf projekt={projekt} />
      <Nachtests projekt={projekt} />
    </div>
  );
}
