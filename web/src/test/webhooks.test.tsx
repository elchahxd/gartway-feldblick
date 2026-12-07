import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WebhooksBereich, zustellungsGrund, zustellungsZustand } from "../entwickler/Webhooks";
import { SprachAnbieter, type Schluessel } from "../i18n";
import { de } from "../i18n/de";
import { en } from "../i18n/en";

afterEach(() => vi.unstubAllGlobals());

const WEBHOOK = {
  id: "w1",
  project_id: "p1",
  url: "https://empfaenger.example.org/feldblick",
  events: ["export.fertig"],
  active: true,
  created_at: "2026-12-06T10:00:00Z",
};

function zustellung(id: string, error: string | null, delivered_at: string | null = null) {
  return { id, event: "export.fertig", attempts: 0, status_code: null, error, duration_ms: null, delivered_at, created_at: "2026-12-07T09:00:00Z" };
}

describe("Zustellungen von Webhooks", () => {
  it("zeigt eine Zustellung bei abgeschaltetem Dienst als wartend mit Grund, nicht als Fehler", async () => {
    const antworten: Record<string, unknown> = {
      "/api/v1/projects": [{ id: "p1", name: "Wiesen" }],
      "/api/v1/projects/p1/webhooks": [WEBHOOK],
      "/api/v1/webhooks/w1/deliveries?limit=20": [
        zustellung("z1", "dienst_abgeschaltet"),
        zustellung("z2", "verworfen_dienst_abgeschaltet"),
      ],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (pfad: string) => ({ ok: true, status: 200, headers: new Headers({ "content-type": "application/json" }), json: async () => antworten[pfad] ?? [] })),
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <SprachAnbieter start="de">
          <WebhooksBereich />
        </SprachAnbieter>
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Zustellungen zeigen" }));
    const tabelle = await screen.findByRole("table");
    const zeilen = within(tabelle).getAllByRole("row").slice(1);
    expect(zeilen).toHaveLength(2);
    const wartend = zeilen.find((z) => z.textContent?.includes("Dienst Webhooks ist abgeschaltet")) as HTMLElement;
    expect(wartend).toBeDefined();
    expect(within(wartend).queryByText("nicht angenommen")).toBeNull();
    expect(within(wartend).getByText("wartet")).toBeDefined();
    expect(within(tabelle).queryByText("dienst_abgeschaltet")).toBeNull();
    expect(within(tabelle).queryByText("verworfen_dienst_abgeschaltet")).toBeNull();
    expect(within(tabelle).getByText("verworfen")).toBeDefined();
  });

  it("ordnet jeden Zustand zu und nennt den Grund in beiden Sprachen", () => {
    expect(zustellungsZustand({ delivered_at: null, error: "dienst_abgeschaltet" })).toBe("wartet");
    expect(zustellungsZustand({ delivered_at: null, error: null })).toBe("wartet");
    expect(zustellungsZustand({ delivered_at: null, error: "verworfen_dienst_abgeschaltet" })).toBe("verworfen");
    expect(zustellungsZustand({ delivered_at: null, error: "status_500" })).toBe("fehler");
    expect(zustellungsZustand({ delivered_at: "2026-12-07T10:00:00Z", error: "dienst_abgeschaltet" })).toBe("zugestellt");
    for (const texte of [de, en] as Record<string, string>[]) {
      const t = (s: Schluessel) => texte[s] ?? s;
      for (const code of ["dienst_abgeschaltet", "verworfen_dienst_abgeschaltet"]) {
        const grund = zustellungsGrund(t, code);
        expect(grund).not.toContain(code);
        expect(grund.length).toBeGreaterThan(20);
      }
      expect(zustellungsGrund(t, "ConnectError")).toBe("ConnectError");
      expect(zustellungsGrund(t, null)).toBe("");
    }
  });
});
