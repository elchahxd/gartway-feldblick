/* Antworten der Schnittstelle für Foto und Ergebnisse, so weit die Ansicht sie braucht. */

export type Text2 = { de: string; en: string };

export interface FotoDaten {
  id: string;
  project_id: string;
  survey_id: string | null;
  plot_id: string | null;
  file_name: string;
  width: number;
  height: number;
  size_bytes: number;
  captured_at: string | null;
  location: { lat: number; lon: number } | null;
  location_source: string | null;
  location_accuracy_m: number | null;
  capture_kind: "CLOSEUP" | "TOPDOWN" | "OBLIQUE" | "LANDSCAPE" | "AERIAL" | null;
  capture_kind_confidence: number | null;
  capture_kind_source: string | null;
  capture_kind_scores: { kombiniert?: Record<string, number>; modell?: Record<string, number>; hinweise?: unknown[] } & Record<string, unknown>;
  quality_findings: { code: string; wert?: number; schwelle?: number }[];
  metadata: Record<string, unknown>;
  license: string;
  creator: string | null;
  source_url: string | null;
  status: "UPLOADED" | "PROCESSING" | "ANALYSED" | "FAILED";
  has_tiles: boolean;
  created_at: string;
}

export interface ArtKandidat {
  taxon_id: number;
  taxon_key: number;
  canonical_name: string;
  scientific_name: string;
  name_de: string | null;
  name_en: string | null;
  genus: string | null;
  family: string | null;
  probability: number;
  prior?: number;
  protected: boolean;
  hinweise?: string[];
}

