import { Eye, EyeOff } from "lucide-react";
import { Fragment, useId, useState, type ReactNode } from "react";
import { useSprache, type Schluessel } from "../i18n";
import { SYMBOLGROESSE, zeichnung, type KartenSymbol } from "../karte/symbole";

/* --- Schieberegler ----------------------------------------------------------------------- */

export function Regler({
  beschriftung,
  wert,
  setze,
  min = 0,
  max = 100,
  schritt = 1,
  anzeige,
}: {
  beschriftung: string;
  wert: number;
  setze: (wert: number) => void;
  min?: number;
  max?: number;
  schritt?: number;
  anzeige?: (wert: number) => string;
}) {
  const id = useId();
  const anteil = `${((wert - min) / (max - min)) * 100}%`;
  return (
    <div className="regler">
      <label htmlFor={id}>{beschriftung}</label>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={schritt}
        value={wert}
        onChange={(e) => setze(Number(e.target.value))}
        style={{ "--anteil": anteil } as React.CSSProperties}
        aria-valuetext={anzeige ? anzeige(wert) : undefined}
      />
      <output htmlFor={id} className="regler-wert">
        {anzeige ? anzeige(wert) : wert}
      </output>
    </div>
  );
}

/* --- Ebenenwahl mit Deckkraft ------------------------------------------------------------ */

export interface Ebene {
  id: string;
  name: string;
  sichtbar: boolean;
  deckkraft: number;
  /** Zustand einer Ebene ohne Inhalt, etwa „Keine Baumkronen erkannt“. Er steht unter dem Namen,
   * und Schalter und Regler lassen sich dann nicht bedienen. */
  hinweis?: string;
}

export function Ebenenwahl({
  ebenen,
  aendern,
}: {
  ebenen: Ebene[];
  aendern: (id: string, aenderung: Partial<Pick<Ebene, "sichtbar" | "deckkraft">>) => void;
}) {
  const { t, prozent } = useSprache();
  const titelId = useId();
  return (
    <div className="ebenen" role="group" aria-labelledby={titelId}>
      <div className="ebenen-titel" id={titelId}>
        {t("ebenen.titel")}
      </div>
      {ebenen.map((e) => {
        const gesperrt = Boolean(e.hinweis);
        return (
          <div className="ebene" key={e.id}>
            <button
              type="button"
              className="knopf"
              data-art="leise"
              data-groesse="klein"
              data-nur-symbol
              aria-pressed={e.sichtbar && !gesperrt}
              disabled={gesperrt}
              onClick={() => aendern(e.id, { sichtbar: !e.sichtbar })}
            >
              {e.sichtbar && !gesperrt ? <Eye aria-hidden="true" /> : <EyeOff aria-hidden="true" />}
              <span className="nur-vorleser">{t("ebenen.sichtbar", { ebene: e.name })}</span>
            </button>
            <span className="ebene-name" data-aus={!e.sichtbar || gesperrt || undefined} data-breit={gesperrt || undefined}>
              {e.name}
              {e.hinweis && <span className="ebene-hinweis">{e.hinweis}</span>}
            </span>
            {gesperrt ? null : (
              <>
                <input
                  type="range"
                  min={0}
                  max={100}
                  value={Math.round(e.deckkraft * 100)}
                  disabled={!e.sichtbar}
                  aria-label={t("ebenen.deckkraft", { ebene: e.name })}
                  aria-valuetext={prozent(e.deckkraft)}
                  style={{ "--anteil": `${e.deckkraft * 100}%` } as React.CSSProperties}
                  onChange={(ev) => aendern(e.id, { deckkraft: Number(ev.target.value) / 100 })}
                />
                <span className="ebene-wert" data-aus={!e.sichtbar || undefined} aria-hidden="true">
                  {prozent(e.deckkraft)}
                </span>
              </>
            )}
          </div>
        );
      })}
    </div>
  );
}

