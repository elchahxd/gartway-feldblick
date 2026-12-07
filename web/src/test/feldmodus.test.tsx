import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/*
 * Warteschlange des Feldmodus mit Seite, Router und Sitzung. Die Ablage im Gerät ist eine Map,
 * der Server eine Attrappe für fetch und XMLHttpRequest. Uploads beantwortet der Test von Hand.
 */

const ablage = vi.hoisted(() => ({ auftraege: new Map<string, Record<string, unknown>>(), vorrat: new Map<string, unknown>() }));
vi.mock("../feld/speicher", () => ({
  alleLesen: async () => [...ablage.auftraege.values()].map((a) => ({ ...a })),
  lesen: async (id: string) => {
    const a = ablage.auftraege.get(id);
    return a ? { ...a } : undefined;
  },
  ablegen: async (a: Record<string, unknown>) => {
    ablage.auftraege.set(a.id as string, { ...a });
  },
  nachtragen: async (a: Record<string, unknown>) => {
    if (!ablage.auftraege.has(a.id as string)) return false;
    ablage.auftraege.set(a.id as string, { ...a });
    return true;
  },
  entfernen: async (id: string) => {
    ablage.auftraege.delete(id);
  },
  entfernenWenn: async (id: string, bedingung: (a: Record<string, unknown>) => boolean) => {
    const a = ablage.auftraege.get(id);
    if (!a || !bedingung({ ...a })) return false;
    ablage.auftraege.delete(id);
    return true;
  },
  vorratLesen: async (k: string) => ablage.vorrat.get(k),
  vorratAblegen: async (k: string, w: unknown) => {
    ablage.vorrat.set(k, w);
  },
}));

import { ApiFehler } from "../api/client";
import { SitzungsAnbieter, useSitzung } from "../api/sitzung";
import { letztesKonto } from "../feld/konto";
import { useWarteschlange } from "../feld/useWarteschlange";
import { SprachAnbieter } from "../i18n";
import { FeldErhebung, FeldStart, FeldZugang } from "../pages/Feld";

/* --- Server-Attrappe ------------------------------------------------------------------------- */

class FakeXhr {
  static alle: FakeXhr[] = [];
  upload: { onprogress: ((e: unknown) => void) | null; onload: (() => void) | null } = { onprogress: null, onload: null };
  onprogress: (() => void) | null = null;
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  withCredentials = false;
  responseType = "";
  status = 0;
  response: unknown = null;
  kopf: Record<string, string> = {};
  url = "";
  offen = true;
  abgebrochen = false;
  open(_methode: string, url: string) {
    this.url = url;
  }
  setRequestHeader(k: string, v: string) {
    this.kopf[k.toLowerCase()] = v;
  }
  getResponseHeader() {
    return null;
  }
  send() {
    FakeXhr.alle.push(this);
  }
  abort() {
    if (!this.offen) return;
    this.offen = false;
    this.abgebrochen = true;
    this.onabort?.();
  }
  /* Übertragung bis zum Anteil, bei 1 vollständig */
  uebertragen(anteil: number) {
    this.upload.onprogress?.({ lengthComputable: true, loaded: anteil * 100, total: 100 });
    if (anteil >= 1) this.upload.onload?.();
  }
  antworten(status: number, daten: unknown) {
    if (!this.offen) return;
    this.status = status;
    this.response = daten;
    this.offen = false;
    this.onload?.();
  }
  get schluessel() {
    return this.kopf["idempotency-key"];
  }
}

