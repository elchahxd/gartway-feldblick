import { useQuery } from "@tanstack/react-query";
import { Cpu, FlaskConical, Gauge, MessageSquareText } from "lucide-react";
import { api } from "../api/client";
import { Abzeichen } from "../components/Grundbausteine";
import { useSprache, type Schluessel } from "../i18n";
import { pruefart, type Intervallwerte, type Laufdetail, type Laufuebersicht } from "./typen";

const ABLAEUFE = new Set([
  "artbestimmung",
  "bildzuordnung",
  "kronen",
  "blueten",
  "struktur",
  "beschreibung",
  "bluetenzaehlung",
  "kronenerkennung",
  "strukturanalyse",
  "zusammensetzung",
  "lebensraumkontext",
]);

export function ablaufName(t: (s: Schluessel) => string, ablauf: string): string {
  return ABLAEUFE.has(ablauf) ? t(`ablauf.${ablauf}` as Schluessel) : ablauf;
}

/* Art der Prüfung als Abzeichen mit Symbol. Ein Simulatorlauf ist nie eine Messung. */
export function Pruefartabzeichen({ check }: { check: string }) {
  const { t } = useSprache();
  const art = pruefart(check);
  const symbol =
    art === "simulator" ? (
      <FlaskConical aria-hidden="true" />
    ) : art === "gpu" ? (
      <Gauge aria-hidden="true" />
    ) : art === "sprachmodell" ? (
      <MessageSquareText aria-hidden="true" />
    ) : (
      <Cpu aria-hidden="true" />
    );
  return (
    <Abzeichen art={art === "simulator" ? "automatisch" : "hinweis"} symbol={symbol}>
      {t(`pruefart.${art}` as Schluessel)}
    </Abzeichen>
  );
}

export function useLauf(id: string | undefined) {
  return useQuery({
    queryKey: ["qualitaet", "lauf", id],
    queryFn: () => api<Laufdetail>(`/api/v1/quality/runs/${id ?? ""}`),
    enabled: Boolean(id),
    refetchInterval: (abfrage) => {
      const status = abfrage.state.data?.status;
      return status === "QUEUED" || status === "RUNNING" ? 2000 : false;
    },
  });
}

export function useLaeufe() {
  return useQuery({
    queryKey: ["qualitaet", "laeufe"],
    queryFn: () => api<Laufuebersicht[]>("/api/v1/quality/runs?limit=200"),
    refetchInterval: (abfrage) =>
      abfrage.state.data?.some((l) => l.status === "QUEUED" || l.status === "RUNNING") ? 3000 : false,
  });
}

/* Anteil mit zwei Nachkommastellen in Prozent oder als Zahl, je nach Kennzahl. */
export function useFormat() {
  const { zahl, prozent, t } = useSprache();
  const anteil = (wert: number | null | undefined, stellen = 1) =>
    wert === null || wert === undefined || Number.isNaN(wert) ? t("qualitaet.nichtBestimmt") : prozent(wert, stellen);
  const wert = (w: number | null | undefined, stellen = 3) =>
    w === null || w === undefined || Number.isNaN(w) ? t("qualitaet.nichtBestimmt") : zahl(w, stellen);
  const intervall = (block: Intervallwerte | undefined | null, alsAnteil = true, stellen = 1) =>
    block && block.unten !== null && block.oben !== null
      ? t("qualitaet.intervall", {
          unten: alsAnteil ? prozent(block.unten, stellen) : zahl(block.unten, stellen),
          oben: alsAnteil ? prozent(block.oben, stellen) : zahl(block.oben, stellen),
        })
      : t("qualitaet.ohneIntervall");
  return { anteil, wert, intervall };
}

/* Kleiner Balken für Wert und Intervall in Tabellen, Skala 0 bis 1. */
export function Intervallstrich({ wert, unten, oben, beschriftung }: { wert: number | null; unten: number | null; oben: number | null; beschriftung: string }) {
  if (wert === null) return null;
  const lage = (x: number) => `${Math.min(Math.max(x, 0), 1) * 100}%`;
  return (
    <span className="intervallstrich" role="img" aria-label={beschriftung}>
      {unten !== null && oben !== null && <span className="intervallstrich-spanne" style={{ left: lage(unten), width: `calc(${lage(oben)} - ${lage(unten)})` }} />}
      <span className="intervallstrich-punkt" style={{ left: lage(wert) }} />
    </span>
  );
}

export function Fortschritt({ anteil, beschriftung }: { anteil: number; beschriftung: string }) {
  return (
    <span className="laufbalken" role="progressbar" aria-label={beschriftung} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(anteil * 100)}>
      <span style={{ width: `${Math.round(anteil * 100)}%` }} />
    </span>
  );
}