/* --- Legende ----------------------------------------------------------------------------- */

export interface LegendenEintrag {
  text: ReactNode;
  farbe: string;
  form?: "rahmen" | "flaeche" | "linie" | "strich" | "umkreis" | "punkt" | "raute" | "ring" | "kerbe" | "intervall";
  /** Kartensymbol mit Form, wie es auf der Karte erscheint. */
  symbol?: KartenSymbol;
}

export function Symbolmarke({ symbol }: { symbol: KartenSymbol }) {
  const z = zeichnung(symbol, "var(--grau-0)");
  return (
    <svg className="legende-symbol" viewBox={`0 0 ${SYMBOLGROESSE} ${SYMBOLGROESSE}`} aria-hidden="true">
      {z.rand && <path d={z.pfad} fill="none" stroke={z.rand} strokeWidth={z.linienbreite + 4} strokeLinejoin="round" />}
      <path d={z.pfad} fill={z.fuellung} stroke={z.linie} strokeWidth={z.linienbreite} strokeLinejoin="round" />
    </svg>
  );
}

export function Legende({
  titel,
  eintraege,
  verlauf,
}: {
  titel?: string;
  eintraege?: LegendenEintrag[];
  verlauf?: { von: string; bis: string };
}) {
  const { t } = useSprache();
  return (
    <div className="legende">
      {/* Ohne eigenen Titel trägt die Legende das Wort nur für Vorleser, sichtbar wäre es überflüssig. */}
      <div className={titel ? "legende-titel" : "nur-vorleser"}>{titel ?? t("legende.titel")}</div>
      {eintraege && (
        <ul className="legende-liste">
          {eintraege.map((e, i) => (
            <li className="legende-eintrag" key={i}>
              {e.symbol ? (
                <Symbolmarke symbol={e.symbol} />
              ) : (
                <span
                  className="legende-marke"
                  data-form={e.form ?? "flaeche"}
                  style={
                    e.form === "ring"
                      ? { borderColor: e.farbe }
                      : e.form === "strich" || e.form === "umkreis" || e.form === "intervall"
                        ? { color: e.farbe }
                        : e.form === "rahmen"
                          ? ({ borderColor: e.farbe, "--fuellung": e.farbe } as React.CSSProperties)
                          : { background: e.farbe }
                  }
                  aria-hidden="true"
                />
              )}
              {e.text}
            </li>
          ))}
        </ul>
      )}
      {verlauf && (
        <div>
          <div className="legende-verlauf" aria-hidden="true" />
          <div className="legende-skala">
            <span>{verlauf.von}</span>
            <span>{verlauf.bis}</span>
          </div>
        </div>
      )}
    </div>
  );
}

/* --- Artkandidaten mit Wahrscheinlichkeitsbalken und Vorhersagemenge ---------------------- */

export interface Kandidat {
  id: string;
  wissenschaftlich: string;
  deutsch?: string | null;
  wahrscheinlichkeit: number;
  inMenge: boolean;
}

/** Arten der Menge unter diesem Wert stehen gesammelt in einer Zeile, sobald es mindestens drei sind. */
export const KLEINER_WERT = 0.01;

/**
 * Arten einer großen Menge mit sehr kleinen Werten, die gesammelt stehen, solange niemand sie
 * aufklappt. Die ersten drei Zeilen bleiben immer einzeln sichtbar.
 */
export function summe(liste: { wahrscheinlichkeit: number }[]): number {
  return liste.reduce((s, k) => s + k.wahrscheinlichkeit, 0);
}

export function kleineDerMenge<T>(liste: T[], inMenge: (k: T) => boolean, wert: (k: T) => number): T[] {
  const klein = liste.slice(3).filter((k) => inMenge(k) && wert(k) < KLEINER_WERT);
  return klein.length >= 3 ? klein : [];
}

