import { useQuery } from "@tanstack/react-query";
import { ArrowRight, BookOpen, ChartLine, ClipboardList, FlaskConical, ShieldAlert, Stethoscope } from "lucide-react";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import { FehlerZustand, LeerZustand, Skelett } from "../components/Zustaende";
import { useSprache, type Schluessel } from "../i18n";
import { useBrotkrumen } from "../shell/Pfad";
import { ablaufName } from "./gemeinsam";
import { Inline } from "./Markdown";
import type { Nachweis, Reifegrad } from "./typen";

/* Die Skala dieser Anwendung endet mit Stufe 6. 7 bis 9 sind sichtbar, aber nicht vorgesehen. */
const STUFEN = [1, 2, 3, 4, 5, 6] as const;
/* Pfad, gegen den Verweise in Einträgen der Einstufung aufgelöst werden. */
const REGELN = "docs/validierung/reifegrad.md";

/* In der einzeiligen Übersicht steht Code als schlichter Text. */
function ohneCode(text: string): string {
  return text.replaceAll("`", "");
}

export function useReifegrad() {
  return useQuery({ queryKey: ["qualitaet", "reifegrad"], queryFn: () => api<Reifegrad[]>("/api/v1/quality/maturity") });
}

function Leiter({ stufe, obergrenze, gross = false }: { stufe: number; obergrenze: number; gross?: boolean }) {
  return (
    <span className="trl-leiter" data-gross={gross || undefined} aria-hidden="true">
      {STUFEN.map((n) => (
        <span key={n} className="trl-stufe" data-erreicht={n <= stufe || undefined} data-getragen={(n > stufe && n <= obergrenze) || undefined}>
          {gross && n}
        </span>
      ))}
      <span className="trl-stufe trl-rest">{gross && "7–9"}</span>
    </span>
  );
}

export function ReifegradUebersicht() {
  const { t } = useSprache();
  const abfrage = useReifegrad();
  if (abfrage.isPending) return <Skelett zeilen={8} hoehe={40} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  const liste = abfrage.data;
  if (liste.length === 0) {
    return <LeerZustand titel={t("reifegrad.leer")} text={t("reifegrad.leerText")} />;
  }
  return (
    <section className="tafel reifegrad-tafel" aria-labelledby="reifegrad-titel">
      <div className="abschnitt-kopf">
        <div>
          <h2 id="reifegrad-titel">{t("reifegrad.titel")}</h2>
          <p className="abschnitt-text">
            {t("reifegrad.text")}{" "}
            <Link to={`/qualitaet/dokument?pfad=${encodeURIComponent(REGELN)}`}>{t("reifegrad.regeln")}</Link>
          </p>
        </div>
      </div>
      <div className="trl-skala" aria-hidden="true">
        <span />
        <span className="trl-leiter">
          {STUFEN.map((n) => (
            <span key={n} className="trl-skala-zahl">
              {n}
            </span>
          ))}
          <span className="trl-skala-zahl trl-rest">7–9</span>
        </span>
        <span />
      </div>
      <ol className="trl-liste">
        {liste.map((r) => (
          <li key={r.workflow}>
            <Link to={`/qualitaet/reifegrad/${r.workflow}`} className="trl-zeile">
              <span className="trl-name">{ablaufName(t, r.workflow)}</span>
              <Leiter stufe={r.level} obergrenze={r.ceiling} />
              <span className="trl-stand">
                <span className="trl-einstufung">
                  <strong>{t("reifegrad.stufe", { stufe: r.level })}</strong>
                  {r.level < 6 && <span className="leise">{t("reifegrad.fehltKurz", { stufe: r.level + 1 })}</span>}
                </span>
                <span className="trl-naechstes">{ohneCode(r.missing[0] ?? r.next_requirement)}</span>
              </span>
              <span className="nur-vorleser">{t("reifegrad.vorleser", { stufe: r.level, obergrenze: r.ceiling })}</span>
            </Link>
          </li>
        ))}
      </ol>
      <div className="trl-legende">
        <span>
          <span className="trl-stufe" data-erreicht aria-hidden="true" /> {t("reifegrad.legendeErreicht")}
        </span>
        <span>
          <span className="trl-stufe" data-getragen aria-hidden="true" /> {t("reifegrad.legendeGetragen")}
        </span>
        <span>
          <span className="trl-stufe" aria-hidden="true" /> {t("reifegrad.legendeOffen")}
        </span>
        <span>
          <span className="trl-stufe trl-rest" aria-hidden="true" /> {t("reifegrad.legendeRest")}
        </span>
      </div>
    </section>
  );
}

function NachweisSymbol({ art }: { art: Nachweis["kind"] }) {
  if (art === "test") return <FlaskConical aria-hidden="true" />;
  if (art === "lauf") return <ChartLine aria-hidden="true" />;
  if (art === "dokument") return <BookOpen aria-hidden="true" />;
  if (art === "stichprobe") return <Stethoscope aria-hidden="true" />;
  return <ClipboardList aria-hidden="true" />;
}

