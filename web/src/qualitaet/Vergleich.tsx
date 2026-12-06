import { ArrowDown, ArrowUp, Equal, Minus } from "lucide-react";
import { Link, useSearchParams } from "react-router";
import { Legende } from "../components/Daten";
import { Abzeichen, Meldung } from "../components/Grundbausteine";
import { FehlerZustand, LeerZustand, Skelett } from "../components/Zustaende";
import { Diagramm, diagrammFarben, DiagrammTafel } from "../diagramme/Diagramm";
import { useSprache, type Schluessel } from "../i18n";
import { useBrotkrumen } from "../shell/Pfad";
import { mengenOption, zuverlaessigkeitOption } from "./diagramme";
import { ablaufName, Pruefartabzeichen, useFormat, useLauf } from "./gemeinsam";
import type { ArtKennzahlen, Intervallwerte, Laufdetail } from "./typen";

type K = Record<string, unknown>;

interface Groesse {
  schluessel: Schluessel;
  wert: (k: K, l: Laufdetail) => number | null | undefined;
  intervall?: (k: K) => Intervallwerte | undefined;
  hoeherBesser: boolean;
  anteil: boolean;
  stellen?: number;
}

function feld(k: unknown, ...pfad: string[]): unknown {
  let wert: unknown = k;
  for (const teil of pfad) {
    if (!wert || typeof wert !== "object") return undefined;
    wert = (wert as K)[teil];
  }
  return wert;
}

const zahlVon = (k: unknown, ...pfad: string[]) => {
  const w = feld(k, ...pfad);
  return typeof w === "number" ? w : null;
};
const ki = (k: unknown, ...pfad: string[]) => {
  const w = feld(k, ...pfad);
  return w && typeof w === "object" && "unten" in w ? (w as Intervallwerte) : undefined;
};
const hauptIou = (k: K) => {
  const stufen = feld(k, "iou");
  if (!stufen || typeof stufen !== "object") return "";
  return Object.keys(stufen).sort().at(-1) ?? "";
};
const ersteLaufzeit = (l: Laufdetail) => {
  const geraete = Object.values(l.metrics.laufzeit?.je_geraet ?? {});
  return geraete[0]?.median_ms ?? null;
};