const KONTEN: Record<string, Record<string, unknown>> = {
  k1: { id: "k1", email: "feld@example.org", display_name: "Feld", language: "de", roles: ["CONTRIBUTOR"], via: "sitzung", csrf_token: "c1" },
  k2: { id: "k2", email: "zweit@example.org", display_name: "Zweit", language: "de", roles: ["CONTRIBUTOR"], via: "sitzung", csrf_token: "c2" },
};
const PROJEKT = { id: "p1", name: "Wiesen", default_license: "CC-BY-4.0" };
const ERHEBUNG: Record<string, unknown> = {
  e1: { id: "e1", project_id: "p1", name: "Mahd Nord", status: "RUNNING", plots: 1, photos: 0 },
  e2: { id: "e2", project_id: "p1", name: "Mahd Süd", status: "RUNNING", plots: 1, photos: 0 },
};
function flaechen(id: string, code: string, x: number) {
  return {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        id,
        geometry: {
          type: "Polygon",
          coordinates: [[[x, 51], [x + 0.001, 51], [x + 0.001, 51.001], [x, 51.001], [x, 51]]],
        },
        properties: { code, area_m2: 100, origin: "PLAN", photos: 0 },
      },
    ],
  };
}
const FLAECHEN: Record<string, unknown> = { e1: flaechen("pl-a", "A1", 12), e2: flaechen("pl-b", "B1", 13) };

const server: { erreichbar: boolean; konto: string | null; sitzungsabfragen: number } = { erreichbar: true, konto: "k1", sitzungsabfragen: 0 };
function antwort(daten: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ "content-type": "application/json" }),
    json: async () => daten,
  };
}
const fetchAttrappe = vi.fn(async (pfad: string) => {
  if (!server.erreichbar) throw new TypeError("Failed to fetch");
  if (pfad === "/api/v1/interface/session") {
    server.sitzungsabfragen += 1;
    return antwort(server.konto ? KONTEN[server.konto] : null);
  }
  if (pfad === "/api/v1/auth/logout") return antwort(null);
  if (pfad === "/api/v1/auth/login") {
    server.konto = "k2";
    return antwort(KONTEN.k2);
  }
  const erhebung = /^\/api\/v1\/surveys\/(e\d)$/.exec(pfad);
  if (erhebung) return antwort(ERHEBUNG[erhebung[1] as string]);
  const plots = /^\/api\/v1\/surveys\/(e\d)\/plots$/.exec(pfad);
  if (plots) return antwort(FLAECHEN[plots[1] as string]);
  if (pfad === "/api/v1/projects/p1") return antwort(PROJEKT);
  if (pfad === "/api/v1/projects") return antwort([PROJEKT]);
  if (pfad === "/api/v1/projects/p1/surveys") return antwort([ERHEBUNG.e1, ERHEBUNG.e2]);
  if (pfad.startsWith("/api/v1/photos/")) return antwort({ plot_id: "pl-a" });
  return antwort({ error: { code: "nicht_gefunden" } }, 404);
});

function auftrag(id: string, erhebungId: string, name: string, aufgenommen: string, kontoId = "k1") {
  return {
    id,
    kontoId,
    projektId: "p1",
    erhebungId,
    erhebungName: String((ERHEBUNG[erhebungId] as { name: string }).name),
    datei: new Blob(["x"], { type: "image/jpeg" }),
    name,
    aufgenommen,
    ort: null,
    flaecheId: null,
    lizenz: "CC-BY-4.0",
    urheber: "Feld",
    zustand: "wartet" as const,
    versuche: 0,
    naechsterVersuch: 0,
    meldung: null,
  };
}

function angenommen(name: string, fotoId: string) {
  return { results: [{ file_name: name, status: "angenommen", photo_id: fotoId, duplicate_of: null, code: null, message: null }] };
}

/* Wie in App.tsx: eine 401 einer Abfrage beendet die Sitzung in der Oberfläche. */
function neuerClient(): QueryClient {
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({
      onError: (fehler) => {
        if (fehler instanceof ApiFehler && fehler.status === 401) client.setQueryData(["konto"], null);
      },
    }),
    defaultOptions: {
      queries: {
        retry: (anzahl, fehler) => !(fehler instanceof ApiFehler && fehler.status >= 400 && fehler.status < 500) && anzahl < 2,
        refetchOnWindowFocus: false,
      },
    },
  });
  return client;
}

