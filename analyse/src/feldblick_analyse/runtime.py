"""Gerätewahl, Genauigkeit, Stapelgrößen und Speichergrenzen."""

from __future__ import annotations

import contextlib
import os
import platform
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import torch

Precision = Literal["fp32", "fp16", "bf16"]

# Stapelgrößen je Gerät und Art der Eingabe.
BATCH_SIZES: dict[str, dict[str, int]] = {
    "cpu": {"text": 64, "image": 4, "dense": 2, "detect": 1},
    "cuda": {"text": 512, "image": 32, "dense": 8, "detect": 4},
}


class RuntimeConfigError(ValueError):
    """Ungültige Angabe zu Gerät, Genauigkeit oder Speicher."""


@dataclass(frozen=True)
class Runtime:
    device: str = "cpu"
    precision: Precision = "fp32"
    threads: int | None = None
    gpu_memory_fraction: float | None = None
    batch_sizes: Mapping[str, int] = field(default_factory=lambda: dict(BATCH_SIZES["cpu"]))

    @property
    def is_cuda(self) -> bool:
        return self.device.startswith("cuda")

    @property
    def dtype(self) -> torch.dtype:
        return {"fp32": torch.float32, "fp16": torch.float16, "bf16": torch.bfloat16}[
            self.precision
        ]

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Runtime:
        """Liest Gerät, Genauigkeit, Threads und Speichergrenze aus der Umgebung.

        Variablen: `ANALYSE_GERAET`, `ANALYSE_PRAEZISION`, `ANALYSE_THREADS`,
        `ANALYSE_GPU_SPEICHER`."""
        env = os.environ if env is None else env
        wanted = env.get("ANALYSE_GERAET", "auto").strip().lower()
        if wanted == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        elif wanted == "cpu" or wanted.startswith("cuda"):
            device = wanted
        else:
            raise RuntimeConfigError("ANALYSE_GERAET")
        if device.startswith("cuda") and not torch.cuda.is_available():
            raise RuntimeConfigError("ANALYSE_GERAET")
        precision_env = env.get("ANALYSE_PRAEZISION", "auto").strip().lower()
        if precision_env == "auto":
            precision: Precision = "fp32"
            if device.startswith("cuda"):
                precision = "bf16" if torch.cuda.is_bf16_supported() else "fp16"
        elif precision_env in ("fp32", "fp16", "bf16"):
            precision = precision_env  # type: ignore[assignment]
        else:
            raise RuntimeConfigError("ANALYSE_PRAEZISION")
        if not device.startswith("cuda") and precision != "fp32":
            raise RuntimeConfigError("ANALYSE_PRAEZISION")
        threads = int(env["ANALYSE_THREADS"]) if env.get("ANALYSE_THREADS") else None
        fraction = float(env["ANALYSE_GPU_SPEICHER"]) if env.get("ANALYSE_GPU_SPEICHER") else None
        if fraction is not None and not 0.05 <= fraction <= 1.0:
            raise RuntimeConfigError("ANALYSE_GPU_SPEICHER")
        kind = "cuda" if device.startswith("cuda") else "cpu"
        return cls(device, precision, threads, fraction, dict(BATCH_SIZES[kind]))

    def apply(self) -> None:
        """Setzt Threadzahl und Speichergrenze für den Prozess."""
        if self.threads:
            torch.set_num_threads(self.threads)
        if self.is_cuda:
            torch.backends.cuda.matmul.allow_tf32 = False
            if self.gpu_memory_fraction:
                torch.cuda.set_per_process_memory_fraction(self.gpu_memory_fraction, self.device)

    def batch(self, kind: str) -> int:
        return int(self.batch_sizes.get(kind, 1))

    @contextlib.contextmanager
    def autocast(self) -> Iterator[None]:
        """Gemischte Genauigkeit auf der GPU, volle Genauigkeit auf der CPU."""
        if self.is_cuda and self.precision != "fp32":
            with torch.autocast("cuda", dtype=self.dtype):
                yield
        else:
            yield

    def describe(self) -> str:
        if self.is_cuda:
            index = torch.device(self.device).index or 0
            return f"{torch.cuda.get_device_name(index)} ({self.precision})"
        memory = memory_gb()
        size = f", {memory} GB" if memory else ""
        return f"cpu {cpu_name()} ({torch.get_num_threads()} Threads{size})"


def cpu_name() -> str:
    """Bezeichnung des Prozessors für Berichte, unter Linux aus /proc/cpuinfo."""
    with contextlib.suppress(OSError):
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def memory_gb() -> int | None:
    """Arbeitsspeicher des Rechners in ganzen Gigabyte, sofern das System ihn nennt."""
    try:
        return round(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1024**3)
    except (ValueError, OSError, AttributeError):
        return None