export function groessen(ablauf: string): Groesse[] {
  const laufzeit: Groesse = { schluessel: "vergleich.laufzeitMedian", wert: (_k, l) => ersteLaufzeit(l), hoeherBesser: false, anteil: false, stellen: 0 };
  if (ablauf === "artbestimmung") {
    return [
      { schluessel: "kennzahl.top1", wert: (k) => zahlVon(k, "top1"), intervall: (k) => ki(k, "top1_ki"), hoeherBesser: true, anteil: true },
      { schluessel: "kennzahl.top5", wert: (k) => zahlVon(k, "top5"), intervall: (k) => ki(k, "top5_ki"), hoeherBesser: true, anteil: true },
      { schluessel: "vergleich.top1JeArt", wert: (k) => zahlVon(k, "top1_je_art"), hoeherBesser: true, anteil: true },
      { schluessel: "vergleich.gattung", wert: (k) => zahlVon(k, "gattung"), hoeherBesser: true, anteil: true },
      { schluessel: "kennzahl.ece", wert: (k) => zahlVon(k, "ece_nachher"), intervall: (k) => ki(k, "ece_nachher_ki"), hoeherBesser: false, anteil: false },
      { schluessel: "vergleich.brier", wert: (k) => zahlVon(k, "brier"), hoeherBesser: false, anteil: false },
      { schluessel: "vergleich.abdeckung90", wert: (k) => zahlVon(k, "mengen", "90", "abdeckung"), intervall: (k) => ki(k, "mengen", "90", "abdeckung_ki"), hoeherBesser: true, anteil: true },
      { schluessel: "vergleich.groesse90", wert: (k) => zahlVon(k, "mengen", "90", "mittlere_groesse"), hoeherBesser: false, anteil: false, stellen: 2 },
      laufzeit,
    ];
  }
  if (ablauf === "bildzuordnung") {
    return [
      { schluessel: "kennzahl.genauigkeit", wert: (k) => zahlVon(k, "genauigkeit"), intervall: (k) => ki(k, "genauigkeit_ki"), hoeherBesser: true, anteil: true },
      { schluessel: "bericht.makroF1", wert: (k) => zahlVon(k, "makro_f1"), hoeherBesser: true, anteil: false },
      { schluessel: "kennzahl.ece", wert: (k) => zahlVon(k, "ece"), hoeherBesser: false, anteil: false },
      laufzeit,
    ];
  }
  if (ablauf === "kronen" || ablauf === "blueten") {
    return [
      { schluessel: "kennzahl.f1", wert: (k) => zahlVon(k, "iou", hauptIou(k), "f1"), intervall: (k) => ki(k, "iou", hauptIou(k), "f1_ki"), hoeherBesser: true, anteil: true },
      { schluessel: "bericht.praezision", wert: (k) => zahlVon(k, "iou", hauptIou(k), "praezision"), hoeherBesser: true, anteil: true },
      { schluessel: "bericht.trefferquote", wert: (k) => zahlVon(k, "iou", hauptIou(k), "trefferquote"), hoeherBesser: true, anteil: true },
      { schluessel: "bericht.maeAnzahl", wert: (k) => zahlVon(k, "mae_anzahl"), intervall: (k) => ki(k, "mae_anzahl_ki"), hoeherBesser: false, anteil: false, stellen: 2 },
      laufzeit,
    ];
  }
  if (ablauf === "struktur") {
    return [
      { schluessel: "bericht.ariStart", wert: (k) => zahlVon(k, "ari_startwerte_mittel"), hoeherBesser: true, anteil: false },
      { schluessel: "bericht.ariSpiegel", wert: (k) => zahlVon(k, "ari_gespiegelt_mittel"), hoeherBesser: true, anteil: false },
      laufzeit,
    ];
  }
  return [
    { schluessel: "kennzahl.belegquote", wert: (k) => zahlVon(k, "belegquote"), hoeherBesser: true, anteil: true },
    { schluessel: "bericht.namenstreue", wert: (k) => zahlVon(k, "namenstreue"), hoeherBesser: true, anteil: true },
    { schluessel: "bericht.zahlentreue", wert: (k) => zahlVon(k, "zahlentreue"), hoeherBesser: true, anteil: true },
    { schluessel: "bericht.ohneVerboten", wert: (k) => zahlVon(k, "ohne_verbotene_aussage"), hoeherBesser: true, anteil: true },
    laufzeit,
  ];
}

export type Urteil = "besser" | "schlechter" | "imRauschen" | "gleich" | "ohneIntervall" | "fehlt";

/* Unterschied von B gegenüber A. Ein Unterschied zählt nur, wenn sich die Intervalle nicht überlappen. */
export function urteil(a: number | null | undefined, b: number | null | undefined, ia: Intervallwerte | undefined, ib: Intervallwerte | undefined, hoeherBesser: boolean): Urteil {
  if (a === null || a === undefined || b === null || b === undefined) return "fehlt";
  if (Math.abs(a - b) < 1e-9) return "gleich";
  if (!ia || !ib || ia.unten === null || ia.oben === null || ib.unten === null || ib.oben === null) return "ohneIntervall";
  const bHoeher = ib.unten > ia.oben;
  const bNiedriger = ib.oben < ia.unten;
  if (!bHoeher && !bNiedriger) return "imRauschen";
  return bHoeher === hoeherBesser ? "besser" : "schlechter";
}

function flach(wert: unknown, praefix = ""): Record<string, string> {
  if (wert && typeof wert === "object" && !Array.isArray(wert)) {
    return Object.entries(wert as K).reduce<Record<string, string>>((alle, [k, v]) => ({ ...alle, ...flach(v, praefix ? `${praefix}.${k}` : k) }), {});
  }
  return { [praefix]: JSON.stringify(wert) };
}

function Urteilsabzeichen({ u }: { u: Urteil }) {
  const { t } = useSprache();
  if (u === "besser") return <Abzeichen art="erfolg" symbol={<ArrowUp aria-hidden="true" />}>{t("vergleich.besser")}</Abzeichen>;
  if (u === "schlechter") return <Abzeichen art="fehler" symbol={<ArrowDown aria-hidden="true" />}>{t("vergleich.schlechter")}</Abzeichen>;
  if (u === "gleich") return <Abzeichen symbol={<Equal aria-hidden="true" />}>{t("vergleich.gleich")}</Abzeichen>;
  return <Abzeichen symbol={<Minus aria-hidden="true" />}>{t(`vergleich.${u}` as Schluessel)}</Abzeichen>;
}

