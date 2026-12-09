import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/*
 * Kennzahlen und Seitenleiste der Erhebungsseite. Der Server ist eine Attrappe für fetch, die
 * Fotoliste liefert wie die Schnittstelle höchstens 500 Fotos je Seite. Die Karte ist ersetzt.
 * Ihr Ersatz zeigt, was die Seite ihr übergibt: je Ebene die Zahl der Merkmale, für klickbare
 * Punkte eine Schaltfläche und für Ebenen mit Auswahl den Eintrag jedes Merkmals.
 */

interface ErsatzEbene {
  id: string;
  daten?: GeoJSON.FeatureCollection | GeoJSON.Feature;
  klickbar?: boolean;
  wahl?: (eigenschaften: Record<string, unknown>) => { schluessel: string; name: string; bild?: string; zusatz?: ReactNode };
}

vi.mock("../karte/Karte", () => ({
  Karte: ({
    ebenen,
    umfang,
    blick,
    markiert,
    beiMerkmal,
  }: {
    ebenen: ErsatzEbene[];
    umfang?: number[] | null;
    blick?: number[] | null;
    markiert?: string | null;
    beiMerkmal?: (ebene: string, eigenschaften: Record<string, unknown>) => void;
  }) => (
    <div data-testid="karte" data-umfang={umfang?.join(" ") ?? ""} data-blick={blick?.join(" ") ?? ""} data-markiert={markiert ?? ""}>
      {ebenen.map((ebene) => {
        const merkmale = !ebene.daten ? [] : ebene.daten.type === "FeatureCollection" ? ebene.daten.features : [ebene.daten];
        return (
          <div key={ebene.id} data-ebene={ebene.id} data-anzahl={merkmale.length}>
            {merkmale.map((merkmal, i) => {
              const eigenschaften = (merkmal.properties ?? {}) as Record<string, unknown>;
              const eintrag = ebene.wahl?.(eigenschaften);
              return (
                <div key={i}>
                  {ebene.klickbar && (
                    <button type="button" onClick={() => beiMerkmal?.(ebene.id, eigenschaften)}>
                      Punkt {String(eigenschaften.file_name ?? i)}
                    </button>
                  )}
                  {eintrag && (
                    <p data-wahl={eintrag.schluessel} data-bild={eintrag.bild}>
                      {eintrag.name} {eintrag.zusatz}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  ),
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
  aerials: { type: "FeatureCollection", features: [] },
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

/* Antwort der Kartenroute. Ein Test mit Fotoorten setzt hier seine eigenen Daten. */
let kartendaten: unknown = KARTE;

const fetchAttrappe = vi.fn(async (pfad: string) => {
  if (pfad === "/api/v1/interface/session") return antwort(KONTO);
  if (pfad === "/api/v1/interface/instance") return antwort({});
  if (pfad === "/api/v1/surveys/e1") return antwort(ERHEBUNG);
  if (pfad === "/api/v1/surveys/e1/map") return antwort(kartendaten);
  if (pfad === "/api/v1/projects/p1") return antwort(PROJEKT);
  if (pfad.startsWith("/api/v1/projects/p1/photos?")) return antwort(fotoseite(pfad), 200, { "x-total-count": "501" });
  return antwort({ error: { code: "nicht_gefunden" } }, 404);
});

function starte(sprache: "de" | "en" = "de") {
  const router = createMemoryRouter([{ path: "/erhebungen/:erhebungId", element: <Erhebung /> }], {
    initialEntries: ["/erhebungen/e1"],
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SprachAnbieter start={sprache}>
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
  kartendaten = KARTE;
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

describe("Ort eines Fotos auf der Karte der Erhebung", () => {
  /* Fotopunkt, wie ihn die Kartenroute liefert. */
  function punkt(id: string, lon: number, lat: number, genauigkeit: number | null, herkunft: string, unsicher = 0) {
    return {
      type: "Feature",
      geometry: { type: "Point", coordinates: [lon, lat] },
      properties: {
        id,
        file_name: `${id}.jpg`,
        status: "ANALYSED",
        capture_kind: null,
        plot: null,
        uncertain: unsicher,
        landcover: null,
        captured_at: null,
        location_accuracy_m: genauigkeit,
        location_source: herkunft,
      },
    };
  }

  const mitFotos = (...fotos: ReturnType<typeof punkt>[]) => ({ ...KARTE, photos: { type: "FeatureCollection", features: fotos } });
  const ebene = (id: string) => screen.getByTestId("karte").querySelector<HTMLElement>(`[data-ebene="${id}"]`);
  const hinweis = () => screen.queryByRole("note");

  it("zeigt bei 6000 Metern Genauigkeit Kreis und Hinweis, bei 5 Metern nicht", async () => {
    kartendaten = mitFotos(punkt("grob", 12.35, 51.25, 6000, "IMPORT"), punkt("genau", 12.36, 51.26, 5, "EXIF"));
    starte();
    fireEvent.click(await screen.findByRole("button", { name: "Punkt grob.jpg" }));
    const auswahl = screen.getByRole("region", { name: "Gewähltes Foto" });
    expect(within(auswahl).getByRole("note").textContent).toContain("Ort verallgemeinert, etwa ± 6 km");
    expect(ebene("unsicherheit")?.dataset.anzahl).toBe("1");
    expect(screen.getByTestId("karte").dataset.markiert).toBe("grob");
    // Der Kreis kommt in den Blick, sein Umfang reicht rund 6 km nach Norden und Süden.
    const blick = (screen.getByTestId("karte").dataset.blick ?? "").split(" ").map(Number);
    expect(blick).toHaveLength(4);
    expect(((blick[3] ?? 0) - (blick[1] ?? 0)) * 111.2).toBeCloseTo(12, 0);
    expect(screen.getByText("Unsicherheit des Orts")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Punkt genau.jpg" }));
    expect(within(screen.getByRole("region", { name: "Gewähltes Foto" })).getByRole("heading").textContent).toBe("genau.jpg");
    expect(hinweis()).toBeNull();
    expect(ebene("unsicherheit")?.dataset.anzahl).toBe("0");
    expect(screen.getByTestId("karte").dataset.blick).toBe("");
    expect(screen.queryByText("Unsicherheit des Orts")).toBeNull();
  });

  it("nennt eine grobe Ortung des Geräts ungenau", async () => {
    kartendaten = mitFotos(punkt("weit", 12.35, 51.25, 250, "EXIF"));
    starte();
    fireEvent.click(await screen.findByRole("button", { name: "Punkt weit.jpg" }));
    expect(hinweis()?.textContent).toContain("Ort ungenau, etwa ± 250 m");
    expect(ebene("unsicherheit")?.dataset.anzahl).toBe("1");
  });

  it("schreibt den Hinweis auf Englisch", async () => {
    kartendaten = mitFotos(punkt("grob", 12.35, 51.25, 6000, "IMPORT"));
    starte("en");
    fireEvent.click(await screen.findByRole("button", { name: "Punkt grob.jpg" }));
    expect(hinweis()?.textContent).toContain("Location generalised, about ± 6 km");
  });

  it("stellt die Angaben zum gewählten Foto an den Anfang der Seitenleiste", async () => {
    kartendaten = mitFotos(punkt("grob", 12.35, 51.25, 6000, "IMPORT"));
    starte();
    fireEvent.click(await screen.findByRole("button", { name: "Punkt grob.jpg" }));
    const leiste = screen.getByRole("complementary", { name: "Ebenen, Legende und Auswahl" });
    expect(leiste.firstElementChild).toBe(screen.getByRole("region", { name: "Gewähltes Foto" }));
  });

  it("passt den ersten Ausschnitt an die Kreise an, wenn alle Fotos dieselbe grobe Koordinate tragen", async () => {
    kartendaten = mitFotos(...Array.from({ length: 7 }, (_, i) => punkt(`saum-${i + 1}`, 12.35, 51.25, 6000, "IMPORT")));
    starte();
    await screen.findByRole("button", { name: "Punkt saum-1.jpg" });
    const umfang = (screen.getByTestId("karte").dataset.umfang ?? "").split(" ").map(Number);
    expect(umfang).toHaveLength(4);
    expect(((umfang[3] ?? 0) - (umfang[1] ?? 0)) * 111.2).toBeCloseTo(12, 0);
    expect((umfang[2] ?? 0) - (umfang[0] ?? 0)).toBeGreaterThan(0.1);
  });

  it("gibt der Karte für jedes Foto einen Eintrag der Auswahl mit Vorschaubild, Name und Status", async () => {
    kartendaten = mitFotos(
      ...Array.from({ length: 7 }, (_, i) => punkt(`saum-${i + 1}`, 12.35, 51.25, 6000, "IMPORT", i === 3 ? 2 : 0)),
    );
    starte();
    await screen.findByRole("button", { name: "Punkt saum-1.jpg" });
    const eintraege = Array.from(ebene("fotos")?.querySelectorAll<HTMLElement>("[data-wahl]") ?? []);
    expect(eintraege.map((e) => e.dataset.wahl)).toEqual(["saum-1", "saum-2", "saum-3", "saum-4", "saum-5", "saum-6", "saum-7"]);
    expect(eintraege[0]?.dataset.bild).toBe("/api/v1/photos/saum-1/image/klein");
    expect(eintraege[0]?.textContent).toContain("saum-1.jpg");
    expect(eintraege[0]?.textContent).toContain("ausgewertet");
    expect(eintraege[0]?.textContent).not.toContain("unsicher");
    expect(eintraege[3]?.textContent).toContain("ausgewertet · unsicher, zur Prüfung");
    // Jedes der sieben Fotos lässt sich wählen und erscheint dann mit dem Verweis auf seine Seite.
    for (let i = 1; i <= 7; i += 1) {
      fireEvent.click(screen.getByRole("button", { name: `Punkt saum-${i}.jpg` }));
      const auswahl = screen.getByRole("region", { name: "Gewähltes Foto" });
      expect(within(auswahl).getByRole("link", { name: "Foto öffnen" }).getAttribute("href")).toBe(`/fotos/saum-${i}`);
    }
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

