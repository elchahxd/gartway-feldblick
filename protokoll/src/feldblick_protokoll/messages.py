"""Nachrichten des Worker-Protokolls in Version 1.

Ablauf: Der Worker meldet seine Fähigkeiten und holt einen Auftrag ab (`claim`),
lädt die Eingaben über kurzlebige signierte Adressen, meldet Herzschläge und
liefert zum Schluss ein Ergebnis mit Dateien oder eine Fehlermeldung.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from feldblick_protokoll.payloads import AnalysisPayload

PROTOKOLL_VERSION = "1"

WorkerQueue = Literal["CPU", "GPU"]
ErrorClass = Literal["eingabe", "modell", "speicher", "zeitueberschreitung", "abbruch", "intern"]

WORKER_ID = r"^[A-Za-z0-9_.:-]{1,120}$"
FILE_NAME = r"^[a-z0-9][a-z0-9_.-]{0,79}$"


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Capabilities(Message):
    """Was ein Worker kann: Warteschlangen, Analysearten und Modelle mit Revision.

    Verlangt ein Auftrag ein bestimmtes Modell (`params.model`), erhält ihn nur ein
    Worker, der dieses Modell meldet. Ein Worker ohne Modellangabe nimmt jeden
    Auftrag seiner Analysearten an, so arbeitet der Simulator."""

    worker_id: str = Field(pattern=WORKER_ID)
    queues: list[WorkerQueue] = Field(min_length=1, max_length=2)
    kinds: list[str] = Field(min_length=1, max_length=20)
    models: dict[str, str] = Field(default_factory=dict, max_length=50)
    device: str = Field(min_length=1, max_length=120)
    code_version: str = Field(min_length=1, max_length=80)


class ClaimRequest(Message):
    protocol: str = PROTOKOLL_VERSION
    capabilities: Capabilities
    wait_seconds: float = Field(default=0, ge=0, le=25)


class InputFile(Message):
    """Eingabe eines Auftrags. `url` ist ein Pfad relativ zur Anwendung und kurz gültig."""

    name: str = Field(pattern=FILE_NAME)
    url: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    media_type: str
    size_bytes: int = Field(ge=0)


class ClaimedJob(Message):
    job_id: str
    kind: str
    queue: WorkerQueue
    params: dict[str, Any]
    seed: int
    attempt: int = Field(ge=1)
    lease_seconds: int = Field(ge=1)
    heartbeat_seconds: float = Field(gt=0)
    inputs: list[InputFile]
    context: dict[str, Any] = Field(default_factory=dict)


class Heartbeat(Message):
    worker_id: str = Field(pattern=WORKER_ID)
    progress: float | None = Field(default=None, ge=0, le=1)


class HeartbeatReply(Message):
    cancel: bool
    lease_seconds: int


class IdleReport(Message):
    """Meldung eines Workers, dass er seit `idle_seconds` keinen Auftrag erhalten hat.

    Ein Worker auf einer GPU-Instanz meldet sich so ab, bevor er die Instanz herunterfährt."""

    worker_id: str = Field(pattern=WORKER_ID)
    idle_seconds: float = Field(ge=0)


class Failure(Message):
    worker_id: str = Field(pattern=WORKER_ID)
    error_class: ErrorClass
    message: str = Field(max_length=500)
    retryable: bool = True


class ModelRef(Message):
    name: str = Field(min_length=1, max_length=200)
    revision: str = Field(min_length=1, max_length=80)


class ResultEnvelope(Message):
    """Ergebnis eines Auftrags mit allem, was für die Wiederholung nötig ist."""

    worker_id: str = Field(pattern=WORKER_ID)
    model: ModelRef
    params: dict[str, Any] = Field(default_factory=dict)
    seed: int
    code_version: str = Field(min_length=1, max_length=80)
    device: str = Field(min_length=1, max_length=120)
    runtime_seconds: float = Field(ge=0)
    gpu_seconds: float = Field(default=0, ge=0)
    payload: AnalysisPayload
    files: list[str] = Field(default_factory=list, max_length=50)


class SubmitReply(Message):
    status: Literal["uebernommen", "bereits_uebernommen"]
