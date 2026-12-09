/* Antworten der Schnittstelle für Betrieb und Verwaltung. */

import type { Betriebsart } from "../shell/AnalyseAnzeige";

export interface GpuSitzung {
  id: string;
  provider: string;
  instance: string;
  state: "STARTING" | "READY" | "STOPPING" | "STOPPED" | "FAILED";
  reason: string;
  requested_at: string;
  ready_at: string | null;
  cold_start_seconds: number | null;
  stopped_at: string | null;
  stop_reason: string | null;
  last_heartbeat_at: string | null;
  last_job_at: string | null;
  price_eur_hour: number;
  cost_eur: number;
  cost_estimated: boolean;
}

export interface Budget {
  limit_eur: number;
  spent_eur: number;
  remaining_eur: number;
  price_eur_hour: number;
  level: "ok" | "warnung" | "ueberschritten";
}

export interface GpuZustand {
  provider: string;
  controlled: boolean;
  mode: Betriebsart;
  idle_minutes: number;
  max_session_minutes: number;
  heartbeat_timeout_minutes: number;
  budget: Budget;
  budget_override: boolean;
  budget_default_eur: number;
  active: GpuSitzung | null;
  cold_start_median_seconds: number | null;
  queue: Record<string, number>;
  workers: { id: string; queues: string[]; device: string | null; code_version: string | null; last_seen_at: string }[];
  hint: Record<string, string> | null;
  sessions: GpuSitzung[];
}

export interface GpuKosten {
  months: { month: string; cost_eur: number; sessions: number; hours: number }[];
  projects: { project_id: string | null; name: string | null; cost_eur: number; gpu_seconds: number; jobs: number }[];
  jobs: { id: string; kind: string; project_name: string | null; cost_eur: number; gpu_seconds: number; finished_at: string | null; provisional: boolean }[];
  history: GpuSitzung[];
  month_start: string;
  now: string;
  /** Kosten der laufenden Sitzung sind vorläufig nach bisheriger GPU-Zeit verteilt. */
  provisional: boolean;
}

export type AuftragsStatus = "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED" | "CANCELLED";

export interface Auftrag {
  id: string;
  queue: string;
  kind: string;
  status: AuftragsStatus;
  attempts: number;
  max_attempts: number;
  priority: number;
  progress: number | null;
  project_id: string | null;
  project_name: string | null;
  photo_id: string | null;
  worker_id: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error_class: string | null;
  error_message: string | null;
  gpu_seconds: number;
  cost_eur: number;
}

export interface WorkerEintrag {
  id: string;
  queues: string[];
  capabilities: Record<string, unknown>;
  device: string | null;
  code_version: string | null;
  first_seen_at: string;
  last_seen_at: string;
  online: boolean;
}

export interface Warteschlangen {
  counts: { queue: string; status: AuftragsStatus; count: number }[];
  recent_days: number;
  jobs: Auftrag[];
  total: number;
  workers: WorkerEintrag[];
  now: string;
}

export interface GesperrtesModell {
  name: string;
  task: string;
  source: string;
  revision: string;
  license: string;
  access: string;
  files: number;
  bytes: number;
  standard_use: "cpu" | "gpu" | null;
}

export interface Registereintrag {
  id: string;
  task: string;
  name: string;
  source: string;
  revision: string;
  license: string;
  config_version: number;
  active: boolean;
  reason: string;
  created_at: string;
  temperature: number | null;
  conformal_scores: number;
  dataset: Record<string, unknown>;
  prior_weight: number | null;
  platt: Record<string, number> | null;
}

export interface Nachtest {
  task: string;
  dataset: string;
  workflow: string;
  command: string;
}

export interface Schwellen {
  max_set_size: number;
  min_probability: number;
  rank_probability: number;
  random_sample_rate: number;
  conformal_level: number;
  four_eyes: boolean;
}

export interface Modelluebersicht {
  models: GesperrtesModell[];
  registry: Registereintrag[];
  review: Schwellen;
  retest: Nachtest[];
}

export interface Probe {
  at: string;
  ok: boolean;
  latency_ms: number | null;
  status_code: number | null;
  host: string;
}

export interface DienstZustand {
  name: string;
  purpose: { de: string; en: string };
  sends: { de: string; en: string };
  license: string;
  configured: boolean;
  switched_off: boolean;
  enabled: boolean;
  offline_mode: boolean;
  hosts: { host: string; concurrent: number; interval_seconds: number }[];
  cache_entries: number;
  last_retrieved_at: string | null;
  probe: Probe | null;
}