/** Ein Wert des Modells. Ohne Kalibrierung trägt er den Zusatz „Modellwert“. */
/* Wert der ersten Art. Bei einer unsicheren Bestimmung steht er zurückgenommen, damit eine hohe Zahl
   nicht zum schnellen Bestätigen verleitet. */
export function Wert({ wert, kalibriert, leise = false }: { wert: number; kalibriert: boolean; leise?: boolean }) {
  const { t, prozent } = useSprache();
  return (
    <span className="wert" data-leise={leise || undefined}>
      {prozent(wert)}
      {!kalibriert && <span className="wert-modell"> {t("wahrscheinlichkeit.modellwertKurz")}</span>}
    </span>
  );
}

/* Werte knapp unter 100 % zeigt `prozent` als „> 99,9 %“. Im Satz steht dafür „über 99,9 %“. */
export function ueber(text: string, t: (schluessel: Schluessel, werte?: Record<string, string | number>) => string): string {
  return text.startsWith("> ") ? t("menge.ueber", { wert: text.slice(2) }) : text;
}

export function Wahrscheinlichkeiten({
  kandidaten,
  niveau,
  kalibriert,
  verfahren,
  beschriftung,
  mengeGroesse,
  titel,
  steuerung,
}: {
  kandidaten: Kandidat[];
  niveau?: number;
  kalibriert: boolean;
  /** Verfahren der kalibrierten Menge. LAC nimmt jede Art ab einer Grenze auf, APS summiert. */
  verfahren?: string | null;
  beschriftung: string;
  /** Größe der ganzen Menge, wenn die Liste nicht alle ihre Arten zeigt. */
  mengeGroesse?: number;
  /** Überschrift der Liste, etwa welche Variante sie zeigt. */
  titel?: string;
  /** Bedienelement direkt über der Liste, etwa der Wechsel der Variante. */
  steuerung?: ReactNode;
}) {
  const { t, prozent } = useSprache();
  // Große Mengen enthalten oft viele Arten mit Werten unter 1 %. Gesammelt in einer Zeile bleibt
  // die Grenze der Menge sichtbar. Ein Klick zeigt sie einzeln.
  const [offenFuer, setzeOffenFuer] = useState<string | null>(null);
  const kennung = kandidaten.map((k) => k.id).join();
  const klein = offenFuer === kennung ? [] : kleineDerMenge(kandidaten, (k) => k.inMenge, (k) => k.wahrscheinlichkeit);
  const zeilen = kandidaten.filter((k) => !klein.includes(k));
  const letzteInMenge = zeilen.map((k) => k.inMenge).lastIndexOf(true);
  const gezeigt = kandidaten.filter((k) => k.inMenge).length;
  const menge = Math.max(mengeGroesse ?? 0, gezeigt);
  // Die Menge steht über der Liste, damit sie sichtbar bleibt, auch wenn die Liste rollt.
  const mengenSatz =
    niveau !== undefined && menge > 0
      ? [
          kalibriert
            ? t(menge === 1 ? "menge.eine" : "menge.mehrere", { niveau: prozent(niveau), anzahl: menge })
            : t(menge === 1 ? "menge.eineRoh" : "menge.mehrereRoh", { niveau: prozent(niveau), anzahl: menge }),
          menge > gezeigt ? t(menge - gezeigt === 1 ? "menge.eineWeitere" : "menge.weitere", { anzahl: menge - gezeigt, gezeigt }) : null,
        ]
          .filter(Boolean)
          .join(". ") + "."
      : null;
  // Eine große Menge neben einem hohen ersten Wert wirkt widersprüchlich. Ein Satz in Alltagssprache
  // erklärt das. Die Herleitung mit der Summe der Menge steht aufklappbar darunter, denn die Grenze
  // der Menge ist nicht gespeichert, die Summe ist aber eine untere Grenze für sie.
  const inMenge = kandidaten.filter((k) => k.inMenge);
  const ersterWert = kandidaten[0]?.wahrscheinlichkeit ?? 0;
  const erklaerbar = kalibriert && niveau !== undefined && menge > 1;
  const erklaerung = erklaerbar
    ? t(niveau !== undefined && ersterWert >= niveau ? "menge.erklaertHoch" : "menge.erklaert", { erste: prozent(ersterWert) })
    : null;
  // Bei LAC ist der kleinste Wert der Menge eine obere Grenze für die Schwelle, bei APS ist die
  // Summe der Menge eine untere.
  const herleitung =
    erklaerbar && niveau !== undefined && menge === gezeigt
      ? verfahren === "lac"
        ? t("menge.herleitungLac", {
            kleinster: prozent(Math.min(...inMenge.map((k) => k.wahrscheinlichkeit)), 1),
            treffer: Math.round(niveau * 100),
          })
        : t("menge.herleitung", {
            anzahl: menge,
            summe: ueber(prozent(summe(inMenge), 1), t),
            rest: Math.round((1 - niveau) * 100),
          })
      : null;
  return (
    <div className="kandidaten-block">
      {(titel || steuerung) && (
        <div className="kandidaten-titelzeile">
          {titel && <span className="kandidaten-titel">{titel}</span>}
          {steuerung}
        </div>
      )}
      {mengenSatz && (
        <div className="mengen-klammer">
          <div>
            <p>
              {mengenSatz}
              {erklaerung && <> {erklaerung}</>}
            </p>
            {herleitung && (
              <details className="mengen-herleitung">
                <summary>{t("menge.herleitungTitel")}</summary>
                <p>{herleitung}</p>
              </details>
            )}
          </div>
        </div>
      )}
      {!kalibriert && (
        <p className="kandidaten-kopf">
          <span className="kandidaten-muster" aria-hidden="true" />
          {t("wahrscheinlichkeit.modellwerte")}
        </p>
      )}
      <ol className="kandidaten" aria-label={beschriftung} data-kalibriert={kalibriert ? undefined : "nein"}>
        {zeilen.map((k, i) => (
          <Fragment key={k.id}>
            <li className="kandidat" data-menge={k.inMenge || undefined}>
              <span className="kandidat-name">
                <span className="art">{k.wissenschaftlich}</span>
                {k.deutsch && <span className="kandidat-deutsch">{k.deutsch}</span>}
              </span>
              <span className="kandidat-wert">{prozent(k.wahrscheinlichkeit)}</span>
              <span className="balken" aria-hidden="true">
                <span style={{ width: `${Math.max(k.wahrscheinlichkeit * 100, 1)}%` }} />
              </span>
            </li>
            {i === letzteInMenge && klein.length > 0 && (
              <li className="kandidat kandidat-sammel" data-menge>
                <button type="button" className="kandidat-sammel-knopf" aria-expanded={false} onClick={() => setzeOffenFuer(kennung)}>
                  {t("menge.sammel", { anzahl: klein.length, wert: prozent(KLEINER_WERT), summe: prozent(summe(klein)) })}
                </button>
              </li>
            )}
            {i === letzteInMenge && <li className="mengen-ende">{menge === 1 ? t("menge.ende.eins") : t("menge.ende", { anzahl: menge })}</li>}
          </Fragment>
        ))}
      </ol>
    </div>
  );
}

