/* Antworten der Schnittstelle unter /api/v1/quality. */

export type Ablauf = "artbestimmung" | "bildzuordnung" | "kronen" | "blueten" | "struktur" | "beschreibung";
export type Laufstatus = "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED";

export interface PruefsatzVerweis {
  id: string;
  slug: string;
  name: string;
  version: string;
  kind: string;
}

export interface Pruefsatz extends PruefsatzVerweis {
  item_count: number;
  licenses: Record<string, number>;
  splits: Record<string, number>;
  project_id: string | null;
  created_at: string;
  datasheet: string | null;
  workflows: Ablauf[];
}

export interface PruefsatzDetail extends Pruefsatz {
  sources: Record<string, number>;
  creators: number;
  classes: number;
  runs: number;
}

export interface Stichprobeneintrag {
  id: string;
  entry: string;
  split: "CALIBRATION" | "TEST";
  label: string;
  license: string;
  creator: string | null;
  source: string;
  image: boolean;
}

export interface Leitkennzahl {
  key: string;
  value: number | null;
  low: number | null;
  high: number | null;
}

export interface Laufuebersicht {
  id: string;
  workflow: Ablauf;
  status: Laufstatus;
  progress: number;
  dataset: PruefsatzVerweis | null;
  config_version: string;
  check: string;
  simulator: boolean;
  results: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  headline: Leitkennzahl | null;
}

export interface Intervallwerte {
  unten: number | null;
  oben: number | null;
  mittel?: number | null;
}

export interface Zuverlaessigkeitsklasse {
  wahrscheinlichkeit: number;
  trefferquote: number;
  anzahl: number;
  von?: number;
  bis?: number;
}

export interface Mengenstufe {
  niveau: number;
  schwelle: number | null;
  abdeckung: number | null;
  abdeckung_ki: Intervallwerte;
  mittlere_groesse: number | null;
}

export interface Artzeile {
  taxon_key: number;
  name: string;
  anzahl: number;
  top1: number | null;
  top5: number | null;
  verwechselt_mit: string | null;
  verwechselt_anzahl: number;
}

export interface ArtKennzahlen {
  anzahl: { kalibrierteil: number; pruefteil: number };
  nicht_unter_kandidaten: number;
  temperatur: number | null;
  top1: number | null;
  top1_ki: Intervallwerte;
  top5: number | null;
  top5_ki: Intervallwerte;
  top1_je_art: number | null;
  top5_je_art: number | null;
  gattung: number | null;
  familie: number | null;
  ece_vorher: number | null;
  /** Erst in Läufen ab Dezember 2026 ausgewertet. */
  ece_vorher_ki?: Intervallwerte;
  ece_nachher: number | null;
  ece_nachher_ki: Intervallwerte;
  zuverlaessigkeit_vorher: Zuverlaessigkeitsklasse[];
  zuverlaessigkeit_nachher: Zuverlaessigkeitsklasse[];
  brier: number | null;
  enthaltung: { abdeckung: number; genauigkeit: number }[];
  mengen: Record<string, Mengenstufe>;
  verwechslungen: { richtig: string; vorhergesagt: string; anzahl: number }[];
  je_art?: Artzeile[];
  vorwissen?: {
    status: string;
    gewicht?: number;
    eintraege_pruefteil?: number;
    ohne?: { top1: number | null; top1_ki: Intervallwerte; top5: number | null; mengen: Record<string, Mengenstufe> };
    mit?: { top1: number | null; top1_ki: Intervallwerte; top5: number | null; mengen: Record<string, Mengenstufe> };
  };
}

export interface ZuordnungKennzahlen {
  anzahl: { kalibrierteil: number; pruefteil: number };
  genauigkeit: number | null;
  genauigkeit_ki: Intervallwerte;
  makro_f1: number | null;
  klassen: string[];
  verwechslungsmatrix: number[][];
  je_klasse: Record<string, { anzahl: number; trefferquote: number | null }>;
  ece: number | null;
}

export interface RahmenKennzahlen {
  anzahl: { kalibrierteil: number; pruefteil: number };
  schwelle: number;
  schwelle_quelle: string;
  iou: Record<
    string,
    {
      iou: number;
      richtig: number;
      falsch: number;
      verpasst: number;
      praezision: number | null;
      trefferquote: number | null;
      f1: number | null;
      f1_ki: Intervallwerte;
    }
  >;
  mae_anzahl: number | null;
  mae_anzahl_ki: Intervallwerte;
  mittlere_anzahl: number | null;
}

export interface StrukturKennzahlen {
  art: string;
  bilder: number;
  ari_startwerte_mittel: number | null;
  ari_startwerte_min: number | null;
  ari_gespiegelt_mittel: number | null;
  ari_gespiegelt_min: number | null;
  sekunden_je_megapixel: Record<string, number>;
  je_bild: { eintrag: string; ari_startwerte: number | null; ari_gespiegelt: number | null }[];
}

