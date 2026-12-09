"""Hilfen für Tests der Warteschlange und der Worker."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import FastAPI

from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.db.models import Job, Queue
from feldblick.jobs import queue
from feldblick_protokoll import Capabilities, CaptureKindPayload, ModelRef, ResultEnvelope
from feldblick_protokoll.client import WorkerClient

from .bilder import jpeg_mit_exif
from .hilfen import client_fuer

TOKEN = "fbw_" + "t" * 43
GLEICHVERTEILT = {k: 0.2 for k in ("CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL")}


@dataclass
class Anlage:
    app: FastAPI
    settings: Settings
    kopf: dict[str, str]
    projekt_id: uuid.UUID
    transport: httpx.AsyncBaseTransport

    def worker(
        self,
        worker_id: str = "w1",
        *,
        queues: tuple[str, ...] = ("CPU",),
        token: str = TOKEN,
        transport: httpx.AsyncBaseTransport | None = None,
        device: str = "cpu",
    ) -> WorkerClient:
        caps = Capabilities(
            worker_id=worker_id,
            queues=list(queues),  # type: ignore[arg-type]
            kinds=["capture_kind", "species"],
            models={"siglip2-test": "abc"},
            device=device,
            code_version="test",
        )
        return WorkerClient("https://test", token, caps, transport=transport or self.transport)


def ergebnis(
    worker_id: str,
    scores: dict[str, float] | None = None,
    *,
    seed: int = 0,
    gpu_seconds: float = 0.0,
) -> ResultEnvelope:
    return ResultEnvelope(
        worker_id=worker_id,
        model=ModelRef(name="siglip2-test", revision="abc"),
        params={"prompts": "v1"},
        seed=seed,
        code_version="test",
        device="cpu",
        runtime_seconds=0.2,
        gpu_seconds=gpu_seconds,
        payload=CaptureKindPayload(
            scores=scores or {**GLEICHVERTEILT},  # type: ignore[arg-type]
            prompt_set="v1",
        ),
    )


async def auftraege(anlage: Anlage, anzahl: int, **werte: Any) -> list[uuid.UUID]:
    async with db_session.session_scope() as db:
        jobs = [
            await queue.enqueue(
                db,
                queue=werte.get("queue", Queue.CPU),
                kind=werte.get("kind", "capture_kind"),
                project_id=anlage.projekt_id,
                priority=werte.get("priority", 100),
            )
            for _ in range(anzahl)
        ]
        return [j.id for j in jobs]


async def zustand(job_id: uuid.UUID | str) -> Job:
    async with db_session.session_scope() as db:
        job = await db.get(Job, uuid.UUID(str(job_id)))
        assert job is not None
        return job


async def foto_hochladen(anlage: Anlage) -> str:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", ("wiese.jpg", jpeg_mit_exif()))],
            headers=anlage.kopf,
        )
    assert antwort.status_code == 201, antwort.text
    return str(antwort.json()["results"][0]["photo_id"])
