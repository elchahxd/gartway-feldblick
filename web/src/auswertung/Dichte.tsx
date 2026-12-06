import { Intervall } from "../components/Daten";
import { Auswahl, Meldung } from "../components/Grundbausteine";
import { Tabelle, type Spalte } from "../components/Struktur";
import { LeerZustand } from "../components/Zustaende";
import { achse, Diagramm, diagrammFarben, DiagrammTafel, tippZeilen, tooltip, type Option } from "../diagramme/Diagramm";
import { text, uebersetzt } from "../foto/Ergebnisse";
import { useSprache, type Schluessel } from "../i18n";
import { stellenFuer, type Dichteschaetzung, type Flaechendichte } from "./typen";

/* Punkte mit Intervall je Probefläche, darunter Mittel und Intervall der Erhebung als Band. */
function dichteOption(d: Dichteschaetzung, f: ReturnType<typeof diagrammFarben>, texte: { achse: string; tipp: (p: Flaechendichte) => string[]; mittel: string }): Option {
  const flaechen = [...d.plots].sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true }));
  const codes = flaechen.map((p) => p.code);
  const gesamt = d.density;
  return {
    animation: false,
    grid: { left: 56, right: 24, top: 16, bottom: 48, containLabel: false },
    xAxis: { type: "value", min: 0, ...achse(f, texte.achse) },
    yAxis: { type: "category", data: codes, inverse: true, ...achse(f), splitLine: { show: false } },
    tooltip: tooltip(f, (p) => {
      const index = (p as { dataIndex: number }).dataIndex;
      const zeile = flaechen[index];
      return zeile ? tippZeilen(zeile.code, texte.tipp(zeile)) : "";
    }),
    series: [
      {
        type: "custom",
        name: "intervall",
        silent: true,
        renderItem: (_params: unknown, api: { value: (i: number) => number; coord: (v: [number, number]) => [number, number]; size: (v: [number, number]) => [number, number] }) => {
          const y = api.value(0);
          const unten = api.coord([api.value(1), y]);
          const oben = api.coord([api.value(2), y]);
          const hoehe = api.size([0, 1])[1] * 0.28;
          const strich = { stroke: f.textZwei, lineWidth: 2 };
          return {
            type: "group",
            children: [
              { type: "line", shape: { x1: unten[0], y1: unten[1], x2: oben[0], y2: oben[1] }, style: strich },
              { type: "line", shape: { x1: unten[0], y1: unten[1] - hoehe / 2, x2: unten[0], y2: unten[1] + hoehe / 2 }, style: strich },
              { type: "line", shape: { x1: oben[0], y1: oben[1] - hoehe / 2, x2: oben[0], y2: oben[1] + hoehe / 2 }, style: strich },
            ],
          };
        },
        encode: { x: [1, 2], y: 0 },
        data: flaechen.map((p, i) => [i, p.lower ?? p.density, p.upper ?? p.density]),
        z: 1,
      },
      {
        type: "scatter",
        name: "dichte",
        symbolSize: 12,
        itemStyle: { color: f.akzent, borderColor: f.flaeche, borderWidth: 2 },
        data: flaechen.map((p) => [p.density, p.code]),
        z: 3,
        markLine: gesamt
          ? {
              silent: true,
              symbol: "none",
              lineStyle: { color: f.text, type: "dashed", width: 1.5 },
              label: { formatter: texte.mittel, color: f.text, fontFamily: f.schrift, position: "insideEndTop" },
              data: [{ xAxis: gesamt.mean }],
            }
          : undefined,
        markArea: gesamt
          ? {
              silent: true,
              itemStyle: { color: f.akzentSchwach },
              data: [[{ xAxis: gesamt.lower }, { xAxis: gesamt.upper }]],
            }
          : undefined,
      },
    ],
  };
}

