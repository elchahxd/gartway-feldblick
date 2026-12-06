"""Analysearten des echten Workers. Jede Art nennt die Modelle, die sie braucht.

Eine Analyseart liefert Nutzlast und Dateien. `execute` ergänzt Herkunft, Laufzeit
und Gerät zum vollständigen Ergebnis des Worker-Protokolls.
"""

from __future__ import annotations

import random
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch

from feldblick_analyse import __version__
from feldblick_analyse.registry import ModelStore
from feldblick_protokoll import AnalysisPayload
from feldblick_protokoll.loop import JobControl
from feldblick_protokoll.messages import ClaimedJob, ModelRef, ResultEnvelope

Files = Mapping[str, Path | bytes]
Output = tuple[ResultEnvelope, Files]


@dataclass(frozen=True)
class Context:
    job: ClaimedJob
    inputs: dict[str, Path]
    control: JobControl
    store: ModelStore
    model: str
    workdir: Path
    cache: Path | None = None


Handler = Callable[[Context], Awaitable[tuple[AnalysisPayload, Files]]]


@dataclass(frozen=True)
class KindHandler:
    kind: str
    models: tuple[str, ...]  # eines davon genügt, das erste vorhandene wird genutzt
    run: Handler
    # Modelle, die nur ein Auftrag mit `params.model` bekommt, etwa für einen Modellvergleich.
    on_request: tuple[str, ...] = ()

    @property
    def all_models(self) -> tuple[str, ...]:
        return self.models + self.on_request


KINDS: dict[str, KindHandler] = {}


def register(
    kind: str, models: tuple[str, ...], on_request: tuple[str, ...] = ()
) -> Callable[[Handler], Handler]:
    def decorate(run: Handler) -> Handler:
        KINDS[kind] = KindHandler(kind, models, run, on_request)
        return run

    return decorate


def load() -> dict[str, KindHandler]:
    """Trägt alle Umsetzungen ein und liefert die Analysearten."""
    import feldblick_analyse.analyses  # noqa: F401

    return KINDS


def usable(available: list[str], preferred: list[str] | None = None) -> dict[str, str]:
    """Analyseart mit dem Modell, das der Worker dafür nutzt.

    Ein bevorzugtes Modell gilt für jede Analyseart, die es kennt, auch wenn es sonst nur auf
    Verlangen rechnet. So nutzt ein Worker mit GPU etwa BioCLIP 2.5 statt BioCLIP 2."""
    load()
    chosen: dict[str, str] = {}
    for kind, handler in KINDS.items():
        first = [m for m in preferred or [] if m in available and m in handler.all_models]
        fallback = [m for m in handler.models if m in available]
        if first or fallback:
            chosen[kind] = (first or fallback)[0]
    return chosen


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed % 2**32)
    torch.manual_seed(seed)


async def execute(context: Context, worker_id: str) -> Output:
    """Führt eine Analyseart aus und baut das Ergebnis mit Herkunftsangaben."""
    handler = load()[context.job.kind]
    seed_everything(context.job.seed)
    started = time.perf_counter()
    payload, files = await handler.run(context)
    seconds = round(time.perf_counter() - started, 4)
    runtime = context.store.runtime
    envelope = ResultEnvelope(
        worker_id=worker_id,
        model=ModelRef(name=context.model, revision=context.store.revision(context.model)),
        params=dict(context.job.params),
        seed=context.job.seed,
        code_version=__version__,
        device=runtime.describe(),
        runtime_seconds=seconds,
        gpu_seconds=seconds if runtime.is_cuda else 0.0,
        payload=payload,
        files=sorted(files),
    )
    return envelope, files