/* --- Wert mit Konfidenzintervall --------------------------------------------------------- */

export function Intervall({
  wert,
  unten,
  oben,
  einheit,
  stellen = 1,
  skalaMax,
  niveau = 0.95,
  beschriftung,
  titel,
  kalibriert,
  ohneStreuung,
}: {
  wert: number;
  unten: number;
  oben: number;
  einheit?: string;
  stellen?: number;
  skalaMax?: number;
  niveau?: number;
  beschriftung: string;
  /** Benennung des Werts über der Zahl, etwa „erwartete Anzahl“. */
  titel?: string;
  /** Ohne Kalibrierung trägt das Intervall den Zusatz „nicht kalibriert“. */
  kalibriert?: boolean;
  /** Satz statt eines Intervalls, das auf einen Punkt fällt und so Gewissheit vortäuschen würde. */
  ohneStreuung?: string;
}) {
  const { t, zahl, prozent } = useSprache();
  const [links, rechts, schritt] = skalaMax ? [0, skalaMax, skalaMax] : ausschnitt(wert, unten, oben);
  const lage = (x: number) => `${Math.min(Math.max((x - links) / (rechts - links), 0), 1) * 100}%`;
  const randStellen = stellenVon(schritt);
  return (
    <figure className="intervall" aria-label={beschriftung} data-kalibriert={kalibriert === false ? "nein" : undefined}>
      {titel && <span className="intervall-titel">{titel}</span>}
      <div className="intervall-wert">
        <span className="intervall-zahl">{zahl(wert, stellen)}</span>
        {einheit && <span className="intervall-einheit">{einheit}</span>}
      </div>
      <div className="intervall-achse" aria-hidden="true">
        <span
          className="intervall-spanne"
          style={{ left: lage(unten), width: `calc(${lage(oben)} - ${lage(unten)})` }}
        />
        <span className="intervall-punkt" style={{ left: lage(wert) }} />
      </div>
      <div className="intervall-skala" aria-hidden="true">
        <span>{zahl(links, randStellen)}</span>
        <span>{zahl(rechts, randStellen)}</span>
      </div>
      {ohneStreuung && oben <= unten ? (
        <figcaption className="intervall-text">{ohneStreuung}</figcaption>
      ) : (
        <figcaption className="intervall-text">
          {t("intervall.ki", { niveau: prozent(niveau) })} {zahl(unten, stellen)} {t("intervall.bis")} {zahl(oben, stellen)}
          {einheit ? ` ${einheit}` : ""}
          {kalibriert === false && (
            <span className="intervall-hinweis">
              <span className="intervall-muster" aria-hidden="true" /> {t("wahrscheinlichkeit.unkalibriert")}
            </span>
          )}
        </figcaption>
      )}
    </figure>
  );
}

