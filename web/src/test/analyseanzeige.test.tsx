import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { GpuOhneSteuerung } from "../betrieb/GpuOhneSteuerung";
import type { GpuZustand } from "../betrieb/typen";
import { AnalyseStand } from "../foto/Ergebnisse";
import type { Auftrag } from "../foto/typen";
import { SprachAnbieter, type Sprache } from "../i18n";
import { AnalyseAnzeige, type Analysezustand, type Betriebsart } from "../shell/AnalyseAnzeige";

/*
 * Anzeige der Bildanalyse im Kopf und in der Ansicht Betrieb für die drei Betriebsarten: ohne GPU,
 * GPU nach Bedarf und dauerhaft verbundene GPU, jeweils mit und ohne wartende Aufträge. Ohne GPU
 * darf nirgends eine arbeitende GPU stehen.
 */

function stand(mode: Betriebsart, state: Analysezustand["state"], queued: number, running = 0): Analysezustand {
  return { mode, state, queued, running, expected_ready_at: null };
}

function kopf(sprache: Sprache, werte: Analysezustand, verwaltung = false): string {
  const { container, unmount } = render(
    <MemoryRouter>
      <SprachAnbieter start={sprache}>
        <AnalyseAnzeige stand={werte} verwaltung={verwaltung} bezug={Date.parse("2026-12-09T10:00:00Z")} />
      </SprachAnbieter>
    </MemoryRouter>,
  );
  const text = container.querySelector(".gpu-anzeige")?.textContent ?? "";
  unmount();
  return text;
}

describe("Anzeige der Analyse im Kopf", () => {
  it.each<[string, Analysezustand, string, string]>([
    ["ohne GPU, nichts wartet", stand("cpu", "ungesteuert", 0), "Analyse auf der CPU", "Analysis on the CPU"],
    ["ohne GPU, ein Auftrag wartet", stand("cpu", "arbeitet", 1, 1), "Analyse auf der CPU, 1 Auftrag wartet", "Analysis on the CPU, 1 job waiting"],
    ["ohne GPU, Aufträge warten", stand("cpu", "arbeitet", 27, 1), "Analyse auf der CPU, 27 Aufträge warten", "Analysis on the CPU, 27 jobs waiting"],
    ["GPU nach Bedarf, nichts wartet", stand("bedarf", "aus", 0), "GPU aus", "GPU off"],
    ["GPU nach Bedarf, Aufträge warten", stand("bedarf", "arbeitet", 27, 1), "GPU arbeitet, 27 Aufträge warten", "GPU working, 27 jobs waiting"],
    ["dauerhafte GPU, nichts wartet", stand("dauerhaft", "ungesteuert", 0), "GPU ohne Steuerung", "GPU not controlled"],
    ["dauerhafte GPU, Aufträge warten", stand("dauerhaft", "arbeitet", 27, 1), "GPU arbeitet, 27 Aufträge warten", "GPU working, 27 jobs waiting"],
    ["kein Worker, Aufträge warten", stand("kein_worker", "ungesteuert", 3), "Analyse ohne Worker, 3 Aufträge warten", "Analysis without a worker, 3 jobs waiting"],
  ])("%s", (_name, werte, deutsch, englisch) => {
    expect(kopf("de", werte)).toBe(deutsch);
    expect(kopf("en", werte)).toBe(englisch);
  });

  it("nennt ohne GPU in keiner Sprache eine GPU", () => {
    for (const sprache of ["de", "en"] as const) {
      for (const werte of [stand("cpu", "arbeitet", 27, 1), stand("cpu", "ungesteuert", 0), stand("kein_worker", "ungesteuert", 3)]) {
        expect(kopf(sprache, werte)).not.toMatch(/GPU/);
      }
    }
  });

  it("schreibt große Zahlen in der Schreibweise der Sprache und nennt die erwartete Bereitschaft", () => {
    expect(kopf("de", stand("cpu", "arbeitet", 1500, 1))).toBe("Analyse auf der CPU, 1.500 Aufträge warten");
    expect(kopf("en", stand("cpu", "arbeitet", 1500, 1))).toBe("Analysis on the CPU, 1,500 jobs waiting");
    const startet = { ...stand("bedarf", "startet", 2), expected_ready_at: "2026-12-09T10:02:30Z" };
    expect(kopf("de", startet)).toBe("GPU startet, 2 Aufträge warten, bereit in etwa 3 min");
  });

  it("führt die Administration zum Betrieb und meldet allen anderen den Zustand", () => {
    const werte = stand("cpu", "arbeitet", 27, 1);
    const { unmount } = render(
      <MemoryRouter>
        <SprachAnbieter start="de">
          <AnalyseAnzeige stand={werte} verwaltung bezug={0} />
        </SprachAnbieter>
      </MemoryRouter>,
    );
    const verweis = screen.getByRole("link", { name: "Analyse auf der CPU, 27 Aufträge warten" });
    expect(verweis.getAttribute("href")).toBe("/betrieb/gpu");
    expect(verweis.getAttribute("data-betriebsart")).toBe("cpu");
    unmount();
    render(
      <MemoryRouter>
        <SprachAnbieter start="de">
          <AnalyseAnzeige stand={werte} verwaltung={false} bezug={0} />
        </SprachAnbieter>
      </MemoryRouter>,
    );
    expect(screen.getByRole("status").textContent).toBe("Analyse auf der CPU, 27 Aufträge warten");
    expect(screen.queryByRole("link")).toBeNull();
  });
});