function Laufkarte({ lauf, kennung }: { lauf: Laufdetail; kennung: "A" | "B" }) {
  const { t, datumZeit } = useSprache();
  return (
    <div className="vergleich-karte" data-seite={kennung}>
      <span className="vergleich-kennung" aria-hidden="true">
        {kennung}
      </span>
      <div>
        <Link to={`/qualitaet/laeufe/${lauf.id}`} className="vergleich-titel">
          {t("vergleich.laufTitel", { kennung, ablauf: ablaufName(t, lauf.workflow) })}
        </Link>
        <p className="leise">
          {lauf.dataset ? `${lauf.dataset.slug}@${lauf.dataset.version}` : t("laeufe.pruefsatzEntfernt")} · <code>{lauf.config_version}</code> · {datumZeit(lauf.created_at)}
        </p>
        <Pruefartabzeichen check={lauf.check} />
      </div>
    </div>
  );
}

export function Laufvergleich() {
  const [parameter] = useSearchParams();
  const { t, zahl, prozent } = useSprache();
  const { anteil, intervall, wert } = useFormat();
  const a = useLauf(parameter.get("a") ?? undefined);
  const b = useLauf(parameter.get("b") ?? undefined);
  useBrotkrumen([{ text: t("qualitaet.bereich_laeufe"), ziel: "/qualitaet/laeufe" }, { text: t("vergleich.titel") }]);
  if (!parameter.get("a") || !parameter.get("b")) return <LeerZustand titel={t("vergleich.unvollstaendig")} aktion={<Link to="/qualitaet/laeufe">{t("vergleich.zurListe")}</Link>} />;
  if (a.isPending || b.isPending) return <Skelett zeilen={8} hoehe={36} />;
  if (a.isError || b.isError || !a.data || !b.data) return <FehlerZustand fehler={a.error ?? b.error} erneut={() => void Promise.all([a.refetch(), b.refetch()])} />;
  const la = a.data;
  const lb = b.data;
  const ka = (la.metrics.kennzahlen ?? {}) as K;
  const kb = (lb.metrics.kennzahlen ?? {}) as K;
  const gleicherAblauf = la.workflow === lb.workflow;
  const zeilen = gleicherAblauf ? groessen(la.workflow) : [];
  const format = (g: Groesse, w: number | null | undefined) =>
    w === null || w === undefined ? t("qualitaet.nichtBestimmt") : g.schluessel === "vergleich.laufzeitMedian" ? t("bericht.sekunden", { wert: zahl(w / 1000, 2) }) : g.anteil ? anteil(w) : wert(w, g.stellen ?? 3);
  const differenz = (g: Groesse, x: number | null | undefined, y: number | null | undefined) => {
    if (x === null || x === undefined || y === null || y === undefined) return "";
    const d = y - x;
    const vorzeichen = d > 0 ? "+" : d < 0 ? "−" : "±";
    if (g.schluessel === "vergleich.laufzeitMedian") return `${vorzeichen}${t("bericht.sekunden", { wert: zahl(Math.abs(d) / 1000, 2) })}`;
    return g.anteil ? `${vorzeichen}${zahl(Math.abs(d) * 100, 1)} ${t("vergleich.punkte")}` : `${vorzeichen}${zahl(Math.abs(d), g.stellen ?? 3)}`;
  };
  const herkunft: [string, string, string][] = [
    [t("laeufe.pruefsatz"), la.dataset ? `${la.dataset.slug}@${la.dataset.version}` : "", lb.dataset ? `${lb.dataset.slug}@${lb.dataset.version}` : ""],
    [t("laeufe.konfiguration"), la.config_version, lb.config_version],
    [t("laeufe.pruefung"), la.check, lb.check],
    [t("bericht.modelle"), (la.metrics.modelle ?? []).join(", "), (lb.metrics.modelle ?? []).join(", ")],
    [t("bericht.geraete"), Object.keys(la.metrics.laufzeit?.je_geraet ?? {}).join(", "), Object.keys(lb.metrics.laufzeit?.je_geraet ?? {}).join(", ")],
    [t("bericht.codeversion"), la.code_version ?? "", lb.code_version ?? ""],
  ];
  const fa = flach(la.config);
  const fb = flach(lb.config);
  const einstellungen = [...new Set([...Object.keys(fa), ...Object.keys(fb)])].filter((s) => fa[s] !== fb[s] && s !== "reason").sort();
  const f = diagrammFarben();
  const farbeA = f.daten[0] ?? f.akzent;
  const farbeB = f.daten[5] ?? f.akzent;
  const artA = la.workflow === "artbestimmung" ? (ka as unknown as ArtKennzahlen) : null;
  const artB = lb.workflow === "artbestimmung" ? (kb as unknown as ArtKennzahlen) : null;
  const deutlich = zeilen.filter((g) => {
    const u = urteil(g.wert(ka, la), g.wert(kb, lb), g.intervall?.(ka), g.intervall?.(kb), g.hoeherBesser);
    return u === "besser" || u === "schlechter";
  }).length;
  return (
    <div className="laufvergleich">
      <div className="seite-kopf">
        <div>
          <p className="seite-oberzeile">{t("vergleich.oberzeile")}</p>
          <h1>{t("vergleich.titel")}</h1>
          <p>{gleicherAblauf ? t("vergleich.zusammenfassung", { anzahl: deutlich, gesamt: zeilen.length }) : t("vergleich.verschieden")}</p>
        </div>
      </div>
      <div className="vergleich-karten">
        <Laufkarte lauf={la} kennung="A" />
        <Laufkarte lauf={lb} kennung="B" />
      </div>
      {(la.simulator || lb.simulator) && <Meldung art="hinweis">{t("vergleich.simulator")}</Meldung>}
      <section className="tafel" aria-labelledby="unterschiede-titel">
        <h2 id="unterschiede-titel">{t("vergleich.kennzahlen")}</h2>
        <p className="abschnitt-text">{t("vergleich.kennzahlenText")}</p>
        {gleicherAblauf ? (
          <div className="tabelle-rahmen" tabIndex={0} role="group" aria-label={t("vergleich.kennzahlen")}>
            <table className="tabelle laufvergleich-tabelle">
              <caption className="nur-vorleser">{t("vergleich.kennzahlen")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("vergleich.kennzahl")}</th>
                  <th scope="col" data-zahl>
                    A
                  </th>
                  <th scope="col" data-zahl>
                    B
                  </th>
                  <th scope="col" data-zahl>
                    {t("vergleich.differenz")}
                  </th>
                  <th scope="col">{t("vergleich.urteil")}</th>
                </tr>
              </thead>
              <tbody>
                {zeilen.map((g) => {
                  const x = g.wert(ka, la);
                  const y = g.wert(kb, lb);
                  const ia = g.intervall?.(ka);
                  const ib = g.intervall?.(kb);
                  const u = urteil(x, y, ia, ib, g.hoeherBesser);
                  return (
                    <tr key={g.schluessel} data-urteil={u}>
                      <th scope="row">
                        {t(g.schluessel)}
                        <span className="vergleich-richtung">{g.hoeherBesser ? t("vergleich.hoeherBesser") : t("vergleich.niedrigerBesser")}</span>
                      </th>
                      <td data-zahl>
                        {format(g, x)}
                        {ia && <span className="kennzahl-zusatz">{intervall(ia, g.anteil, g.anteil ? 1 : 3)}</span>}
                      </td>
                      <td data-zahl>
                        {format(g, y)}
                        {ib && <span className="kennzahl-zusatz">{intervall(ib, g.anteil, g.anteil ? 1 : 3)}</span>}
                      </td>
                      <td data-zahl>{differenz(g, x, y)}</td>
                      <td>
                        <Urteilsabzeichen u={u} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <Meldung art="warnung">{t("vergleich.verschiedenText")}</Meldung>
        )}
      </section>
      {artA && artB && (
        <div className="bericht-zwei">
          <DiagrammTafel
            titel={t("vergleich.zuverlaessigkeit")}
            unterzeile={t("vergleich.zuverlaessigkeitText")}
            diagramm={
              <Diagramm
                beschriftung={t("vergleich.zuverlaessigkeit")}
                hoehe={340}
                option={zuverlaessigkeitOption(
                  [
                    { name: "A", farbe: farbeA, punkte: artA.zuverlaessigkeit_nachher },
                    { name: "B", farbe: farbeB, punkte: artB.zuverlaessigkeit_nachher },
                  ],
                  {
                    x: t("bericht.achseWahrscheinlichkeit"),
                    y: t("bericht.achseRichtig"),
                    anzahl: t("bericht.achseAnzahlB"),
                    tipp: (_r, k) => [t("bericht.tippWahrscheinlichkeit", { wert: prozent(k.wahrscheinlichkeit, 1) }), t("bericht.tippRichtig", { wert: prozent(k.trefferquote, 1) }), t("bericht.tippAnzahl", { anzahl: zahl(k.anzahl) })],
                  },
                )}
              />
            }
            legende={<Legende eintraege={[{ text: t("vergleich.laufA"), farbe: farbeA, form: "linie" }, { text: t("vergleich.laufB"), farbe: farbeB, form: "linie" }]} />}
            tabelle={
              <ul className="einfache-liste">
                {(["A", "B"] as const).map((s) => (
                  <li key={s}>
                    {t("vergleich.eceZeile", { lauf: s, wert: wert(s === "A" ? artA.ece_nachher : artB.ece_nachher, 3) })}
                  </li>
                ))}
              </ul>
            }
          />
          <DiagrammTafel
            titel={t("bericht.mengen")}
            unterzeile={t("bericht.mengenText")}
            diagramm={
              <Diagramm
                beschriftung={t("bericht.mengen")}
                hoehe={340}
                option={mengenOption(
                  [
                    { name: "A", farbe: farbeA, punkte: Object.values(artA.mengen) },
                    { name: "B", farbe: farbeB, punkte: Object.values(artB.mengen) },
                  ],
                  {
                    x: t("bericht.achseGroesse"),
                    y: t("bericht.achseAbdeckung"),
                    soll: t("bericht.soll"),
                    tipp: (_r, m) => [t("bericht.tippNiveau", { wert: prozent(m.niveau, 0) }), t("bericht.tippAbdeckung", { wert: anteil(m.abdeckung), ki: intervall(m.abdeckung_ki) })],
                  },
                )}
              />
            }
            legende={<Legende eintraege={[{ text: t("vergleich.laufA"), farbe: farbeA, form: "linie" }, { text: t("vergleich.laufB"), farbe: farbeB, form: "linie" }]} />}
            tabelle={
              <ul className="einfache-liste">
                {Object.keys(artA.mengen).map((n) => (
                  <li key={n}>
                    {t("vergleich.mengenZeile", { niveau: n, a: anteil(artA.mengen[n]?.abdeckung), b: anteil(artB.mengen[n]?.abdeckung) })}
                  </li>
                ))}
              </ul>
            }
          />
        </div>
      )}
      <div className="bericht-zwei">
        <section className="tafel" aria-labelledby="herkunft-titel">
          <h2 id="herkunft-titel">{t("vergleich.herkunft")}</h2>
          <div className="tabelle-rahmen" tabIndex={0} role="group" aria-label={t("vergleich.herkunft")}>
            <table className="tabelle laufvergleich-tabelle">
              <caption className="nur-vorleser">{t("vergleich.herkunft")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("vergleich.angabe")}</th>
                  <th scope="col">A</th>
                  <th scope="col">B</th>
                </tr>
              </thead>
              <tbody>
                {herkunft.map(([name, x, y]) => (
                  <tr key={name} data-abweichend={x !== y || undefined}>
                    <th scope="row">
                      {name}
                      {x !== y && <span className="vergleich-richtung">{t("vergleich.abweichend")}</span>}
                    </th>
                    <td>{x}</td>
                    <td>{y}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <section className="tafel" aria-labelledby="einstellungen-titel">
          <h2 id="einstellungen-titel">{t("vergleich.einstellungen")}</h2>
          {einstellungen.length === 0 ? (
            <p className="leise">{t("vergleich.gleicheEinstellungen")}</p>
          ) : (
            <div className="tabelle-rahmen" tabIndex={0} role="group" aria-label={t("vergleich.einstellungen")}>
              <table className="tabelle laufvergleich-tabelle">
                <caption className="nur-vorleser">{t("vergleich.einstellungen")}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t("vergleich.einstellung")}</th>
                    <th scope="col">A</th>
                    <th scope="col">B</th>
                  </tr>
                </thead>
                <tbody>
                  {einstellungen.map((s) => (
                    <tr key={s} data-abweichend>
                      <th scope="row">
                        <code>{s}</code>
                      </th>
                      <td>
                        <code>{fa[s] ?? "–"}</code>
                      </td>
                      <td>
                        <code>{fb[s] ?? "–"}</code>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