/** Nächster runder Wert ab x für das Ende einer Skala, etwa 5, 10, 20 oder 25. */
function runderSchritt(x: number): number {
  if (x <= 0) return 1;
  const stufe = 10 ** Math.floor(Math.log10(x));
  const faktor = [1, 2, 2.5, 5, 10].find((f) => f * stufe >= x) ?? 10;
  return faktor * stufe;
}

/*
 * Achse um das Intervall. Links und rechts bleibt je eine Intervallbreite Luft, die Ränder liegen
 * auf runden Werten und nie unter null. So nimmt das Intervall etwa ein Drittel der Achse ein,
 * und Lage und Grenzen sind auch bei schmalen Intervallen ablesbar.
 */
/* Nachkommastellen eines Schritts in Dezimalschreibweise, 0,25 braucht zwei und 0,025 drei. Die
   Enden der Achse sind Vielfache des Schritts und brauchen nicht mehr. */
function stellenVon(schritt: number): number {
  const [, nachkomma = ""] = schritt.toFixed(10).replace(/0+$/, "").split(".");
  return nachkomma.length;
}

export function ausschnitt(wert: number, unten: number, oben: number): [number, number, number] {
  const breite = Math.max(oben - unten, Math.abs(wert) * 0.05, 1e-6);
  const roh = [Math.min(unten, wert) - breite, Math.max(oben, wert) + breite] as const;
  const schritt = runderSchritt((roh[1] - roh[0]) / 4);
  const links = Math.max(0, Math.floor(roh[0] / schritt) * schritt);
  const rechts = Math.ceil(roh[1] / schritt) * schritt;
  return [Number(links.toFixed(6)), Number(rechts.toFixed(6)), schritt];
}