export interface BeschreibungKennzahlen {
  pakete: number;
  saetze: number;
  belegquote: number | null;
  namenstreue: number | null;
  zahlentreue: number | null;
  ohne_verbotene_aussage: number | null;
  ohne_verbotene_aussage_je_fall: Record<string, number | null>;
  fester_hinweis_richtig: number | null;
  erwartete_belege_genannt: number | null;
  befunde: Record<string, number>;
}

export interface Laufzeitgeraet {
  auftraege: number;
  median_ms?: number | null;
  p90_ms?: number | null;
  durchsatz_je_stunde: number | null;
}

export interface Laufkennzahlen {
  ablauf?: Ablauf;
  ergebnisse?: number;
  fehlgeschlagen?: number;
  modelle?: string[];
  kennzahlen?: Record<string, unknown>;
  laufzeit?: { je_geraet: Record<string, Laufzeitgeraet>; kosten_je_100_eur: number | null; kosten_hinweis: string };
}

export interface Laufdetail extends Laufuebersicht {
  config: Record<string, unknown>;
  hardware: Record<string, unknown>;
  code_version: string | null;
  metrics: Laufkennzahlen;
  report: string | null;
  taxon_names?: Record<string, { de: string | null; en: string | null }>;
  calibration_version?: number | null;
}

export interface Fehlerbeispiel {
  entry: string;
  item_id: string | null;
  expected: string | number | null;
  predicted: string | number | null;
  probability: number | null;
  in_set: boolean | null;
  creator: string | null;
  license: string | null;
  source: string | null;
  source_dataset: string | null;
  media_url: string | null;
  image: boolean;
}

export interface Laufoptionen {
  workflows: { workflow: Ablauf; dataset_kinds: string[] }[];
  datasets: PruefsatzVerweis[];
  configs: { name: string; version: number; label: string; reason: string; file: string }[];
  simulator_connected: boolean;
}

export interface Nachweis {
  kind: "test" | "lauf" | "dokument" | "betrieb" | "stichprobe";
  target: string;
  description: string;
  check: string | null;
  dataset_kind: string | null;
  run_id: string | null;
  document: string | null;
}

export interface Reifegrad {
  workflow: string;
  level: number;
  ceiling: number;
  next_requirement: string;
  rationale: string;
  evidence: Nachweis[];
  missing: string[];
  risks: string[];
  assessed_at: string;
  version: number;
  history: { version: number; level: number; assessed_at: string }[];
}

export interface Dokument {
  path: string;
  title: string;
  text: string;
}

/* Art der Prüfung als kurze Kennung für Abzeichen und Filter. */
export type Pruefart = "simulator" | "cpu" | "gpu" | "sprachmodell";

export function pruefart(check: string): Pruefart {
  if (check.includes("Simulator")) return "simulator";
  if (check.includes("GPU")) return "gpu";
  if (check.includes("Sprachmodell")) return "sprachmodell";
  return "cpu";
}

/* Kennzahlen, die bei Läufen desselben Ablaufs verglichen werden, mit Richtung. */
export interface Vergleichsgroesse {
  schluessel: string;
  wert: (k: Record<string, unknown>) => number | null | undefined;
  intervall?: (k: Record<string, unknown>) => Intervallwerte | undefined;
  hoeherBesser: boolean;
}

/* --- Fehleranalyse, Beobachtung und Nachtest ------------------------------------------------ */

export type Fehlerquelle = "alle" | "lauf" | "begutachtung";

export interface Fehlerfall {
  source: "lauf" | "begutachtung";
  id: string;
  run_id: string | null;
  project_id: string | null;
  photo_id: string | null;
  item_id: string | null;
  expected: string | null;
  predicted: string | null;
  probability: number | null;
  in_set: boolean | null;
  set_size: number | null;
  capture_kind: string | null;
  quality: string[];
  action: string | null;
  created_at: string | null;
  creator: string | null;
  license: string | null;
  image: string | null;
}

export interface Fehlerseite {
  cases: Fehlerfall[];
  total: number;
  pairs: { expected: string | null; predicted: string | null; count: number }[];
}

export interface Beobachtungswoche {
  week: string;
  photos: number;
  p10: number | null;
  median: number | null;
  p90: number | null;
  set_size: number | null;
  review_share: number | null;
}

export interface Beobachtung {
  project_id: string;
  weeks: Beobachtungswoche[];
  reference: { median: number; set_size: number; photos: number } | null;
  warnings: { code: "median_gesunken" | "mengen_gewachsen"; week: string; value: number; reference: number }[];
  thresholds: { median_drop: number; set_growth: number; min_photos: number; recent_weeks: number };
}

export interface Nachtest {
  run: Laufuebersicht;
  previous: Laufuebersicht | null;
  project_id: string | null;
  /** Ab Schema 0007 eine Fassung je Modell in `modelle`, ältere Nachtests nennen ein Modell. */
  state: {
    modelle?: { modell: string; revision: string | null; fassung: number | null }[];
    modell?: string | null;
    revision?: string | null;
    fassung?: number | null;
  };
  deltas: { top1: number | null; top5: number | null; ece_nachher: number | null };
}
