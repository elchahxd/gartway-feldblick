import { Gauge, Layers, MapPin, ShieldAlert, Shuffle } from "lucide-react";
import type { ReactNode } from "react";
import { Abzeichen } from "../components/Grundbausteine";
import { useSprache, type Schluessel } from "../i18n";
import { gruppeVon } from "./typen";

/* Jeder Prüfgrund trägt ein eigenes Symbol, damit gleich gefärbte Gründe unterscheidbar bleiben. */
const SYMBOL: Record<string, ReactNode> = {
  menge_gross: <Layers aria-hidden="true" />,
  wahrscheinlichkeit_gering: <Gauge aria-hidden="true" />,
  hinweis_vorwissen: <MapPin aria-hidden="true" />,
  schutzhinweis: <ShieldAlert aria-hidden="true" />,
  stichprobe: <Shuffle aria-hidden="true" />,
};

/* Symbol des Prüfgrunds, der eine Bestimmung unsicher macht. Fotoansicht und Prüfliste zeigen so
   für denselben Zustand dasselbe Symbol. */
export function pruefSymbol(gruende: string[]): ReactNode {
  const unsicher = gruende.find((g) => gruppeVon(g) === "unsicher");
  return unsicher ? SYMBOL[unsicher] : undefined;
}

export function Gruende({ gruende, stichprobe }: { gruende: string[]; stichprobe: boolean }) {
  const { t } = useSprache();
  const liste = [...new Set(gruende.concat(stichprobe ? ["stichprobe"] : []))];
  return (
    <span className="gruende">
      {liste.map((g) => (
        <Abzeichen
          key={g}
          art={gruppeVon(g) === "schutzhinweis" ? "warnung" : g === "stichprobe" ? "neutral" : g === "hinweis_vorwissen" ? "hinweis" : "unsicher"}
          symbol={SYMBOL[g]}
        >
          {t(`grund.${g}` as Schluessel)}
        </Abzeichen>
      ))}
    </span>
  );
}

/* Prüfgründe als Nebensätze für einen Satz mit „weil“. Beim Vorwissen nennt der Text die Hinweise
   selbst und bei Hinweisen je Art die betroffenen Arten. */
export const JE_ART = new Set(["kein_nachweis_50km", "ausserhalb_beobachtungsmonate"]);

export function grundTexte(
  gruende: string[],
  hinweise: ({ code: string } & Record<string, unknown>)[],
  t: (schluessel: Schluessel, werte?: Record<string, string>) => string,
  artname: (schluessel: number) => string,
  aufzaehlung: (teile: string[]) => string,
): string[] {
  return gruende.flatMap((g) => {
    if (g !== "hinweis_vorwissen") return [t(`grundsatz.${g}` as Schluessel)];
    const codes = [...new Set(hinweise.map((h) => h.code))].filter(
      (c) => JE_ART.has(c) || c === "vorwissen_verdraengt_bild",
    );
    if (!codes.length) return [t("grundsatz.hinweis_vorwissen")];
    return codes.map((c) => {
      if (!JE_ART.has(c)) return t(`grundsatz.vorwissen.${c}` as Schluessel);
      const namen = [...new Set(hinweise.filter((h) => h.code === c).map((h) => artname(Number(h.taxon_key))))];
      // Im Satz zum Prüfgrund stehen höchstens drei Namen, die vollständige Liste steht bei den Hinweisen.
      const kurz = namen.length > 3 ? [...namen.slice(0, 2), t("grundsatz.weitereArten", { anzahl: String(namen.length - 2) })] : namen;
      return t(`grundsatz.vorwissen.${c}` as Schluessel, { arten: aufzaehlung(kurz) });
    });
  });
}
