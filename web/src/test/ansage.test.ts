import { describe, expect, it } from "vitest";
import { standwechsel } from "../foto/ansage";
import type { Auftrag } from "../foto/typen";

function auftrag(id: string, kind: string, status: Auftrag["status"], phase: string): Auftrag {
  return {
    job_id: id,
    kind,
    queue: "GPU",
    status,
    phase,
    position: null,
    progress: null,
    attempts: 0,
    photo_id: "foto",
    gpu: null,
    error_class: null,
    error_message: null,
    wait_seconds: null,
    run_seconds: null,
    gpu_seconds: 0,
    cost_eur: 0,
    created_at: "2026-12-03T10:00:00Z",
    started_at: null,
    finished_at: null,
    model_versions: {},
    code_version: null,
  };
}

describe("Ansage der Analysen", () => {
  it("meldet neue offene Aufträge und jeden Wechsel der Phase", () => {
    const vorher = [auftrag("a", "capture_kind", "SUCCEEDED", "fertig"), auftrag("b", "species", "QUEUED", "wartend")];
    const jetzt = [...vorher.slice(0, 1), auftrag("b", "species", "RUNNING", "laeuft"), auftrag("c", "structure", "QUEUED", "gpu_startet")];
    expect(standwechsel(vorher, jetzt)).toEqual({
      wechsel: [
        { art: "species", phase: "laeuft" },
        { art: "structure", phase: "gpu_startet" },
      ],
      alleFertig: false,
    });
  });

  it("meldet das Ende, wenn kein Auftrag mehr offen ist", () => {
    const vorher = [auftrag("b", "species", "RUNNING", "laeuft")];
    const jetzt = [auftrag("b", "species", "SUCCEEDED", "fertig")];
    expect(standwechsel(vorher, jetzt)).toEqual({ wechsel: [{ art: "species", phase: "fertig" }], alleFertig: true });
  });

  it("schweigt bei unveränderten und bei schon beendeten Aufträgen", () => {
    const liste = [auftrag("a", "species", "SUCCEEDED", "fertig")];
    expect(standwechsel(liste, liste)).toEqual({ wechsel: [], alleFertig: false });
    expect(standwechsel([], liste)).toEqual({ wechsel: [], alleFertig: false });
  });
});
