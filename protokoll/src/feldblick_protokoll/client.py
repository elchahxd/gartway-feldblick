"""HTTP-Client des Worker-Protokolls für den Analyse-Worker und den Simulator."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from types import TracebackType
from typing import Any

import httpx

from feldblick_protokoll.messages import (
    PROTOKOLL_VERSION,
    Capabilities,
    ClaimedJob,
    ClaimRequest,
    Failure,
    Heartbeat,
    HeartbeatReply,
    IdleReport,
    InputFile,
    ResultEnvelope,
    SubmitReply,
)

PREFIX = "/api/intern/v1/worker"

# Drosselt die Anwendung oder ist sie kurz überlastet, wartet der Worker die genannte Zeit und
# fragt erneut. Ohne diese Geduld verlöre er einen fertig gerechneten Auftrag, der dann bis zum
# Ablauf seiner Frist liegen bliebe.
RETRY_STATUS = frozenset({429, 503})
ATTEMPTS = 5
LONGEST_WAIT = 60.0


def retry_wait(response: httpx.Response, attempt: int) -> float:
    """Wartezeit vor dem nächsten Versuch, aus `Retry-After` oder wachsend mit dem Versuch."""
    try:
        wait = float(response.headers["retry-after"])
    except (KeyError, ValueError):
        wait = 2.0**attempt
    return min(max(wait, 0.5), LONGEST_WAIT)


class ProtocolError(Exception):
    """Antwort der Anwendung mit Fehlerstatus. `code` stammt aus der Fehlerstruktur."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(f"{status} {code}")
        self.status = status
        self.code = code


def _error(response: httpx.Response) -> ProtocolError:
    code = "unbekannt"
    try:
        body: Any = response.json()
        code = str(body.get("error", {}).get("code", code))
    except ValueError:
        pass
    return ProtocolError(response.status_code, code)


class WorkerClient:
    """Spricht mit der Anwendung. Das Token geht nur als Bearer-Kopfzeile hinaus."""

    def __init__(
        self,
        base_url: str,
        token: str,
        capabilities: Capabilities,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.capabilities = capabilities
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={
                "Authorization": f"Bearer {token}",
                "User-Agent": f"feldblick-worker/{PROTOKOLL_VERSION}",
            },
            transport=transport,
            timeout=timeout,
        )

    async def __aenter__(self) -> WorkerClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()

    async def close(self) -> None:
        await self._http.aclose()

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """Eine Anfrage, bei Drosselung oder Überlast bis zu `ATTEMPTS` Mal."""
        for attempt in range(ATTEMPTS - 1):
            response = await self._http.request(method, url, **kwargs)
            if response.status_code not in RETRY_STATUS:
                return response
            await asyncio.sleep(retry_wait(response, attempt))
        return await self._http.request(method, url, **kwargs)

    @asynccontextmanager
    async def _stream(self, url: str) -> AsyncIterator[httpx.Response]:
        """Wie `_request`, aber mit einer Antwort, die in Stücken gelesen wird."""
        for attempt in range(ATTEMPTS - 1):
            async with self._http.stream("GET", url) as response:
                if response.status_code not in RETRY_STATUS:
                    yield response
                    return
                await response.aread()
                wait = retry_wait(response, attempt)
            await asyncio.sleep(wait)
        async with self._http.stream("GET", url) as response:
            yield response

    @property
    def worker_id(self) -> str:
        return self.capabilities.worker_id

    async def claim(self, wait_seconds: float = 0) -> ClaimedJob | None:
        """Holt den nächsten passenden Auftrag oder None, wenn keiner ansteht."""
        request = ClaimRequest(capabilities=self.capabilities, wait_seconds=wait_seconds)
        response = await self._http.post(
            f"{PREFIX}/claim",
            content=request.model_dump_json(),
            headers={"content-type": "application/json"},
            timeout=wait_seconds + 30,
        )
        if response.status_code == 204:
            return None
        if response.status_code >= 400:
            raise _error(response)
        return ClaimedJob.model_validate(response.json())

    async def download(self, item: InputFile, folder: Path) -> Path:
        """Lädt eine Eingabe und prüft ihre Prüfsumme."""
        target = folder / item.name
        digest = hashlib.sha256()
        async with self._stream(item.url) as response:
            if response.status_code >= 400:
                await response.aread()
                raise _error(response)
            with target.open("wb") as sink:
                async for chunk in response.aiter_bytes():
                    digest.update(chunk)
                    sink.write(chunk)
        if digest.hexdigest() != item.sha256:
            target.unlink(missing_ok=True)
            raise ProtocolError(0, "pruefsumme")
        return target

    async def heartbeat(self, job_id: str, progress: float | None = None) -> HeartbeatReply:
        body = Heartbeat(worker_id=self.worker_id, progress=progress)
        response = await self._request(
            "POST",
            f"{PREFIX}/jobs/{job_id}/heartbeat",
            content=body.model_dump_json(),
            headers={"content-type": "application/json"},
        )
        if response.status_code >= 400:
            raise _error(response)
        return HeartbeatReply.model_validate(response.json())

    async def submit(
        self, job_id: str, result: ResultEnvelope, files: Mapping[str, Path | bytes]
    ) -> SubmitReply:
        """Liefert das Ergebnis mit den in `result.files` genannten Dateien als Multipart."""
        parts: list[tuple[str, tuple[str, bytes, str]]] = [
            ("result", ("result.json", result.model_dump_json().encode(), "application/json"))
        ]
        for name in result.files:
            content = files[name]
            data = content.read_bytes() if isinstance(content, Path) else content
            parts.append(("files", (name, data, "application/octet-stream")))
        response = await self._request("POST", f"{PREFIX}/jobs/{job_id}/result", files=parts)
        if response.status_code >= 400:
            raise _error(response)
        return SubmitReply.model_validate(response.json())

    async def report_idle(self, idle_seconds: float) -> None:
        body = IdleReport(worker_id=self.worker_id, idle_seconds=idle_seconds)
        response = await self._http.post(
            f"{PREFIX}/idle",
            content=body.model_dump_json(),
            headers={"content-type": "application/json"},
        )
        if response.status_code >= 400:
            raise _error(response)

    async def fail(self, job_id: str, failure: Failure) -> None:
        response = await self._request(
            "POST",
            f"{PREFIX}/jobs/{job_id}/failure",
            content=failure.model_dump_json(),
            headers={"content-type": "application/json"},
        )
        if response.status_code >= 400:
            raise _error(response)
