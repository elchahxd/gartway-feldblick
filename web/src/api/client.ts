/*
 * Zugriff auf die Schnittstelle. Die Sitzung liegt im Cookie, schreibende Anfragen tragen das
 * CSRF-Token aus der Anmeldung im Kopf x-csrf-token. Fehler kommen als ApiFehler mit Code und
 * zweisprachiger Meldung der Anwendung.
 */

export class ApiFehler extends Error {
  readonly status: number;
  readonly code: string;
  readonly meldung: { de: string; en: string } | null;
  /* Betroffene Felder oder Gründe einer abgelehnten Eingabe. */
  readonly felder: string[];
  /* Kennung der Anfrage aus dem Protokoll des Servers, für Rückfragen beim Betrieb. */
  readonly anfrage: string | null;

  constructor(
    status: number,
    code: string,
    meldung: { de: string; en: string } | null,
    felder: string[] = [],
    anfrage: string | null = null,
  ) {
    super(meldung?.de ?? code);
    this.status = status;
    this.code = code;
    this.meldung = meldung;
    this.felder = felder;
    this.anfrage = anfrage;
  }
}

let csrfToken: string | null = null;

export function setzeCsrf(token: string | null): void {
  csrfToken = token;
}

/* Für Anfragen, die nicht über fetch laufen, etwa ein Upload mit Fortschritt. */
export function aktuellesCsrf(): string | null {
  return csrfToken;
}

type Methode = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface AnfrageOptionen {
  methode?: Methode;
  body?: unknown;
  signal?: AbortSignal;
  form?: FormData;
}

async function fehlerAus(antwort: Response): Promise<ApiFehler> {
  const kennung = antwort.headers.get("x-request-id");
  try {
    const daten = (await antwort.json()) as {
      error?: { code?: string; message?: { de: string; en: string }; fields?: string[]; request_id?: string };
    };
    return new ApiFehler(
      antwort.status,
      daten.error?.code ?? `http_${antwort.status}`,
      daten.error?.message ?? null,
      daten.error?.fields ?? [],
      daten.error?.request_id ?? kennung,
    );
  } catch {
    return new ApiFehler(antwort.status, `http_${antwort.status}`, null, [], kennung);
  }
}

export async function api<T>(pfad: string, optionen: AnfrageOptionen = {}): Promise<T> {
  const methode = optionen.methode ?? "GET";
  const kopf: Record<string, string> = { accept: "application/json" };
  let body: BodyInit | undefined;
  if (optionen.form) {
    body = optionen.form;
  } else if (optionen.body !== undefined) {
    kopf["content-type"] = "application/json";
    body = JSON.stringify(optionen.body);
  }
  if (methode !== "GET" && csrfToken) kopf["x-csrf-token"] = csrfToken;
  let antwort: Response;
  try {
    antwort = await fetch(pfad, {
      method: methode,
      headers: kopf,
      body,
      credentials: "same-origin",
      signal: optionen.signal,
    });
  } catch (fehler) {
    if (fehler instanceof DOMException && fehler.name === "AbortError") throw fehler;
    throw new ApiFehler(0, "netz", null);
  }
  if (!antwort.ok) throw await fehlerAus(antwort);
  if (antwort.status === 204) return undefined as T;
  return (await antwort.json()) as T;
}
