import { useEffect, useRef, useState } from "react";
import { useSprache, type Schluessel } from "../i18n";
import { offen, type Auftrag } from "./typen";

/*
 * Ansagen für Vorleseprogramme, wenn eine Analyse des Fotos ihren Stand wechselt. Die sichtbare
 * Zeile über den Reitern nennt nur die Zahl offener Aufträge. Die Ansage sagt, welche Analyse
 * wartet, läuft, fertig ist oder scheitert, und meldet, wenn alle abgeschlossen sind.
 */

const PHASEN: Record<string, Schluessel> = {
  wartend: "ansage.wartend",
  gpu_startet: "ansage.gpuStartet",
  laeuft: "ansage.laeuft",
  fertig: "ansage.fertig",
  fehler: "ansage.fehler",
  abgebrochen: "ansage.abgebrochen",
};

export interface Standwechsel {
  art: string;
  phase: string;
}

/* Wechsel zwischen zwei Abfragen. Aufträge der ersten Abfrage gelten als bekannt und werden nicht angesagt. */
export function standwechsel(vorher: Auftrag[], jetzt: Auftrag[]): { wechsel: Standwechsel[]; alleFertig: boolean } {
  const alt = new Map(vorher.map((a) => [a.job_id, a.phase]));
  const wechsel = jetzt
    .filter((a) => alt.get(a.job_id) !== a.phase && (alt.has(a.job_id) || offen(a)))
    .map((a) => ({ art: a.kind, phase: a.phase }));
  const alleFertig = vorher.some(offen) && !jetzt.some(offen);
  return { wechsel, alleFertig };
}

export function useAnalyseAnsage(auftraege: Auftrag[] | undefined): string {
  const { t } = useSprache();
  const vorher = useRef<Auftrag[] | null>(null);
  const [ansage, setzeAnsage] = useState("");
  useEffect(() => {
    if (!auftraege) return;
    const alt = vorher.current;
    vorher.current = auftraege;
    if (!alt) return;
    const { wechsel, alleFertig } = standwechsel(alt, auftraege);
    const saetze = wechsel.flatMap(({ art, phase }) => {
      const schluessel = PHASEN[phase];
      if (!schluessel) return [];
      // Unbekannte Arten von Aufträgen heißen wie in der Schnittstelle.
      return [t(schluessel, { analyse: t(`auftragsart.${art}` as Schluessel) || art })];
    });
    if (alleFertig) saetze.push(t("ansage.alleFertig"));
    if (saetze.length) setzeAnsage(saetze.join(" "));
  }, [auftraege, t]);
  return ansage;
}