function NachweisZiel({ n }: { n: Nachweis }) {
  const { t } = useSprache();
  if (n.run_id) {
    return (
      <Link to={`/qualitaet/laeufe/${n.run_id}`} className="nachweis-ziel">
        {t("reifegrad.zumLauf")}
        <ArrowRight aria-hidden="true" />
      </Link>
    );
  }
  if (n.document) {
    return (
      <Link to={`/qualitaet/dokument?pfad=${encodeURIComponent(n.document)}`} className="nachweis-ziel">
        {n.kind === "lauf" ? t("reifegrad.zumBericht") : t("reifegrad.zumDokument")}
        <ArrowRight aria-hidden="true" />
      </Link>
    );
  }
  return null;
}

export function ReifegradAnsicht() {
  const { ablauf = "" } = useParams();
  const { t, datum } = useSprache();
  const abfrage = useReifegrad();
  const name = ablaufName(t, ablauf);
  useBrotkrumen([{ text: t("qualitaet.bereich_reifegrad"), ziel: "/qualitaet/reifegrad" }, { text: name }]);
  if (abfrage.isPending) return <Skelett zeilen={6} hoehe={32} />;
  if (abfrage.isError) return <FehlerZustand fehler={abfrage.error} erneut={() => void abfrage.refetch()} />;
  const r = abfrage.data.find((e) => e.workflow === ablauf);
  if (!r) return <LeerZustand titel={t("reifegrad.unbekannt")} aktion={<Link to="/qualitaet/reifegrad">{t("reifegrad.zurUebersicht")}</Link>} />;
  return (
    <div className="reifegrad-ansicht">
      <div className="seite-kopf">
        <div>
          <p className="seite-oberzeile">{t("reifegrad.oberzeile")}</p>
          <h1>{t("reifegrad.ansichtTitel", { ablauf: name, stufe: r.level })}</h1>
          <p>{r.rationale}</p>
        </div>
      </div>
      <div className="tafel reifegrad-kopf">
        <Leiter stufe={r.level} obergrenze={r.ceiling} gross />
        <dl className="kennzahlen-klein">
          <div>
            <dt>{t("reifegrad.eingestuft")}</dt>
            <dd>{t("reifegrad.stufe", { stufe: r.level })}</dd>
          </div>
          <div>
            <dt>{t("reifegrad.obergrenze")}</dt>
            <dd>{t("reifegrad.stufe", { stufe: r.ceiling })}</dd>
          </div>
          <div>
            <dt>{t("reifegrad.fassung")}</dt>
            <dd>{t("reifegrad.fassungWert", { fassung: r.version, datum: datum(r.assessed_at) })}</dd>
          </div>
        </dl>
      </div>
      <div className="reifegrad-raster">
        <section className="tafel" aria-labelledby="nachweise-titel">
          <h2 id="nachweise-titel">{t("reifegrad.nachweise", { anzahl: r.evidence.length })}</h2>
          <ul className="nachweis-liste">
            {r.evidence.map((n) => (
              <li key={`${n.kind}-${n.target}`} className="nachweis" data-art={n.kind}>
                <span className="nachweis-symbol">
                  <NachweisSymbol art={n.kind} />
                </span>
                <div className="nachweis-text">
                  <span className="nachweis-art">{t(`nachweisart.${n.kind}` as Schluessel)}</span>
                  <p>{n.description}</p>
                  <code className="nachweis-pfad">{n.target}</code>
                  {n.check && <span className="nachweis-pruefung">{n.check}</span>}
                </div>
                <NachweisZiel n={n} />
              </li>
            ))}
          </ul>
        </section>
        <div className="reifegrad-seite">
          <section className="tafel" aria-labelledby="fehlend-titel">
            <h2 id="fehlend-titel">{t("reifegrad.fehlend", { stufe: Math.min(r.level + 1, 6) })}</h2>
            <p className="abschnitt-text">{t("reifegrad.regel", { regel: r.next_requirement })}</p>
            <ol className="schrittliste">
              {r.missing.map((m) => (
                <li key={m}>
                  <Inline text={m} pfad={REGELN} />
                </li>
              ))}
            </ol>
          </section>
          <section className="tafel" aria-labelledby="risiken-titel">
            <h2 id="risiken-titel">
              <ShieldAlert aria-hidden="true" className="titel-symbol" />
              {t("reifegrad.risiken")}
            </h2>
            <ul className="risiko-liste">
              {r.risks.map((m) => (
                <li key={m}>
                  <Inline text={m} pfad={REGELN} />
                </li>
              ))}
            </ul>
          </section>
          {r.history.length > 1 && (
            <section className="tafel" aria-labelledby="verlauf-titel">
              <h2 id="verlauf-titel">{t("reifegrad.verlauf")}</h2>
              <ol className="verlauf-liste">
                {r.history.map((h) => (
                  <li key={h.version}>{t("reifegrad.verlaufEintrag", { fassung: h.version, stufe: h.level, datum: datum(h.assessed_at) })}</li>
                ))}
              </ol>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