export function DichteTafel({
  dichte,
  gruppen,
  gruppe,
  setzeGruppe,
}: {
  dichte: Dichteschaetzung;
  gruppen: { wert: string; text: string }[];
  gruppe: string;
  setzeGruppe: (wert: string) => void;
}) {
  const { t, sprache, zahl } = useSprache();
  const name = text(dichte.label, sprache);
  const einheit = t("dichte.einheit", { objekt: name });
  const d = dichte.density;
  const option = dichteOption(dichte, diagrammFarben(), {
    achse: einheit,
    mittel: t("dichte.mittelErhebung"),
    tipp: (p) => [
      t("dichte.tippDichte", { wert: zahl(p.density, stellenFuer(p.density)), einheit }),
      p.lower !== null && p.upper !== null
        ? t("dichte.tippIntervall", { unten: zahl(p.lower, stellenFuer(p.lower)), oben: zahl(p.upper, stellenFuer(p.upper)) })
        : "",
      t("dichte.tippFotos", { anzahl: zahl(p.photos), flaeche: zahl(p.area_m2, 1) }),
    ].filter(Boolean),
  });
  const spalten: Spalte<Flaechendichte>[] = [
    { id: "code", titel: t("dichte.probeflaeche"), wert: (p) => p.code },
    { id: "flaeche", titel: t("dichte.flaeche"), wert: (p) => p.area_m2, anzeige: (p) => zahl(p.area_m2, 1), zahl: true },
    { id: "fotos", titel: t("dichte.fotos"), wert: (p) => p.photos, zahl: true },
    { id: "anzahl", titel: t("dichte.anzahl"), wert: (p) => p.count, anzeige: (p) => zahl(p.count, 1), zahl: true },
    { id: "dichte", titel: einheit, wert: (p) => p.density, anzeige: (p) => zahl(p.density, stellenFuer(p.density)), zahl: true },
    { id: "unten", titel: t("dichte.unten"), wert: (p) => p.lower, anzeige: (p) => (p.lower !== null ? zahl(p.lower, stellenFuer(p.lower)) : ""), zahl: true },
    { id: "oben", titel: t("dichte.oben"), wert: (p) => p.upper, anzeige: (p) => (p.upper !== null ? zahl(p.upper, stellenFuer(p.upper)) : ""), zahl: true },
    { id: "quelle", titel: t("dichte.quelle"), wert: (p) => uebersetzt(t, `dichtequelle.${p.source}`, p.source) },
  ];
  const methode = d
    ? d.method === "bootstrap"
      ? t("dichte.bootstrap", { wiederholungen: zahl(d.replicates ?? 0), startwert: d.seed ?? 0, flaechen: zahl(dichte.n_plots) })
      : t("dichte.poisson", { anzahl: zahl(d.count ?? 0) })
    : "";
  return (
    <section id="dichte" className="tafel auswertung-abschnitt" aria-labelledby="titel-dichte">
      <div className="abschnitt-kopf">
        <div>
          <h2 id="titel-dichte">{t("auswertung.dichte")}</h2>
          <p className="abschnitt-text">{t("dichte.ueberblick")}</p>
        </div>
        {gruppen.length > 1 && (
          <div className="abschnitt-werkzeug">
            <Auswahl beschriftung={t("dichte.gruppe")} value={gruppe} onChange={(e) => setzeGruppe(e.target.value)} optionen={gruppen} />
          </div>
        )}
      </div>
      {!d ? (
        <LeerZustand titel={t("dichte.keine", { objekt: name })} text={t("dichte.keineText")} />
      ) : (
        <div className="dichte-raster">
          <div className="dichte-kern">
            <Intervall
              wert={d.mean}
              unten={d.lower}
              oben={d.upper}
              einheit={einheit}
              stellen={stellenFuer(d.mean)}
              niveau={d.level}
              beschriftung={t("dichte.intervallBeschriftung", { objekt: name })}
            />
            <p className="ergebnis-fein">{methode}</p>
            {dichte.detection_correction && (
              <p className="ergebnis-fein">
                {t("dichte.korrektur", {
                  wert: zahl(dichte.detection_correction.mean, stellenFuer(dichte.detection_correction.mean)),
                  unten: zahl(dichte.detection_correction.lower, 1),
                  oben: zahl(dichte.detection_correction.upper, 1),
                })}
              </p>
            )}
            {dichte.extrapolation ? (
              <dl className="merkmale">
                <div>
                  <dt>{t("dichte.hochrechnung")}</dt>
                  <dd>
                    {t("dichte.hochrechnungText", {
                      wert: zahl(dichte.extrapolation.total),
                      unten: zahl(dichte.extrapolation.lower),
                      oben: zahl(dichte.extrapolation.upper),
                      flaeche: zahl(dichte.extrapolation.total_area_m2),
                    })}
                  </dd>
                </div>
              </dl>
            ) : null}
            {dichte.hints.map((h) => (
              <Meldung key={h.code} art="hinweis">
                {t(`dichtehinweis.${h.code}` as Schluessel, { anzahl: zahl(h.anzahl ?? 0) })}
              </Meldung>
            ))}
            <details className="annahmen" open={false}>
              <summary>{t("dichte.annahmen", { anzahl: dichte.assumptions.length })}</summary>
              <ol>
                {dichte.assumptions.map((a, i) => (
                  <li key={i}>
                    <span className="annahme-thema">{uebersetzt(t, `annahme.${a.topic}`, a.topic)}</span>
                    <span lang={sprache}>{sprache === "de" ? a.de : a.en}</span>
                  </li>
                ))}
              </ol>
            </details>
          </div>
          <DiagrammTafel
            titel={t("dichte.jeFlaeche")}
            unterzeile={t("dichte.jeFlaecheText")}
            diagramm={<Diagramm option={option} beschriftung={t("dichte.diagramm", { objekt: name })} hoehe={Math.max(200, 48 + dichte.plots.length * 36)} />}
            tabelle={<Tabelle spalten={spalten} zeilen={dichte.plots} schluessel={(p) => p.plot_id} beschriftung={t("dichte.jeFlaeche")} />}
            hinweis={t("dichte.intervallHinweis")}
          />
        </div>
      )}
    </section>
  );
}
