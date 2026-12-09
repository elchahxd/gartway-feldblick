import { Link } from "react-router";
import { bereitIn } from "../components/bereit";
import { useSprache, type Schluessel } from "../i18n";

/*
 * Anzeige der Bildanalyse im Kopf. Sie nennt, was tatsächlich rechnet. Mit einer GPU nach Bedarf
 * oder einer dauerhaft verbundenen GPU heißt sie „GPU“ mit dem Zustand der GPU. Ohne GPU heißt
 * sie „Analyse“, damit keine GPU behauptet wird, die es nicht gibt. Die Ansicht Betrieb verwendet
 * dieselben Wörter über `analyseWorte`.
 */

export type Betriebsart = "bedarf" | "dauerhaft" | "cpu" | "kein_worker";

export interface Analysezustand {
  state: "ungesteuert" | "aus" | "startet" | "bereit" | "arbeitet" | "gesperrt";
  mode: Betriebsart;
  queued: number;
  running: number;
  expected_ready_at: string | null;
}

type Text = (schluessel: Schluessel, werte?: Record<string, string | number>) => string;

/* Titel und Zustandswort. In der Betriebsart ohne GPU steht statt eines Zustands der GPU der Ort der Rechnung. */
export function analyseWorte(stand: Pick<Analysezustand, "mode" | "state">, t: Text): { titel: string; zustand: string } {
  if (stand.mode === "cpu") return { titel: t("gpu.analyse"), zustand: t("gpu.aufCpu") };
  if (stand.mode === "kein_worker") return { titel: t("gpu.analyse"), zustand: t("gpu.ohneWorker") };
  return { titel: t("gpu.titel"), zustand: t(`gpu.${stand.state}`) };
}

/* Wartende Aufträge als Satzteil, mit eigener Einzahl. Ohne wartende Aufträge steht nichts. */
export function wartendText(anzahl: number, t: Text, zahl: (wert: number) => string): string | null {
  if (anzahl <= 0) return null;
  return anzahl === 1 ? t("gpu.wartetEins") : t("gpu.warten", { anzahl: zahl(anzahl) });
}

export function AnalyseAnzeige({ stand, verwaltung, bezug }: { stand: Analysezustand; verwaltung: boolean; bezug: number }) {
  const { t, zeit, zahl } = useSprache();
  const { titel, zustand } = analyseWorte(stand, t);
  // Bezugszeit ist der Abruf. Die Anzeige fragt alle zehn Sekunden neu.
  const erwartet = (ziel: string) => {
    const dauer = bereitIn(ziel, bezug, t, zahl);
    return dauer ? t("gpu.erwartetIn", { dauer }) : t("gpu.erwartet", { zeit: zeit(ziel) });
  };
  const details = [wartendText(stand.queued, t, zahl), stand.expected_ready_at ? erwartet(stand.expected_ready_at) : null]
    .filter(Boolean)
    .join(", ");
  const inhalt = (
    <>
      <span className="gpu-punkt" aria-hidden="true" />
      <span>
        {titel} <strong>{zustand}</strong>
        {details && <span className="gpu-details">, {details}</span>}
      </span>
    </>
  );
  if (verwaltung) {
    return (
      <Link className="gpu-anzeige" data-zustand={stand.state} data-betriebsart={stand.mode} to="/betrieb/gpu" title={t("gpu.zumBetrieb")}>
        {inhalt}
      </Link>
    );
  }
  return (
    <span className="gpu-anzeige" data-zustand={stand.state} data-betriebsart={stand.mode} role="status">
      {inhalt}
    </span>
  );
}