function Abmelden() {
  const { abmelden } = useSitzung();
  return (
    <button type="button" onClick={() => void abmelden()}>
      Abmelden
    </button>
  );
}

function AnderesKontoAnmelden() {
  const { anmelden } = useSitzung();
  return (
    <button type="button" onClick={() => void anmelden("zwei@example.org", "geheim")}>
      Anmelden
    </button>
  );
}

function starte(pfad: string) {
  const router = createMemoryRouter(
    [
      { path: "/anmelden", element: <p>Anmeldeseite</p> },
      { path: "/abmelden", element: <Abmelden /> },
      { path: "/konto-wechseln", element: <AnderesKontoAnmelden /> },
      { path: "/feld", element: <FeldZugang><FeldStart /></FeldZugang> },
      { path: "/feld/:erhebungId", element: <FeldZugang><FeldErhebung /></FeldZugang> },
    ],
    { initialEntries: [pfad] },
  );
  const ergebnis = render(
    <QueryClientProvider client={neuerClient()}>
      <SprachAnbieter start="de">
        <SitzungsAnbieter>
          <RouterProvider router={router} />
        </SitzungsAnbieter>
      </SprachAnbieter>
    </QueryClientProvider>,
  );
  return { ...ergebnis, router };
}

const warte = (ms: number) => act(() => new Promise((r) => setTimeout(r, ms)));

function merken(konto: string) {
  window.localStorage.setItem("feldblick.feld.konto", JSON.stringify({ id: konto, name: String(KONTEN[konto]?.display_name) }));
}

async function verwerfen(bereich: ReturnType<typeof within> | typeof screen, name: string) {
  const zeile = (await bereich.findByText(name)).closest("li") as HTMLElement;
  fireEvent.click(within(zeile).getByRole("button", { name: "Verwerfen" }));
  fireEvent.click(within(zeile).getByRole("button", { name: "Wirklich verwerfen" }));
}

