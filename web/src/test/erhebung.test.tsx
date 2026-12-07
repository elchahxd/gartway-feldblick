import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/*
 * Kennzahlen der Erhebungsseite. Die Karte ist ersetzt, der Server eine Attrappe für fetch.
 * Die Fotoliste liefert wie die Schnittstelle höchstens 500 Fotos je Seite.
 */

vi.mock("../karte/Karte", () => ({
  Karte: () => <div data-testid="karte" />,
  farbwert: (_name: string, rueckfall: string) => rueckfall,
}));

import { SitzungsAnbieter } from "../api/sitzung";
import { SprachAnbieter } from "../i18n";
import { eckpunkte, flaecheAus, GebietWahl } from "../karte/Gebiet";
import { Erhebung } from "../pages/Erhebung";

const KONTO = { id: "k1", email: "leitung@example.org", display_name: "Leitung", language: "de", roles: ["CONTRIBUTOR"], via: "sitzung", csrf_token: "c1" };
const PROJEKT = { id: "p1", name: "Wiesen", default_license: "CC-BY-4.0" };
const ERHEBUNG = {
  id: "e1",
  project_id: "p1",
  name: "Mahd Nord",
  description: "",
  start_date: "2026-06-01",
  end_date: "2026-06-30",
  area: null,
  method: "QUADRAT",
  sampling_design: "SYSTEMATIC",
  plot_size_m2: null,
  total_area_m2: null,
  observers: [],
  protocol: {},
  sampling_plan: {},
  status: "CLOSED",
  plots: 0,
  photos: 501,
  captured_from: "2026-06-01T09:00:00+00:00",
  captured_to: "2026-06-12T15:00:00+00:00",
  cameras: ["Kamera A", "Kamera B"],
  created_at: "2026-05-01T08:00:00+00:00",
};
const KARTE = {
  area: null,
  plot_extent: null,
  photos: { type: "FeatureCollection", features: [] },
  photos_without_location: [],
  plots: { type: "FeatureCollection", features: [] },
  crowns: { type: "FeatureCollection", features: [] },
  landcover: { source: "", classes: {} },
};

/* Die ersten 500 Fotos stammen vom 1. Juni und von Kamera A, das 501. vom 12. Juni und von Kamera B. */
function foto(nummer: number) {
  const spaet = nummer === 500;
  return {
    id: `f${nummer}`,
    file_name: `foto-${nummer}.jpg`,
    captured_at: spaet ? "2026-06-12T15:00:00+00:00" : "2026-06-01T09:00:00+00:00",
    location: null,
    license: "CC0-1.0",
    metadata: { kameramodell: spaet ? "Kamera B" : "Kamera A" },
  };
}

function fotoseite(pfad: string) {
  const adresse = new URL(pfad, "http://feldblick.test");
  const limit = Math.min(Number(adresse.searchParams.get("limit") ?? 100), 500);
  const offset = Number(adresse.searchParams.get("offset") ?? 0);
  return Array.from({ length: 501 }, (_, i) => foto(i)).slice(offset, offset + limit);
}

function antwort(daten: unknown, status = 200, kopf: Record<string, string> = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ "content-type": "application/json", ...kopf }),
    json: async () => daten,
  };
}

const fetchAttrappe = vi.fn(async (pfad: string) => {
  if (pfad === "/api/v1/interface/session") return antwort(KONTO);
  if (pfad === "/api/v1/interface/instance") return antwort({});
  if (pfad === "/api/v1/surveys/e1") return antwort(ERHEBUNG);
  if (pfad === "/api/v1/surveys/e1/map") return antwort(KARTE);
  if (pfad === "/api/v1/projects/p1") return antwort(PROJEKT);
  if (pfad.startsWith("/api/v1/projects/p1/photos?")) return antwort(fotoseite(pfad), 200, { "x-total-count": "501" });
  return antwort({ error: { code: "nicht_gefunden" } }, 404);
});

function starte() {
  const router = createMemoryRouter([{ path: "/erhebungen/:erhebungId", element: <Erhebung /> }], {
    initialEntries: ["/erhebungen/e1"],
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SprachAnbieter start="de">
        <SitzungsAnbieter>
          <RouterProvider router={router} />
        </SitzungsAnbieter>
      </SprachAnbieter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchAttrappe);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Kennzahlen der Erhebung", () => {
  it("zeigen Aufnahmezeitraum und Kameras aller Fotos, nicht nur der ersten 500", async () => {
    starte();
    const kennzahlen = await screen.findByLabelText("Kennzahlen der Erhebung");
    const wert = (titel: string) => within(kennzahlen).getByText(titel).nextElementSibling?.textContent ?? "";
    expect(wert("Fotos")).toBe("501");
    await vi.waitFor(() => expect(wert("Aufnahmezeitraum")).toMatch(/01\.06\.2026.*12\.06\.2026/));
    expect(wert("Kameras")).toBe("Kamera A, Kamera B");
  });
});

describe("Gebiet der Erhebung", () => {
  const viereck = (x: number) => ({
    type: "Feature",
    properties: {},
    geometry: { type: "Polygon", coordinates: [[[x, 51], [x + 0.01, 51], [x + 0.01, 51.01], [x, 51.01], [x, 51]]] },
  });

  it("zählt bei mehreren Polygonen die Eckpunkte aller äußeren Ringe", () => {
    const zwei = flaecheAus(JSON.stringify({ type: "FeatureCollection", features: [viereck(12), viereck(13)] }));
    expect(zwei?.type).toBe("MultiPolygon");
    render(
      <SprachAnbieter start="de">
        <GebietWahl wert={zwei} aendern={() => undefined} />
      </SprachAnbieter>,
    );
    expect(screen.getByText(/Gebiet mit/).textContent).toBe("Gebiet mit 8 Eckpunkten gesetzt.");
    const eins = flaecheAus(JSON.stringify(viereck(12)));
    expect(eins && eckpunkte(eins)).toBe(4);
  });
});