export interface Region {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface ArtErgebnis {
  id: string;
  job_id: string | null;
  region: Region | null;
  model: string;
  model_revision: string;
  calibrated: boolean;
  temperature: number;
  set_level: number;
  /** Verfahren der kalibrierten Menge, `lac` oder bei älteren Ergebnissen `aps`. */
  set_method?: string | null;
  set_sentence: Text2;
  explanation_path: string;
  candidates: ArtKandidat[];
  prediction_set: ArtKandidat[];
  top: ArtKandidat | null;
  top_probability: number | null;
  higher_rank: { rank: string; name: string; probability: number } | null;
  hints: ({ code: string } & Record<string, unknown>)[];
  prior: {
    status: string;
    reason: string | null;
    used: boolean;
    level: string | null;
    weight: number | null;
    weight_source: string | null;
    calibrated: boolean | null;
    cell: { lat: number; lon: number; groesse_grad: number } | null;
    radius_km: number | null;
    years: [number, number] | null;
    month: number | null;
    state: string | null;
    limitations: string[];
    evidence: string[];
    occurrences?: Fundpunkte | null;
  };
  without_prior: {
    candidates: ArtKandidat[];
    prediction_set: ArtKandidat[];
    top: ArtKandidat | null;
    top_probability: number | null;
    calibrated: boolean;
    set_sentence: Text2;
  } | null;
  needs_review: boolean;
  review_reasons: string[];
  status: "PROPOSED" | "CONFIRMED" | "CORRECTED" | "REJECTED";
  automatic: boolean;
  candidate_list: ListenWahl | null;
  created_at: string;
}

/* Kandidatenliste einer Bestimmung und warum sie gewählt wurde. */
export interface ListenWahl {
  slug: string | null;
  name: string | null;
  group: string | null;
  reason: "markierung" | "projekt" | "bildzuordnung" | "standard" | null;
  subject: string | null;
  not_loaded: string | null;
  detection: { id: string; gruppe: string | null; klasse: string; objektsatz: string | null } | null;
}

export interface Kandidatenliste {
  slug: string;
  name: string;
  group: string;
  size: number;
  retrieved_at: string | null;
  default: boolean;
  detection_groups: string[];
  subjects: string[];
}

/* Artengruppe der Liste, für die Kalibrierung und Prüfsatz vorliegen. */
export const GEMESSENE_GRUPPE = "gefaesspflanzen";

export interface Zaehlung {
  id: string;
  job_id: string | null;
  object_set: string;
  group: string;
  label: Text2;
  kind: string;
  model: string;
  model_revision: string;
  automatic: {
    expected: number;
    lower: number;
    upper: number;
    level: number;
    method: string;
    detections: number;
    display_threshold: number;
    above_threshold: number;
  };
  corrected: { expected: number; lower: number; upper: number; confirmed: number; rejected: number } | null;
  density: {
    area_m2: number;
    source: "rahmen" | "probeflaeche";
    counted: number;
    automatic: { expected: number; lower: number; upper: number };
    corrected?: { expected: number; lower: number; upper: number };
    level: number;
    assumptions: Text2[];
  } | null;
  calibrated: boolean;
  calibration_note: Text2 | null;
  params: Record<string, unknown>;
  seed: number;
  code_version: string;
  created_at: string;
}

export interface Markierung {
  id: string;
  label: string;
  label_text: Text2;
  group: string | null;
  object_set: string | null;
  score: number | null;
  probability: number | null;
  bbox: [number, number, number, number];
  origin: string;
  status: string;
  above_threshold: boolean;
  job_id: string | null;
}

export interface Cluster {
  index: number;
  color: string;
  area_fraction: number;
  label: string | null;
  label_taxon_id: number | null;
  suggestions: {
    taxon_id: number;
    scientific_name: string;
    name_de: string | null;
    name_en: string | null;
    probability: number;
    calibrated: boolean;
    crops: number;
    crops_with_taxon: number;
  }[];
}

export interface Struktur {
  id: string;
  job_id: string | null;
  encoder: string;
  encoder_revision: string;
  library: string | null;
  quality: string;
  quality_note: Text2 | null;
  method: string | null;
  patch_fraction: number | null;
  flips: boolean | null;
  working_size: [number, number] | null;
  diversity_index: number | null;
  diversity_label: Text2;
  color_note: Text2;
  clusters: Cluster[];
  shared_clusters: boolean;
  suggestion_note: Text2;
  files: Record<string, string>;
  device: string;
  runtime_seconds: number;
  seed: number;
  code_version: string;
  automatic: boolean;
  current: boolean;
  created_at: string;
}

export interface Beleg {
  id: string;
  kind: string;
  source: string;
  title: string;
  citation: string;
  license: string | null;
  url: string | null;
  retrieved_at: string;
  sha256: string;
  uses?: string[];
}

export interface Schutzgebiet {
  id: string;
  name: string;
  angabe: string;
  quelle: string;
  kennung: string;
  kategorie: string;
  kategorie_name: Text2;
  abstand_m?: number;
}

export interface KontextAntwort {
  has_location: boolean;
  context: {
    id: string;
    created_at: string;
    landcover: {
      status: string;
      quelle?: string;
      klasse?: number;
      klasse_name?: Text2;
      anteile?: Record<string, number>;
      namen?: Record<string, Text2>;
      umkreis_m?: number;
      am_rand_beschnitten?: boolean;
    };
    protected_areas: Schutzgebiet[];
    nearest_protected_area: (Schutzgebiet & { status?: undefined }) | { status: string };
    elevation: { wert_m: number | null; status: string; quelle?: string };
    habitat_suggestion: {
      vorschlag: string;
      wahrscheinlichkeit: number;
      werte: Record<string, number>;
      modell: string;
      revision: string;
      automatisch: boolean;
    } | null;
    comparison: { status: string; foto: string; passende_lebensraeume: string[] } | null;
    conflict: string | null;
    evidence: Beleg[];
    sources: { source: string; license: string }[];
  } | null;
  open_job: { id: string; status: string } | null;
  labels: Record<string, Text2>;
}

export interface Auftrag {
  job_id: string;
  kind: string;
  queue: string;
  status: "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED" | "CANCELLED";
  phase: string;
  position: number | null;
  progress: number | null;
  attempts: number;
  photo_id: string | null;
  gpu: { state: string; expected_ready_at: string | null; hint: { code: string; de: string; en: string } | null } | null;
  error_class: string | null;
  error_message: string | null;
  wait_seconds: number | null;
  run_seconds: number | null;
  gpu_seconds: number;
  cost_eur: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  model_versions: Record<string, string>;
  code_version: string | null;
}

export interface Steckbrief {
  taxon: {
    id: number;
    gbif_key: number;
    scientific_name: string;
    canonical_name: string;
    rank: string;
    family: string | null;
    name_de: string | null;
    name_en: string | null;
    iucn_category: string | null;
  };
  sources: Record<
    string,
    {
      status: string;
      summary: Record<string, unknown>;
      retrieved_at?: string | null;
      evidence: Beleg[];
    }
  >;
  open_job: { id: string; status: string } | null;
}

export const offen = (a: Auftrag) => a.status === "QUEUED" || a.status === "RUNNING";

/* Einzelne Fundmeldungen der wahrscheinlichsten Kandidaten im Umkreis, je Punkt Breite, Länge,
 * Jahr und Artschlüssel. */
export interface Fundpunkte {
  arten: { taxon_key: number; gesamt: number; gezeigt: number }[];
  punkte: [number, number, number, number][];
  vollstaendig: boolean;
}