export interface Dienstliste {
  offline: boolean;
  offline_from_environment: boolean;
  services: DienstZustand[];
}

export interface Systemzustand {
  version: string;
  commit: string | null;
  python: string;
  uptime_seconds: number;
  now: string;
  database: {
    reachable: boolean;
    server_version: string | null;
    size_bytes: number | null;
    revision: string | null;
    connections: number | null;
    latency_ms: number | null;
  };
  disk: { path: string; total_bytes: number; free_bytes: number; used_share: number; warning: boolean } | null;
  workers_online: number;
  jobs_open: number;
  jobs_failed_day: number;
}

export interface Instanzeinstellungen {
  instance_name: string;
  logo_svg: string | null;
  accent_color: string;
  banner_text: string | null;
  banner_text_en: string | null;
  retention: { photos_days: number; logs_days: number; sessions_days: number; external_cache_days: number; exports_days: number };
  review: Schwellen;
  summary: { unsupported: "entfernen" | "markieren"; min_evidence: number; token_budget: number };
  query_grid_degrees: number;
  prior_radius_km: number;
  prior_years: number;
  default_photo_license: "CC0-1.0" | "CC-BY-4.0" | "CC-BY-SA-4.0" | "intern";
  sensitive_grid_degrees: number;
  services_off: string[];
  offline: boolean;
  gpu_budget_eur_month: number | null;
}

export interface Konto {
  id: string;
  email: string;
  display_name: string;
  role: "CONTRIBUTOR" | "REVIEWER" | "MANAGER" | "ADMIN" | null;
  active: boolean;
  language: "de" | "en";
  created_at: string;
  last_login_at: string | null;
  api_keys: number;
  sessions: number;
}

export interface Schluesselzeile {
  id: string;
  name: string;
  prefix: string;
  account_email: string;
  scopes: string[];
  project_ids: string[];
  per_minute: number;
  expires_at: string | null;
  revoked_at: string | null;
  last_used_at: string | null;
  created_at: string;
}

export interface Protokolleintrag {
  id: number;
  at: string;
  actor: string;
  actor_name: string | null;
  action: string;
  object_type: string;
  object_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  request_id: string | null;
}

export interface Protokollseite {
  events: Protokolleintrag[];
  next_before: number | null;
  actions: string[];
  object_types: string[];
}

export function bytesText(bytes: number, zahl: (w: number, s?: number) => string): string {
  if (bytes < 1024) return `${zahl(bytes)} B`;
  const einheiten = ["KB", "MB", "GB", "TB"];
  let wert = bytes / 1024;
  let stufe = 0;
  while (wert >= 1024 && stufe < einheiten.length - 1) {
    wert /= 1024;
    stufe += 1;
  }
  return `${zahl(wert, wert < 10 ? 1 : 0)} ${einheiten[stufe]}`;
}

export function dauerText(sekunden: number, t: (s: "betrieb.dauerS" | "betrieb.dauerM" | "betrieb.dauerH", w: Record<string, string | number>) => string, zahl: (w: number, s?: number) => string): string {
  if (sekunden < 10) return t("betrieb.dauerS", { wert: zahl(sekunden, 1) });
  if (sekunden < 90) return t("betrieb.dauerS", { wert: zahl(sekunden) });
  if (sekunden < 5400) return t("betrieb.dauerM", { wert: zahl(sekunden / 60) });
  return t("betrieb.dauerH", { wert: zahl(sekunden / 3600, 1) });
}

/** Betrag in Euro. Beträge unter einem halben Cent erscheinen nicht als „0,00 €“, das läse sich wie kostenlos. */
export const euro = (wert: number, sprache: "de" | "en") => {
  const format = new Intl.NumberFormat(sprache === "de" ? "de-DE" : "en-GB", { style: "currency", currency: "EUR", minimumFractionDigits: 2 });
  if (wert > 0 && wert < 0.005) return sprache === "de" ? `unter ${format.format(0.01)}` : `under ${format.format(0.01)}`;
  return format.format(wert);
};

export interface Stoerung {
  key: string;
  code: string;
  active: boolean;
  severity: "warnung" | "kritisch";
  text_de: string;
  text_en: string;
  first_at: string;
  last_seen_at: string;
  notified_at: string | null;
  resolved_at: string | null;
}

export interface Stoerungen {
  alerts: Stoerung[];
  email: boolean;
  webhook: boolean;
}
