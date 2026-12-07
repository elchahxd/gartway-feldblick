/*
 * Warteschlange der Aufnahmen im Feldmodus. Jede Aufnahme liegt mit Datei in IndexedDB, bis der
 * Server sie angenommen hat. Ihre Kennung ist zugleich der Idempotenzschlüssel des Uploads.
 * Kommt die Antwort des Servers nicht an, liefert die Wiederholung mit demselben Schlüssel die
 * gespeicherte Antwort, statt ein zweites Foto anzulegen.
 */

export interface Aufnahmeort {
  lat: number;
  lon: number;
  genauigkeit: number | null;
  /* Zeitpunkt der Ortung, ISO 8601 */
  zeit: string;
}

export type AuftragsZustand = "wartet" | "fehler";

export interface Auftrag {
  id: string;
  kontoId: string | null;
  projektId: string;
  erhebungId: string;
  erhebungName: string;
  datei: Blob;
  name: string;
  aufgenommen: string;
  ort: Aufnahmeort | null;
  /* Von Hand gewählte Probefläche, sonst ordnet der Server über den Ort zu. */
  flaecheId: string | null;
  lizenz: string;
  urheber: string;
  zustand: AuftragsZustand;
  versuche: number;
  /* Frühester nächster Versuch in Millisekunden seit 1970 */
  naechsterVersuch: number;
  meldung: { de: string; en: string } | null;
}

export interface Ergebnis {
  file_name: string;
  status: "angenommen" | "dublette" | "abgelehnt";
  photo_id: string | null;
  duplicate_of: string | null;
  code: string | null;
  message: { de: string; en: string } | null;
}

export type Bewertung = "fertig" | "wiederholen" | "anmeldung" | "fehler";

/* Was nach einer Antwort mit diesem Status und Fehlercode zu tun ist. Status 0 heißt, dass
 * keine Antwort ankam (keine Verbindung, Abbruch, Zeitüberschreitung). */
export function bewerten(status: number, code: string | null): Bewertung {
  if (status >= 200 && status < 300) return "fertig";
  if (status === 0 || status === 408 || status === 425 || status === 429 || status >= 500) return "wiederholen";
  // Dieselbe Aufnahme ist noch in Bearbeitung, etwa aus einem zweiten Fenster.
  if (status === 409 && code === "idempotenz_laeuft") return "wiederholen";
  if (status === 401) return "anmeldung";
  return "fehler";
}

export const ERSTE_WARTEZEIT_MS = 2_000;
export const LAENGSTE_WARTEZEIT_MS = 120_000;

/* Wartezeit vor dem nächsten Versuch, verdoppelt je Fehlschlag bis höchstens zwei Minuten. */
export function wartezeit(versuche: number): number {
  return Math.min(ERSTE_WARTEZEIT_MS * 2 ** Math.max(0, versuche - 1), LAENGSTE_WARTEZEIT_MS);
}

/* Aufnahmen, die jetzt an der Reihe sind, die älteste zuerst. */
export function faellig(auftraege: Auftrag[], kontoId: string, jetzt: number): Auftrag[] {
  return auftraege
    .filter((a) => a.zustand === "wartet" && a.kontoId === kontoId && a.naechsterVersuch <= jetzt)
    .sort((a, b) => a.aufgenommen.localeCompare(b.aufgenommen));
}

/* Ein Ort ist für eine Aufnahme brauchbar, wenn er höchstens zwei Minuten alt ist. */
export const ORT_GILT_MS = 120_000;

export function ortFuerAufnahme(ort: Aufnahmeort | null, jetzt: number): Aufnahmeort | null {
  if (!ort) return null;
  return jetzt - Date.parse(ort.zeit) <= ORT_GILT_MS ? ort : null;
}

export interface Antwort {
  status: number;
  code: string | null;
  meldung: { de: string; en: string } | null;
  ergebnisse: Ergebnis[];
  wiederholt: boolean;
}

/* Kein Fortschritt über diese Zeit gilt als abgerissene Verbindung. */
const STILLSTAND_MS = 45_000;

export function formular(auftrag: Auftrag): FormData {
  const form = new FormData();
  form.append("files", auftrag.datei, auftrag.name);
  form.append("survey_id", auftrag.erhebungId);
  if (auftrag.flaecheId) form.append("plot_id", auftrag.flaecheId);
  form.append("license", auftrag.lizenz);
  if (auftrag.urheber.trim()) form.append("creator", auftrag.urheber.trim());
  if (auftrag.ort) {
    form.append("lat", String(auftrag.ort.lat));
    form.append("lon", String(auftrag.ort.lon));
    if (auftrag.ort.genauigkeit !== null) form.append("location_accuracy_m", String(auftrag.ort.genauigkeit));
  }
  return form;
}

/*
 * Lädt eine Aufnahme hoch. Wirft nie, eine fehlende Antwort kommt als Status 0 zurück. Das Signal
 * bricht die Übertragung ab. Der Anteil erreicht 1, sobald die Datei vollständig übertragen ist,
 * danach entscheidet der Server.
 */
export function senden(
  auftrag: Auftrag,
  csrf: string | null,
  fortschritt: (anteil: number) => void,
  signal?: AbortSignal,
): Promise<Antwort> {
  return new Promise((fertig) => {
    const ohne: Antwort = { status: 0, code: "netz", meldung: null, ergebnisse: [], wiederholt: false };
    if (signal?.aborted) {
      fertig(ohne);
      return;
    }
    const anfrage = new XMLHttpRequest();
    let zuletzt = Date.now();
    const wache = window.setInterval(() => {
      if (Date.now() - zuletzt > STILLSTAND_MS) anfrage.abort();
    }, 5_000);
    const abbrechen = () => anfrage.abort();
    signal?.addEventListener("abort", abbrechen, { once: true });
    let beendet = false;
    const ende = (antwort: Antwort) => {
      if (beendet) return;
      beendet = true;
      window.clearInterval(wache);
      signal?.removeEventListener("abort", abbrechen);
      fertig(antwort);
    };
    const ohneAntwort = () => ende(ohne);
    anfrage.open("POST", `/api/v1/projects/${auftrag.projektId}/photos`);
    anfrage.withCredentials = true;
    anfrage.responseType = "json";
    anfrage.setRequestHeader("accept", "application/json");
    anfrage.setRequestHeader("idempotency-key", auftrag.id);
    if (csrf) anfrage.setRequestHeader("x-csrf-token", csrf);
    anfrage.upload.onprogress = (e) => {
      zuletzt = Date.now();
      if (e.lengthComputable) fortschritt(e.loaded / e.total);
    };
    anfrage.upload.onload = () => {
      zuletzt = Date.now();
      fortschritt(1);
    };
    anfrage.onprogress = () => {
      zuletzt = Date.now();
    };
    anfrage.onload = () => {
      const daten = anfrage.response as {
        results?: Ergebnis[];
        error?: { code?: string; message?: { de: string; en: string } };
      } | null;
      ende({
        status: anfrage.status,
        code: daten?.error?.code ?? null,
        meldung: daten?.error?.message ?? null,
        ergebnisse: daten?.results ?? [],
        wiederholt: anfrage.getResponseHeader("idempotent-replayed") === "true",
      });
    };
    anfrage.onerror = ohneAntwort;
    anfrage.onabort = ohneAntwort;
    anfrage.ontimeout = ohneAntwort;
    anfrage.send(formular(auftrag));
  });
}
