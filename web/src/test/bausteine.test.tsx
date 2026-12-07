import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApiFehler } from "../api/client";
import { Artname } from "../components/Artname";
import { Intervall } from "../components/Daten";
import { Kartenrahmen } from "../components/Rahmen";
import { Reiter, Tabelle, type Spalte } from "../components/Struktur";
import { FehlerZustand, LeerZustand } from "../components/Zustaende";
import { AnalyseStand } from "../foto/Ergebnisse";
import type { Auftrag } from "../foto/typen";
import { SprachAnbieter } from "../i18n";

function mitSprache(inhalt: React.ReactNode) {
  return render(<SprachAnbieter start="de">{inhalt}</SprachAnbieter>);
}

interface Zeile {
  id: string;
  name: string;
  anzahl: number;
}

const ZEILEN: Zeile[] = [
  { id: "a", name: "Wiesen-Salbei", anzahl: 12 },
  { id: "b", name: "Acker-Witwenblume", anzahl: 3 },
  { id: "c", name: "Schafgarbe", anzahl: 40 },
];

const SPALTEN: Spalte<Zeile>[] = [
  { id: "name", titel: "Name", wert: (z) => z.name },
  { id: "anzahl", titel: "Anzahl", wert: (z) => z.anzahl, zahl: true },
];

function namen(): string[] {
  const tabelle = screen.getByRole("table");
  return within(tabelle)
    .getAllByRole("row")
    .slice(1)
    .map((zeile) => within(zeile).getAllByRole("cell")[0]?.textContent ?? "");
}

describe("Tabelle", () => {
  it("sortiert über die Spaltenköpfe und meldet die Richtung mit aria-sort", () => {
    mitSprache(<Tabelle spalten={SPALTEN} zeilen={ZEILEN} schluessel={(z) => z.id} beschriftung="Arten" />);
    expect(namen()).toEqual(["Wiesen-Salbei", "Acker-Witwenblume", "Schafgarbe"]);
    fireEvent.click(screen.getByRole("button", { name: /Anzahl/ }));
    expect(namen()).toEqual(["Acker-Witwenblume", "Wiesen-Salbei", "Schafgarbe"]);
    expect(screen.getByRole("columnheader", { name: /Anzahl/ }).getAttribute("aria-sort")).toBe("ascending");
    fireEvent.click(screen.getByRole("button", { name: /Anzahl/ }));
    expect(namen()).toEqual(["Schafgarbe", "Wiesen-Salbei", "Acker-Witwenblume"]);
    expect(screen.getByRole("columnheader", { name: /Anzahl/ }).getAttribute("aria-sort")).toBe("descending");
  });
});

function ReiterProbe() {
  const [aktiv, setzeAktiv] = useState("eins");
  return (
    <Reiter
      beschriftung="Ebenen"
      aktiv={aktiv}
      wechsel={setzeAktiv}
      eintraege={[
        { id: "eins", titel: "Erkennungen", inhalt: "Inhalt eins" },
        { id: "zwei", titel: "Struktur", inhalt: "Inhalt zwei" },
        { id: "drei", titel: "Cluster", inhalt: "Inhalt drei" },
      ]}
    />
  );
}

describe("Reiter", () => {
  it("wechselt mit Pfeiltasten, Pos1 und Ende und hält nur den aktiven Reiter im Tabulatorweg", () => {
    mitSprache(<ReiterProbe />);
    const leiste = screen.getByRole("tablist", { name: "Ebenen" });
    expect(screen.getByRole("tabpanel").textContent).toBe("Inhalt eins");
    fireEvent.keyDown(leiste, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Struktur" }).getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(screen.getByRole("tab", { name: "Struktur" }));
    fireEvent.keyDown(leiste, { key: "End" });
    expect(screen.getByRole("tabpanel").textContent).toBe("Inhalt drei");
    fireEvent.keyDown(leiste, { key: "ArrowRight" });
    expect(screen.getByRole("tabpanel").textContent).toBe("Inhalt eins");
    fireEvent.keyDown(leiste, { key: "ArrowLeft" });
    expect(screen.getByRole("tabpanel").textContent).toBe("Inhalt drei");
    fireEvent.keyDown(leiste, { key: "Home" });
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.getAttribute("tabindex"))).toEqual(["0", "-1", "-1"]);
  });
});

