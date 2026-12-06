import type { ArtErgebnis } from "../foto/typen";
import type { Schluessel } from "../i18n/de";

/* Antworten der Begutachtung. Namen folgen der Schnittstelle. */

export type Grund = "unsicher" | "hinweis" | "schutzhinweis" | "stichprobe";
export const GRUENDE: Grund[] = ["unsicher", "hinweis", "schutzhinweis", "stichprobe"];

export interface Fall {
  prediction: ArtErgebnis;
  photo_id: string;
  file_name: string;
  capture_kind: string | null;
  survey_id: string | null;
  plot_id: string | null;
  priority: number;
  random_sample: boolean;
  reasons: string[];
}

export interface Pruefung {
  id: string;
  photo_id: string;
  target: "SPECIES" | "DETECTION" | "CLUSTER" | "CAPTURE_KIND";
  target_id: string;
  action: string;
  before: Record<string, unknown>;
  after: { status?: string; final_taxon_id?: number | null; final_rank?: string | null; name?: string | null } & Record<
    string,
    unknown
  >;
  comment: string;
  random_sample: boolean;
  status: "PENDING_SECOND" | "FINAL";
  reviewer_id: string | null;
  second_reviewer_id: string | null;
  created_at: string;
}

export interface Pruefliste {
  items: Fall[];
  total: number;
  pending_second: Pruefung[];
  four_eyes: boolean;
  max_set_size: number;
  min_probability: number;
}

export interface Kennzahl {
  stichprobe: { stichprobe: number; bestaetigt: number; anteil: number | null; intervall_95: [number, number] | null };
  pruefliste_offen: number;
  stichprobenanteil: number;
}

export interface TaxonTreffer {
  id: number | null;
  gbif_key: number | null;
  canonical_name: string;
  rank: string;
  name_de: string | null;
  name_en: string | null;
  source: string;
}

export interface Markierungsklasse {
  object_set: string;
  label: string;
  group: string;
  label_text: { de: string; en: string };
}

export interface Deckungsklasse {
  key: string;
  label: { de: string; en: string };
  vegetation: boolean;
}

/* Text für das Abzeichen einer Bestimmung zur Prüfung. Bei unsicheren nennt er den ersten Grund,
   der wie der Filter der Prüfliste mit „unsicher“ beginnt. */
export function pruefSchluessel(gruende: string[]): Schluessel {
  const unsicher = gruende.find((g) => gruppeVon(g) === "unsicher");
  return unsicher ? (`grund.${unsicher}` as Schluessel) : "arten.zurPruefung";
}

/* Die Gruppe eines Prüfgrunds, wie die Prüfliste ihn filtert. */
export function gruppeVon(grund: string): Grund | null {
  if (grund === "menge_gross" || grund === "wahrscheinlichkeit_gering") return "unsicher";
  if (grund === "hinweis_vorwissen") return "hinweis";
  if (grund === "schutzhinweis") return "schutzhinweis";
  if (grund === "stichprobe") return "stichprobe";
  return null;
}

/* Unsicher heißt eine Bestimmung nur mit großer Menge oder geringem Wert, wie im Filter der Prüfliste.
   Andere Gründe führen ebenfalls zur Prüfung, machen die Bestimmung aber nicht unsicher. */
export function istUnsicher(gruende: string[]): boolean {
  return gruende.some((g) => gruppeVon(g) === "unsicher");
}

/* Fälle, die in dieser Sitzung des Browsers begutachtet wurden. */
const SCHLUESSEL = "feldblick.begutachtet";

export function sitzungsStand(): string[] {
  try {
    const wert = sessionStorage.getItem(SCHLUESSEL);
    return wert ? (JSON.parse(wert) as string[]) : [];
  } catch {
    return [];
  }
}

export function merkeBegutachtet(id: string): string[] {
  const liste = sitzungsStand();
  if (!liste.includes(id)) liste.push(id);
  try {
    sessionStorage.setItem(SCHLUESSEL, JSON.stringify(liste));
  } catch {
    /* Ohne Speicher zählt der Stand nur bis zum Neuladen. */
  }
  return liste;
}