beforeEach(() => {
  ablage.auftraege.clear();
  ablage.vorrat.clear();
  FakeXhr.alle = [];
  server.erreichbar = true;
  server.konto = "k1";
  server.sitzungsabfragen = 0;
  vi.stubGlobal("fetch", fetchAttrappe);
  vi.stubGlobal("XMLHttpRequest", FakeXhr);
  URL.createObjectURL = () => "blob:vorschau";
  URL.revokeObjectURL = () => undefined;
  merken("k1");
});
afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("Warteschlange des Feldmodus", () => {
  it("lädt nach gescheiterter Sitzungsabfrage selbst wieder hoch, ohne online-Ereignis", async () => {
    server.erreichbar = false;
    ablage.vorrat.set("erhebung:e1", { erhebung: ERHEBUNG.e1, projekt: PROJEKT, flaechen: FLAECHEN.e1, stand: "2026-12-06T08:00:00.000Z" });
    ablage.auftraege.set("x1", auftrag("x1", "e1", "nord.jpg", "2026-12-06T09:00:00.000Z"));
    starte("/feld/e1");
    await screen.findByRole("heading", { name: "Mahd Nord" }, { timeout: 8000 });
    await warte(300);
    expect(FakeXhr.alle).toHaveLength(0);
    server.erreichbar = true;
    // Der nächste Versuch kommt nach der Wartezeit von zwei Sekunden.
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(1), { timeout: 5000 });
    expect(FakeXhr.alle[0]?.schluessel).toBe("x1");
  }, 30000);

  it("„Jetzt senden“ wirkt sofort, auch wenn die Sitzungsabfrage vorher scheiterte", async () => {
    server.erreichbar = false;
    ablage.vorrat.set("erhebung:e1", { erhebung: ERHEBUNG.e1, projekt: PROJEKT, flaechen: FLAECHEN.e1, stand: "2026-12-06T08:00:00.000Z" });
    ablage.auftraege.set("x1", auftrag("x1", "e1", "nord.jpg", "2026-12-06T09:00:00.000Z"));
    starte("/feld/e1");
    await screen.findByRole("heading", { name: "Mahd Nord" }, { timeout: 8000 });
    await warte(300);
    server.erreichbar = true;
    fireEvent.click(screen.getByRole("button", { name: "Jetzt senden" }));
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(1), { timeout: 1000 });
  }, 30000);

  it("„In dieser Sitzung hochgeladen“ zeigt nur Fotos der gewählten Erhebung", async () => {
    ablage.auftraege.set("x1", auftrag("x1", "e1", "nord.jpg", "2026-12-06T09:00:00.000Z"));
    const { router } = starte("/feld/e2");
    await screen.findByRole("heading", { name: "Mahd Süd" }, { timeout: 8000 });
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(1), { timeout: 5000 });
    act(() => FakeXhr.alle[0]?.antworten(201, angenommen("nord.jpg", "f1")));
    await waitFor(() => expect(ablage.auftraege.size).toBe(0));
    await warte(300);
    expect(screen.queryByText("In dieser Sitzung hochgeladen")).toBeNull();
    expect(screen.queryByText("nord.jpg")).toBeNull();
    await act(() => router.navigate("/feld/e1"));
    await screen.findByRole("heading", { name: "Mahd Nord" });
    const titel = await screen.findByText("In dieser Sitzung hochgeladen");
    await waitFor(() => expect(titel.nextElementSibling?.textContent).toContain("Probefläche A1"));
    expect(titel.nextElementSibling?.textContent).toContain("nord.jpg");
  }, 30000);

  it("bricht beim Verlassen die Übertragung ab und lädt eine danach verworfene Aufnahme nie hoch", async () => {
    ablage.auftraege.set("x1", auftrag("x1", "e1", "person.jpg", "2026-12-06T09:00:00.000Z"));
    starte("/feld/e1");
    await screen.findByRole("heading", { name: "Mahd Nord" }, { timeout: 8000 });
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(1), { timeout: 5000 });
    fireEvent.click(screen.getByRole("link", { name: "Zur Auswahl der Erhebung" }));
    await screen.findByRole("heading", { name: "Erhebung wählen" });
    expect(FakeXhr.alle[0]?.abgebrochen).toBe(true);
    act(() => FakeXhr.alle[0]?.antworten(503, { error: { code: "ueberlastet" } }));
    await warte(100);
    expect(ablage.auftraege.get("x1")?.versuche).toBe(0);
    // Zurück in die Erhebung: die Aufnahme geht wieder hoch und wird währenddessen verworfen.
    fireEvent.click(await screen.findByRole("link", { name: /Mahd Nord/ }));
    await screen.findByRole("heading", { name: "Mahd Nord" });
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(2), { timeout: 5000 });
    await verwerfen(screen, "person.jpg");
    await waitFor(() => expect(ablage.auftraege.has("x1")).toBe(false));
    expect(FakeXhr.alle[1]?.abgebrochen).toBe(true);
    await warte(3500);
    expect(FakeXhr.alle).toHaveLength(2);
    expect(FakeXhr.alle.every((x) => x.abgebrochen)).toBe(true);
    expect(ablage.auftraege.has("x1")).toBe(false);
    expect(screen.queryByText("person.jpg")).toBeNull();
  }, 30000);

  it("wiederholt nach 401 und wieder gültiger Sitzung selbst", async () => {
    ablage.auftraege.set("x1", auftrag("x1", "e1", "eins.jpg", "2026-12-06T09:00:00.000Z"));
    ablage.auftraege.set("x2", auftrag("x2", "e1", "zwei.jpg", "2026-12-06T09:01:00.000Z"));
    starte("/feld/e1");
    await screen.findByRole("heading", { name: "Mahd Nord" }, { timeout: 8000 });
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(1), { timeout: 5000 });
    act(() => FakeXhr.alle[0]?.antworten(401, { error: { code: "anmeldung" } }));
    await screen.findByText("Anmeldung nötig");
    // Die Sitzung gilt wieder, etwa nach einer Anmeldung in einem anderen Fenster.
    fireEvent.click(screen.getByRole("button", { name: "Jetzt senden" }));
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(2), { timeout: 5000 });
    await waitFor(() => expect(screen.queryByText("Anmeldung nötig")).toBeNull());
    act(() => FakeXhr.alle[1]?.antworten(503, { error: { code: "ueberlastet" } }));
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(3), { timeout: 5000 });
    expect(FakeXhr.alle[2]?.schluessel).toBe("x2");
    act(() => FakeXhr.alle[2]?.antworten(201, angenommen("zwei.jpg", "f2")));
    // Nach der Wartezeit von zwei Sekunden folgt die Wiederholung ohne weiteres Zutun.
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(4), { timeout: 5000 });
    expect(FakeXhr.alle[3]?.schluessel).toBe("x1");
  }, 30000);

  it("sendet nach 401 wieder, sobald die Seite mit gültiger Sitzung sichtbar wird", async () => {
    ablage.auftraege.set("x1", auftrag("x1", "e1", "eins.jpg", "2026-12-06T09:00:00.000Z"));
    starte("/feld/e1");
    await screen.findByRole("heading", { name: "Mahd Nord" }, { timeout: 8000 });
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(1), { timeout: 5000 });
    act(() => FakeXhr.alle[0]?.antworten(401, { error: { code: "anmeldung" } }));
    await screen.findByText("Anmeldung nötig");
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(2), { timeout: 5000 });
    await waitFor(() => expect(screen.queryByText("Anmeldung nötig")).toBeNull());
  }, 30000);

  it("Verwerfen in einem Fenster hält das zweite Fenster vom Upload ab", async () => {
    const spaeter = Date.now() + 3000;
    ablage.auftraege.set("x1", { ...auftrag("x1", "e1", "person.jpg", "2026-12-06T09:00:00.000Z"), versuche: 3, naechsterVersuch: spaeter });
    const fensterA = starte("/feld/e1");
    const fensterB = starte("/feld/e1");
    const a = within(fensterA.container);
    const b = within(fensterB.container);
    await a.findByText("person.jpg", undefined, { timeout: 8000 });
    await b.findByText("person.jpg", undefined, { timeout: 8000 });
    await verwerfen(a, "person.jpg");
    await waitFor(() => expect(ablage.auftraege.has("x1")).toBe(false));
    await waitFor(() => expect(b.queryByText("person.jpg")).toBeNull());
    await warte(3500);
    expect(FakeXhr.alle).toHaveLength(0);
    expect(ablage.auftraege.has("x1")).toBe(false);
  }, 30000);

  it("Verwerfen in einem Fenster bricht die laufende Übertragung im anderen ab", async () => {
    ablage.auftraege.set("x1", auftrag("x1", "e1", "person.jpg", "2026-12-06T09:00:00.000Z"));
    const fensterA = starte("/feld/e1");
    const fensterB = starte("/feld/e1");
    const a = within(fensterA.container);
    const b = within(fensterB.container);
    await a.findByText("person.jpg", undefined, { timeout: 8000 });
    await b.findByText("person.jpg", undefined, { timeout: 8000 });
    await waitFor(() => expect(FakeXhr.alle.length).toBeGreaterThan(0), { timeout: 5000 });
    act(() => FakeXhr.alle.forEach((x) => x.uebertragen(0.4)));
    await waitFor(() => expect(a.getByText("wird hochgeladen, 40 %")).toBeTruthy());
    await verwerfen(a, "person.jpg");
    await waitFor(() => expect(FakeXhr.alle.every((x) => x.abgebrochen)).toBe(true));
    await waitFor(() => expect(b.queryByText("person.jpg")).toBeNull());
    const zahl = FakeXhr.alle.length;
    await warte(3000);
    expect(FakeXhr.alle).toHaveLength(zahl);
    expect(ablage.auftraege.has("x1")).toBe(false);
  }, 30000);

  it("Verwerfen während der Übertragung bricht sie ab, nach vollständiger Übertragung entscheidet der Server", async () => {
    ablage.auftraege.set("x1", auftrag("x1", "e1", "person.jpg", "2026-12-06T09:00:00.000Z"));
    ablage.auftraege.set("x2", auftrag("x2", "e1", "wiese.jpg", "2026-12-06T09:01:00.000Z"));
    starte("/feld/e1");
    await screen.findByRole("heading", { name: "Mahd Nord" }, { timeout: 8000 });
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(1), { timeout: 5000 });
    act(() => FakeXhr.alle[0]?.uebertragen(0.4));
    await screen.findByText("wird hochgeladen, 40 %");
    await verwerfen(screen, "person.jpg");
    await waitFor(() => expect(ablage.auftraege.has("x1")).toBe(false));
    expect(FakeXhr.alle[0]?.abgebrochen).toBe(true);
    // Die nächste Aufnahme ist vollständig übertragen: Verwerfen steht bis zur Antwort nicht bereit.
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(2), { timeout: 5000 });
    expect(FakeXhr.alle[1]?.schluessel).toBe("x2");
    act(() => FakeXhr.alle[1]?.uebertragen(1));
    const zeile = (await screen.findByText("wiese.jpg")).closest("li") as HTMLElement;
    await within(zeile).findByText("übertragen, wird verarbeitet");
    expect(within(zeile).queryByRole("button", { name: "Verwerfen" })).toBeNull();
    act(() => FakeXhr.alle[1]?.antworten(201, angenommen("wiese.jpg", "f2")));
    await waitFor(() => expect(ablage.auftraege.size).toBe(0));
    await warte(500);
    expect(FakeXhr.alle).toHaveLength(2);
  }, 30000);

  it("zeigt und sendet nach einem Kontowechsel nur die Aufnahmen des angemeldeten Kontos", async () => {
    ablage.auftraege.set("x1", auftrag("x1", "e1", "eins.jpg", "2026-12-06T09:00:00.000Z", "k1"));
    ablage.auftraege.set("y1", auftrag("y1", "e1", "zwei.jpg", "2026-12-06T09:01:00.000Z", "k2"));
    ablage.auftraege.set("y2", auftrag("y2", "e2", "drei.jpg", "2026-12-06T09:02:00.000Z", "k1"));
    server.konto = "k2";
    merken("k2");
    const zweites = starte("/feld/e1");
    await screen.findByRole("heading", { name: "Mahd Nord" }, { timeout: 8000 });
    await screen.findByText("zwei.jpg");
    expect(screen.queryByText("eins.jpg")).toBeNull();
    // Aufnahmen des ersten Kontos in anderen Erhebungen zählen auch nicht mit.
    expect(screen.queryByText(/in anderen Erhebungen/)).toBeNull();
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(1), { timeout: 5000 });
    expect(FakeXhr.alle[0]?.schluessel).toBe("y1");
    act(() => FakeXhr.alle[0]?.antworten(201, angenommen("zwei.jpg", "f1")));
    await waitFor(() => expect(ablage.auftraege.has("y1")).toBe(false));
    await warte(500);
    expect(FakeXhr.alle).toHaveLength(1);
    expect(ablage.auftraege.has("x1")).toBe(true);
    zweites.unmount();

    // Zurück beim ersten Konto ist seine Aufnahme wieder da und geht hoch.
    server.konto = "k1";
    merken("k1");
    starte("/feld/e1");
    await screen.findByText("eins.jpg", undefined, { timeout: 8000 });
    await waitFor(() => expect(FakeXhr.alle).toHaveLength(2), { timeout: 5000 });
    expect(FakeXhr.alle[1]?.schluessel).toBe("x1");
  }, 30000);

  it("ein anderes Konto kann fremde Aufnahmen weder verwerfen noch erneut senden", async () => {
    ablage.auftraege.set("x1", { ...auftrag("x1", "e1", "eins.jpg", "2026-12-06T09:00:00.000Z", "k1"), zustand: "fehler" });
    server.konto = "k2";
    const { result } = renderHook(() => useWarteschlange("k2", () => undefined));
    await waitFor(() => expect(result.current.bereit).toBe(true));
    expect(result.current.auftraege).toEqual([]);
    await act(() => result.current.verwerfen("x1"));
    await act(() => result.current.erneut("x1"));
    await warte(300);
    expect(ablage.auftraege.get("x1")).toMatchObject({ kontoId: "k1", zustand: "fehler" });
    expect(FakeXhr.alle).toHaveLength(0);
    await expect(result.current.hinzufuegen(auftrag("z1", "e1", "fremd.jpg", "2026-12-06T09:00:00.000Z", "k1"))).rejects.toThrow();
    expect(ablage.auftraege.has("z1")).toBe(false);
  }, 30000);

  it("nach der Anmeldung eines anderen Kontos zeigt der Feldmodus ohne Verbindung nur dessen Aufnahmen", async () => {
    ablage.auftraege.set("x1", auftrag("x1", "e1", "eins.jpg", "2026-12-06T09:00:00.000Z", "k1"));
    ablage.vorrat.set("erhebung:e1", { erhebung: ERHEBUNG.e1, projekt: PROJEKT, flaechen: FLAECHEN.e1, stand: "2026-12-06T08:00:00.000Z" });
    server.konto = null;
    const sitzung = starte("/konto-wechseln");
    fireEvent.click(await screen.findByRole("button", { name: "Anmelden" }));
    await waitFor(() => expect(server.konto).toBe("k2"));
    await warte(100);
    sitzung.unmount();
    server.erreichbar = false;
    starte("/feld/e1");
    await screen.findByRole("heading", { name: "Mahd Nord" }, { timeout: 8000 });
    await warte(500);
    expect(screen.queryByText("eins.jpg")).toBeNull();
    expect(screen.queryByRole("button", { name: "Verwerfen" })).toBeNull();
    expect(ablage.auftraege.get("x1")).toMatchObject({ kontoId: "k1" });
  }, 30000);

  it("nach dem Abmelden zeigt der Feldmodus ohne Verbindung keine Aufnahmen und nimmt nichts auf", async () => {
    ablage.auftraege.set("x1", auftrag("x1", "e1", "eins.jpg", "2026-12-06T09:00:00.000Z", "k1"));
    ablage.vorrat.set("erhebung:e1", { erhebung: ERHEBUNG.e1, projekt: PROJEKT, flaechen: FLAECHEN.e1, stand: "2026-12-06T08:00:00.000Z" });
    const sitzung = starte("/abmelden");
    fireEvent.click(await screen.findByRole("button", { name: "Abmelden" }));
    await waitFor(() => expect(letztesKonto().id).toBeNull());
    sitzung.unmount();
    server.erreichbar = false;
    starte("/feld/e1");
    await screen.findByRole("heading", { name: "Mahd Nord" }, { timeout: 8000 });
    await screen.findByText("Aufnahmen gehören zu einem Konto. Zum Aufnehmen einmal mit Verbindung anmelden.");
    expect(screen.queryByText("eins.jpg")).toBeNull();
    expect(document.querySelector<HTMLInputElement>(".feldmodus-ausloeser-leiste input[type=file]")?.disabled).toBe(true);
    expect(ablage.auftraege.has("x1")).toBe(true);
  }, 30000);
});
