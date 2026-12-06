import type { Beleg, Text2 } from "../foto/typen";

export interface Quellenstand {
  status: string;
  retrieved_at: string | null;
}

export interface Artzeile {
  taxon_id: number;
  gbif_key: number | null;
  canonical_name: string;
  scientific_name: string;
  name_de: string | null;
  name_en: string | null;
  family: string | null;
  rank: string;
  photos: number;
  plots: number;
  photo_ids: string[];
  best_probability: number | null;
  occurrences: { radius_km: number; count: number; evidence_id: string } | null;
  threat: { code: string; source: string } | null;
  interactions: { kind: string; label: Text2; partners: number; examples: string[] }[];
  sources: Record<string, Quellenstand>;
}

export interface Artenliste {
  survey_id: string;
  photos: number;
  plots: number;
  identified_photos: number;
  confirmed: Artzeile[];
  proposed: Artzeile[];
}

export interface Flaechendichte {
  plot_id: string;
  code: string;
  area_m2: number;
  count: number;
  density: number;
  lower: number | null;
  upper: number | null;
  photos: number;
  source: string;
  corrected: boolean;
}

export interface Annahme {
  topic: string;
  de: string;
  en: string;
}

export interface Dichteschaetzung {
  survey_id: string;
  object_set: string;
  group: string;
  label: Text2;
  sampling_design: string;
  total_area_m2: number | null;
  plots: Flaechendichte[];
  n_plots: number;
  density: {
    mean: number;
    se: number;
    lower: number;
    upper: number;
    level: number;
    method: "poisson" | "bootstrap";
    replicates?: number;
    seed?: number;
    count?: number;
  } | null;
  detection_correction: { mean: number; lower: number; upper: number; precision: number; recall: number } | null;
  extrapolation: { total_area_m2: number; total: number; lower: number; upper: number; level: number; corrected: boolean } | null;
  hints: { code: string; anzahl?: number }[];
  assumptions: Annahme[];
  unit: string;
}

export interface Klasse {
  key: string;
  kind: "taxon" | "deckungsklasse";
  label: Text2;
  scientific_name: string | null;
}

export interface Indizes {
  richness: number;
  shannon: number | null;
  simpson: number | null;
  evenness: number | null;
}

export interface Zusammensetzung {
  survey_id: string;
  classes: Klasse[];
  plots: {
    plot_id: string;
    code: string;
    photos: number;
    analysed_photos: number;
    shares: Record<string, number>;
    excluded: Record<string, number>;
    indices: Indizes;
  }[];
  matrix: number[][];
  bray_curtis: { plots: string[]; dissimilarity: number[][]; similarity: number[][] } | null;
  ordination: {
    method: string;
    explained: number[];
    plots: { plot_id: string; code: string; axes: number[] }[];
    loadings: { key: string; axes: number[] }[];
  } | null;
  gamma: Indizes;
  index_note: Text2;
  share_note: Text2;
}

export interface Satz {
  text: string;
  belege: string[];
  befunde: string[];
  status: "belegt" | "markiert" | "entfernt";
}

export interface Belegeintrag {
  marke: string;
  art: string;
  schluessel: string;
  de: string;
  en: string;
  namen: string[];
  vorgeschlagene_namen: string[];
  zahlen: number[];
  schutz: boolean;
  verdaechtig: boolean;
  verweise: Record<string, string[]>;
}

export interface Beschreibung {
  id: string;
  scope: string;
  scope_id: string;
  language: "de" | "en";
  version: number;
  status: "DRAFT" | "RELEASED";
  body: string;
  label: string;
  generated: boolean;
  edited: boolean;
  model: string;
  prompt_version: string;
  sentences: Satz[];
  check_report: {
    saetze?: number;
    belegt?: number;
    markiert?: number;
    entfernt?: number;
    ausreichend?: boolean;
    befunde?: Record<string, number>;
    bearbeitet_aus?: number;
  };
  created_at: string;
  released_at: string | null;
}

export interface BeschreibungDetail extends Beschreibung {
  evidence_package: { eintraege?: Belegeintrag[] };
  taxon_names?: Record<string, { de: string | null; en: string | null }>;
}

export interface Beschreibungen {
  summaries: Beschreibung[];
  open_job: { id: string; status: string } | null;
  failed_job: { id: string; error_class: string | null; code: string | null; finished_at: string | null } | null;
}

export interface AufgeloesterBeleg {
  marker: string;
  kind: string;
  text: Text2;
  suspicious: boolean;
  photos: { id: string; file_name: string; plot_code: string | null }[];
  plots: { id: string; code: string }[];
  evidence: Beleg[];
  survey_id: string | null;
}

export interface Export {
  id: string;
  status: "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED" | "CANCELLED";
  format: string;
  scope: string;
  scope_id: string;
  options: Record<string, unknown>;
  created_at: string;
  finished_at: string | null;
  expires_at: string | null;
  sha256: string | null;
  bytes: number | null;
  counts: Record<string, number>;
  hints: string[];
  generalized: boolean | null;
  file_name: string;
  error: string | null;
}

export interface Markierungsklasse {
  object_set: string;
  label: string;
  group: string;
  label_text: Text2;
  group_text: Text2;
}

/* Gruppen der Zählung, je Objektmenge einmal, in der Reihenfolge des Servers. */
export function zaehlgruppen(klassen: Markierungsklasse[]): { object_set: string; group: string; text: Text2 }[] {
  const gesehen = new Set<string>();
  const gruppen: { object_set: string; group: string; text: Text2 }[] = [];
  for (const k of klassen) {
    const schluessel = `${k.object_set}/${k.group}`;
    if (gesehen.has(schluessel)) continue;
    gesehen.add(schluessel);
    gruppen.push({ object_set: k.object_set, group: k.group, text: k.group_text });
  }
  return gruppen;
}

/* Nachkommastellen nach Größenordnung, damit kleine Dichten lesbar bleiben. */
export function stellenFuer(wert: number): number {
  if (wert >= 100) return 0;
  if (wert >= 10) return 1;
  return 2;
}