function betrieb(mode: Betriebsart, wartend: number, laufend: number, geraete: string[]): GpuZustand {
  return {
    provider: "none",
    controlled: false,
    mode,
    idle_minutes: 10,
    max_session_minutes: 240,
    heartbeat_timeout_minutes: 15,
    budget: { limit_eur: 30, spent_eur: 0, remaining_eur: 30, price_eur_hour: 0, level: "ok" },
    budget_override: false,
    budget_default_eur: 30,
    active: null,
    cold_start_median_seconds: null,
    queue: { gpu_queued: wartend, gpu_running: laufend, cpu_queued: 0, cpu_running: 0, app_queued: 0, app_running: 0 },
    workers: geraete.map((device, i) => ({ id: `analyse-${i + 1}`, queues: ["CPU", "GPU"], device, code_version: "0.1.2", last_seen_at: "2026-12-09T10:00:00Z" })),
    hint: mode === "kein_worker" ? { code: "gpu_kein_worker", de: "Zurzeit ist kein Analyse-Worker verbunden, der diesen Auftrag rechnet.", en: "No analysis worker that runs this job is connected at the moment." } : null,
    sessions: [],
  };
}

function tafel(sprache: Sprache, zustand: GpuZustand) {
  return render(
    <MemoryRouter>
      <SprachAnbieter start={sprache}>
        <GpuOhneSteuerung zustand={zustand} />
      </SprachAnbieter>
    </MemoryRouter>,
  );
}

