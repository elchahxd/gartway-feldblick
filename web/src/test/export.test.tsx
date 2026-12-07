import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../karte/Karte", () => ({
  Karte: () => null,
  farbwert: (_name: string, rueckfall: string) => rueckfall,
}));

import { ExportTafel } from "../auswertung/Export";
import { SprachAnbieter } from "../i18n";

afterEach(() => vi.unstubAllGlobals());

const EXPORT = {
  id: "x1",
  status: "SUCCEEDED",
  format: "csv",
  scope: "survey",
  scope_id: "e1",
  options: {},
  created_at: "2026-12-06T10:00:00Z",
  finished_at: "2026-12-06T10:01:00Z",
  expires_at: null,
  sha256: "abcdef0123456789",
  bytes: 2048,
  // Zeilen je Datei und die Zahl der Fotos, wie der Export sie ablegt.
  counts: { "fotos.csv": 12, "bestimmungen.csv": 30, fotos: 12 },
  hints: [],
  generalized: false,
  file_name: "feldblick-erhebung-csv.zip",
  error: null,
};

describe("Exportliste", () => {
  it("nennt Dateien ohne eigenen Text mit ihrem Namen", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: true, status: 200, headers: new Headers(), json: async () => [EXPORT] })),
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <SprachAnbieter start="de">
          <ExportTafel erhebungId="e1" projektId="p1" />
        </SprachAnbieter>
      </QueryClientProvider>,
    );
    const zelle = await screen.findByText(/12, /);
    expect(zelle.textContent).toBe("fotos.csv 12, bestimmungen.csv 30, Fotos 12");
  });
});