describe("Zustände", () => {
  it("zeigt im Fehlerzustand die Meldung der Anwendung und bietet Erneut versuchen an", () => {
    const erneut = vi.fn();
    const fehler = new ApiFehler(409, "konflikt", { de: "Die Erhebung ist abgeschlossen.", en: "The survey is closed." });
    mitSprache(<FehlerZustand fehler={fehler} erneut={erneut} />);
    expect(screen.getByRole("alert").textContent).toContain("Die Erhebung ist abgeschlossen.");
    fireEvent.click(screen.getByRole("button", { name: "Erneut versuchen" }));
    expect(erneut).toHaveBeenCalledOnce();
  });

  it("nennt bei fehlendem Netz die Ursache statt einer leeren Meldung", () => {
    mitSprache(<FehlerZustand fehler={new ApiFehler(0, "netz", null)} />);
    expect(screen.getByRole("alert").textContent?.length).toBeGreaterThan(20);
  });

  it("sagt bei 503 vom Proxy ohne Meldung, dass der Server gerade nicht antwortet", () => {
    mitSprache(<FehlerZustand fehler={new ApiFehler(503, "http_503", null)} />);
    expect(screen.getByRole("alert").textContent).toContain("Der Server antwortet gerade nicht.");
  });

  it("nennt Antwortcode und Kennung der Anfrage, ohne Netz keinen Code", () => {
    mitSprache(<FehlerZustand fehler={new ApiFehler(503, "http_503", null, [], "3f2a9c1e7d6b4a0f")} />);
    expect(screen.getByRole("alert").textContent).toContain("Antwort 503, Anfrage 3f2a9c1e");
    cleanup();
    mitSprache(<FehlerZustand fehler={new ApiFehler(0, "netz", null)} />);
    expect(screen.getByRole("alert").textContent).not.toContain("Antwort");
  });

  it("zeigt im leeren Zustand den nächsten Schritt", () => {
    mitSprache(<LeerZustand titel="Noch keine Fotos" text="Laden Sie Fotos hoch." aktion={<button type="button">Fotos hochladen</button>} />);
    expect(screen.getByRole("button", { name: "Fotos hochladen" })).toBeTruthy();
  });

  it("setzt Gattung und Epitheton kursiv, Autoren und Hybridzeichen aufrecht", () => {
    const { container } = render(<Artname name="Callistephus chinensis (L.) Nees" />);
    expect([...container.querySelectorAll("i")].map((e) => e.textContent)).toEqual(["Callistephus", "chinensis"]);
    expect(container.textContent).toBe("Callistephus chinensis (L.) Nees");
    const hybrid = render(<Artname name="Ajuga genevensis x reptans" />);
    expect(hybrid.container.textContent).toBe("Ajuga genevensis × reptans");
    expect(hybrid.container.querySelectorAll("i")).toHaveLength(3);
  });
});

function wartenderGpuAuftrag(gpu: Auftrag["gpu"]): Auftrag {
  return {
    job_id: "j1",
    kind: "flower_count",
    queue: "GPU",
    status: "QUEUED",
    phase: "wartend",
    position: 1,
    progress: null,
    attempts: 0,
    photo_id: "f1",
    gpu,
    error_class: null,
    error_message: null,
    wait_seconds: null,
    run_seconds: null,
    gpu_seconds: 0,
    cost_eur: 0,
    created_at: "2026-12-02T10:00:00Z",
    started_at: null,
    finished_at: null,
    model_versions: {},
    code_version: null,
  };
}

describe("Analysestand", () => {
  it("spricht ohne GPU-Anbieter von der Warteschlange und nicht von der GPU", () => {
    mitSprache(
      <AnalyseStand
        auftrag={wartenderGpuAuftrag({
          state: "ungesteuert",
          expected_ready_at: null,
          hint: null,
        })}
      />,
    );
    expect(screen.getByRole("status").textContent).toContain("Position 1 in der Warteschlange");
    expect(screen.queryByText("Wartet auf die GPU")).toBeNull();
  });

  it("nennt bei GPU nach Bedarf den Grund, warum der Auftrag wartet", () => {
    mitSprache(
      <AnalyseStand
        auftrag={wartenderGpuAuftrag({
          state: "aus",
          expected_ready_at: null,
          hint: { code: "gpu_budget", de: "Das Monatsbudget ist aufgebraucht.", en: "Budget used." },
        })}
      />,
    );
    const zustand = screen.getByRole("status").textContent ?? "";
    expect(zustand).toContain("Wartet auf die GPU");
    expect(zustand).toContain("Das Monatsbudget ist aufgebraucht.");
  });
});

describe("Kartenrahmen", () => {
  it("unterscheidet abgeschaltete und nicht erreichbare Grundkarte", () => {
    mitSprache(<Kartenrahmen beschriftung="Karte" quelle="BKG" grundkarteAus />);
    expect(screen.getByText(/Grundkarte abgeschaltet/)).toBeTruthy();
    cleanup();
    mitSprache(<Kartenrahmen beschriftung="Karte" quelle="BKG" grundkarteFehlt />);
    expect(screen.getByText(/Grundkarte nicht erreichbar/)).toBeTruthy();
    expect(screen.queryByText(/abgeschaltet/)).toBeNull();
    cleanup();
  });
});

describe("Intervall", () => {
  it("beschriftet die Enden der Achse mit den Stellen des Schritts", () => {
    const { container } = mitSprache(
      <>
        <Intervall wert={1.2} unten={1.05} oben={1.35} beschriftung="Dichte" />
        <Intervall wert={0.12} unten={0.105} oben={0.135} stellen={3} beschriftung="Dichte klein" />
        <Intervall wert={12} unten={4} oben={20} beschriftung="Anzahl" />
      </>,
    );
    const skalen = [...container.querySelectorAll(".intervall-skala")].map((skala) =>
      [...skala.querySelectorAll("span")].map((teil) => teil.textContent),
    );
    expect(skalen).toEqual([
      ["0,75", "1,75"],
      ["0,050", "0,175"],
      ["0", "40"],
    ]);
  });
});