describe("Ansicht Betrieb ohne GPU-Steuerung", () => {
  it.each<[string, GpuZustand, Analysezustand]>([
    ["ohne GPU, nichts wartet", betrieb("cpu", 0, 0, ["cpu AMD EPYC 7B13 (4 Threads, 16 GB)"]), stand("cpu", "ungesteuert", 0)],
    ["ohne GPU, Aufträge warten", betrieb("cpu", 27, 1, ["cpu AMD EPYC 7B13 (4 Threads, 16 GB)"]), stand("cpu", "arbeitet", 27, 1)],
    ["dauerhafte GPU, nichts wartet", betrieb("dauerhaft", 0, 0, ["Tesla T4 (fp16)"]), stand("dauerhaft", "ungesteuert", 0)],
    ["dauerhafte GPU, Aufträge warten", betrieb("dauerhaft", 27, 1, ["Tesla T4 (fp16)"]), stand("dauerhaft", "arbeitet", 27, 1)],
    ["kein Worker", betrieb("kein_worker", 3, 0, []), stand("kein_worker", "ungesteuert", 3)],
  ])("verwendet dieselben Wörter und dieselbe Zahl wie der Kopf: %s", (_name, zustand, imKopf) => {
    for (const sprache of ["de", "en"] as const) {
      // Der Kopf nennt Zustand und wartende Aufträge durch ein Komma getrennt.
      const [worte, wartend] = kopf(sprache, imKopf).split(", ");
      const { container, unmount } = tafel(sprache, zustand);
      expect(screen.getByRole("status").textContent).toBe(worte);
      const zahlen = [...container.querySelectorAll("dl.kennzahlen dd")].map((dd) => dd.firstChild?.textContent);
      expect(zahlen).toEqual([String(zustand.queue.gpu_queued), String(zustand.queue.gpu_running), String(zustand.workers.length)]);
      if (wartend) expect(wartend.startsWith(`${String(zustand.queue.gpu_queued)} `)).toBe(true);
      unmount();
    }
  });

  it("nennt das Gerät des Workers und führt zur Warteschlange", () => {
    tafel("de", betrieb("cpu", 27, 1, ["cpu AMD EPYC 7B13 (4 Threads, 16 GB)"]));
    const bereich = screen.getByRole("region", { name: "Zustand" });
    expect(within(bereich).getByText(/Es ist keine GPU eingerichtet\. Der Analyse-Worker rechnet auch die Aufträge der Warteschlange GPU auf der CPU\./)).toBeTruthy();
    expect(within(bereich).getByRole("link", { name: "Zur Warteschlange" }).getAttribute("href")).toBe("/betrieb/warteschlange");
    expect(screen.getByText("cpu AMD EPYC 7B13 (4 Threads, 16 GB)")).toBeTruthy();
    expect(screen.getByText("Wartende Aufträge der Warteschlange GPU")).toBeTruthy();
  });

  it("erklärt den fehlenden Worker einmal und zeigt keine arbeitende Analyse", () => {
    tafel("en", betrieb("kein_worker", 3, 1, []));
    expect(screen.getByRole("status").textContent).toBe("Analysis without a worker");
    expect(screen.getByText(/No worker serves the GPU queue\. Its jobs wait until an analysis worker connects\./)).toBeTruthy();
    expect(screen.queryByText("No analysis worker that runs this job is connected at the moment.")).toBeNull();
    expect(screen.getByRole("region", { name: "State" }).getAttribute("data-rechnet")).toBeNull();
  });
});

describe("Wartender Auftrag in der Fotoansicht", () => {
  const auftrag = (gpu: Auftrag["gpu"]): Auftrag => ({
    job_id: "a1",
    kind: "species",
    queue: "GPU",
    status: "QUEUED",
    phase: "wartend",
    position: 3,
    progress: null,
    attempts: 0,
    photo_id: "f1",
    gpu,
    error_class: null,
    error_message: null,
    wait_seconds: 12,
    run_seconds: null,
    gpu_seconds: 0,
    cost_eur: 0,
    created_at: "2026-12-09T10:00:00Z",
    started_at: null,
    finished_at: null,
    model_versions: {},
    code_version: null,
  });
  const zeigen = (sprache: Sprache, gpu: Auftrag["gpu"]) =>
    render(
      <SprachAnbieter start={sprache}>
        <AnalyseStand auftrag={auftrag(gpu)} />
      </SprachAnbieter>,
    );
  const hinweis = { code: "gpu_kein_worker", de: "Zurzeit ist kein Analyse-Worker verbunden, der diesen Auftrag rechnet.", en: "No analysis worker that runs this job is connected at the moment." };

  it("wartet ohne GPU auf die Analyse und nicht auf eine GPU", () => {
    const { unmount } = zeigen("de", { state: "ungesteuert", expected_ready_at: null, hint: null });
    expect(screen.getByRole("status").textContent).toContain("Analyse wartet");
    expect(screen.getByRole("status").textContent).toContain("Position 3 in der Warteschlange");
    expect(screen.getByRole("status").textContent).not.toMatch(/GPU/);
    unmount();
  });

  it("nennt ohne GPU den fehlenden Worker in beiden Sprachen, ohne eine GPU zu erwähnen", () => {
    for (const [sprache, titel, text] of [
      ["de", "Analyse wartet", hinweis.de],
      ["en", "Analysis waiting", hinweis.en],
    ] as const) {
      const { unmount } = zeigen(sprache, { state: "ungesteuert", expected_ready_at: null, hint: hinweis });
      const zustand = screen.getByRole("status").textContent ?? "";
      expect(zustand).toContain(titel);
      expect(zustand).toContain(text);
      expect(zustand).not.toMatch(/GPU/);
      unmount();
    }
  });

  it("wartet mit einer GPU nach Bedarf weiter auf die GPU", () => {
    zeigen("de", { state: "aus", expected_ready_at: null, hint: null });
    expect(screen.getByRole("status").textContent).toContain("Wartet auf die GPU");
  });
});
