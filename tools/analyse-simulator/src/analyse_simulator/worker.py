"""Analysefunktion des Simulators für die Arbeitsschleife des Worker-Protokolls."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Mapping
from pathlib import Path

from analyse_simulator import MODEL_NAME, MODEL_REVISION, __version__, analyses, truth
from analyse_simulator.scenarios import SimulatedCrashError, choose
from feldblick_protokoll import AnalysisPayload
from feldblick_protokoll.loop import AnalysisError, JobControl
from feldblick_protokoll.messages import ClaimedJob, ModelRef, ResultEnvelope


class Simulator:
    """Hält den Zustand eines Simulator-Workers, etwa ob der Kaltstart vorbei ist."""

    def __init__(
        self,
        worker_id: str,
        workdir: Path,
        *,
        scenario: str = "normal",
        cold_start_seconds: float = 10.0,
        slow_seconds: float = 5.0,
    ) -> None:
        self.worker_id = worker_id
        self.workdir = workdir
        self.scenario = scenario
        self.cold_start_seconds = cold_start_seconds
        self.slow_seconds = slow_seconds
        self.warm = False

    async def warm_up(self) -> None:
        """Verzögerte Bereitschaft im Szenario `kaltstart`."""
        if not self.warm and self.scenario == "kaltstart":
            await asyncio.sleep(self.cold_start_seconds)
        self.warm = True

    async def analyse(
        self, job: ClaimedJob, inputs: dict[str, Path], control: JobControl
    ) -> tuple[ResultEnvelope, Mapping[str, Path | bytes]]:
        scenario = choose(job.params, self.scenario)
        started = time.perf_counter()
        if scenario == "kaltstart" and not self.warm:
            await asyncio.sleep(
                float(job.params.get("kaltstart_sekunden", self.cold_start_seconds))
            )
        self.warm = True
        if scenario == "langsam":
            duration = float(job.params.get("dauer_sekunden", self.slow_seconds))
            steps = 10
            for step in range(steps):
                await asyncio.sleep(duration / steps)
                control.report((step + 1) / steps)
                control.raise_if_cancelled()
        if scenario == "fehler":
            raise AnalysisError(
                "Simulierter Modellfehler",
                "modell",
                retryable=bool(job.params.get("wiederholbar", True)),
            )
        if scenario == "abbruch":
            raise SimulatedCrashError()
        image = inputs.get("bild")
        if image is None:
            raise AnalysisError("Bild fehlt", "eingabe", retryable=False)
        files: dict[str, Path] = {}
        payload: AnalysisPayload
        if job.kind == "capture_kind":
            payload = await asyncio.to_thread(analyses.capture_kind, job, image, scenario)
        elif job.kind == "species":
            payload = await asyncio.to_thread(
                analyses.species, job, image, inputs.get("kandidaten"), scenario
            )
        elif job.kind == "detection":
            payload = await asyncio.to_thread(analyses.detection, job, image, scenario, inputs)
        elif job.kind == "habitat":
            payload = await asyncio.to_thread(analyses.habitat, job, image, scenario)
        elif job.kind == "crowns":
            payload = await asyncio.to_thread(analyses.crowns, job, image, scenario)
        elif job.kind == "image_description":
            payload = await asyncio.to_thread(analyses.image_description, job, image, scenario)
        elif job.kind == "structure":
            target = self.workdir / job.job_id / "ausgabe"
            payload, files = await asyncio.to_thread(
                analyses.structure, job, image, target, scenario, inputs.get("projektion")
            )
        else:
            raise AnalysisError(f"Analyseart {job.kind} unbekannt", "eingabe", retryable=False)
        if truth.KEY in job.params:
            candidates = inputs.get("kandidaten")
            taxa = (
                json.loads(candidates.read_text(encoding="utf-8"))["taxa"] if candidates else None
            )
            payload = truth.steer(job, image, payload, taxa)
        runtime = time.perf_counter() - started
        envelope = ResultEnvelope(
            worker_id=self.worker_id,
            model=ModelRef(name=MODEL_NAME, revision=MODEL_REVISION),
            params={
                "scenario": scenario,
                **{k: v for k, v in job.params.items() if k != "scenario"},
            },
            seed=job.seed,
            code_version=__version__,
            device="cpu",
            runtime_seconds=round(runtime, 4),
            gpu_seconds=round(runtime, 4) if job.queue == "GPU" else 0.0,
            payload=payload,
            files=sorted(files),
        )
        return envelope, files
