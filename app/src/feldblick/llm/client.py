"""Client für OpenAI-kompatible Endpunkte (`/v1/chat/completions`, `/v1/embeddings`).

Der Client nutzt nur httpx. Er begrenzt gleichzeitige Aufrufe (`LLM_MAX_CONCURRENCY`),
setzt Zeitgrenzen (`LLM_TIMEOUT_SECONDS`), prüft vor jedem Aufruf Kontextlänge und
Tokenbudget und übersetzt Fehler des Endpunkts in die Fehlerklassen der Anwendung.
Strukturierte Ausgaben fordert er über ein JSON-Schema an, prüft sie mit Pydantic und
versucht es bei einer ungültigen Antwort genau ein zweites Mal.

Inhalte von Anfragen und Antworten erscheinen nie im Protokoll, nur Größen und Zeiten.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
import weakref
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Self

import httpx
from pydantic import BaseModel, ValidationError

from feldblick import __version__
from feldblick.config import Settings
from feldblick.errors import (
    ModelContextTooLongError,
    ModelEndpointError,
    ModelInvalidResponseError,
    ModelStreamAbortedError,
    ModelTimeoutError,
    ModelUnavailableError,
    StructuredOutputError,
    TokenBudgetError,
)
from feldblick.logs import get_logger

log = get_logger("feldblick.sprachmodell")

# Tests und Demo setzen hier den Simulator ein. Ohne Eintrag gilt der Standard von httpx.
TRANSPORT: httpx.AsyncBaseTransport | None = None
CHARS_PER_TOKEN = 3.0
TOKENS_PER_MESSAGE = 4
REPAIR_PROMPT = (
    "Die letzte Antwort war kein gültiges JSON nach dem vorgegebenen Schema ({error}). "
    "Antworte noch einmal, nur mit einem JSON-Objekt nach dem Schema."
)

_LIMITS: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[tuple[str, int], asyncio.Semaphore]
] = weakref.WeakKeyDictionary()


def _semaphore(base_url: str, limit: int) -> asyncio.Semaphore:
    limits = _LIMITS.setdefault(asyncio.get_running_loop(), {})
    return limits.setdefault((base_url, limit), asyncio.Semaphore(limit))


def estimate_tokens(messages: list[dict[str, str]]) -> int:
    """Vorsichtige Schätzung der Tokens einer Anfrage aus der Zahl der Zeichen.

    Für deutsche Texte liegen gängige Tokenizer bei drei bis vier Zeichen je Token,
    die Schätzung nimmt drei."""
    chars = sum(len(m.get("content", "")) for m in messages)
    return math.ceil(chars / CHARS_PER_TOKEN) + TOKENS_PER_MESSAGE * len(messages)


@dataclass
class TokenBudget:
    """Obergrenze für die Tokens eines Laufs, etwa einer Beschreibung."""

    limit: int
    used: int = 0

    def check(self, needed: int) -> None:
        if self.used + needed > self.limit:
            raise TokenBudgetError()

    def record(self, tokens: int) -> None:
        self.used += tokens

    @property
    def remaining(self) -> int:
        return max(self.limit - self.used, 0)


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int
    completion_tokens: int
    estimated: bool = False

    @property
    def total(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass(frozen=True)
class ChatResult:
    text: str
    model: str
    finish_reason: str | None
    usage: Usage
    seconds: float


@dataclass(frozen=True)
class Structured[T: BaseModel]:
    value: T
    attempts: int
    results: list[ChatResult] = field(default_factory=list)


def json_schema_format(name: str, model: type[BaseModel]) -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {"name": name, "strict": True, "schema": model.model_json_schema()},
    }


def _strip_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.split("\n", 1)[1] if "\n" in stripped else ""
        stripped = stripped.rsplit("```", 1)[0]
    return stripped.strip()


def _usage(body: dict[str, Any], messages: list[dict[str, str]], text: str) -> Usage:
    raw = body.get("usage") or {}
    if "prompt_tokens" in raw and "completion_tokens" in raw:
        return Usage(int(raw["prompt_tokens"]), int(raw["completion_tokens"]))
    return Usage(estimate_tokens(messages), math.ceil(len(text) / CHARS_PER_TOKEN), estimated=True)


class LlmClient:
    """Asynchroner Client, als Kontextmanager zu verwenden."""

    def __init__(
        self,
        settings: Settings,
        *,
        budget: TokenBudget | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.budget = budget
        headers = {"user-agent": f"Feldblick/{__version__}"}
        if settings.llm_api_key is not None:
            headers["authorization"] = f"Bearer {settings.llm_api_key.get_secret_value()}"
        self._http = httpx.AsyncClient(
            base_url=settings.llm_base_url.rstrip("/") + "/",
            timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=10.0),
            transport=transport or TRANSPORT,
            headers=headers,
            follow_redirects=False,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self._http.aclose()

    # --- Prüfungen vor dem Aufruf -------------------------------------------------

    def _guard(self, messages: list[dict[str, str]], max_tokens: int) -> int:
        prompt = estimate_tokens(messages)
        if prompt + max_tokens > self.settings.llm_context_tokens:
            raise ModelContextTooLongError()
        if self.budget is not None:
            self.budget.check(prompt + max_tokens)
        return prompt

    def _body(
        self,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        seed: int | None,
        response_format: dict[str, Any] | None,
        stream: bool,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": stream,
        }
        if seed is not None:
            body["seed"] = seed
        if response_format is not None:
            body["response_format"] = response_format
        if stream:
            body["stream_options"] = {"include_usage": True}
        return body

    @staticmethod
    def _raise_for(response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        text = response.text.lower()
        if response.status_code in (400, 413) and ("context" in text or "too long" in text):
            raise ModelContextTooLongError()
        if response.status_code in (502, 503):
            raise ModelUnavailableError()
        raise ModelEndpointError()

    # --- Aufrufe -------------------------------------------------------------------

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        seed: int | None = 0,
        response_format: dict[str, Any] | None = None,
    ) -> ChatResult:
        """Eine Antwort ohne Streaming."""
        self._guard(messages, max_tokens)
        body = self._body(messages, max_tokens, temperature, seed, response_format, False)
        start = time.perf_counter()
        async with _semaphore(self.settings.llm_base_url, self.settings.llm_max_concurrency):
            try:
                # Gesamtdauer begrenzt, die Zeitgrenzen von httpx gelten je Lesevorgang.
                async with asyncio.timeout(self.settings.llm_timeout_seconds):
                    response = await self._http.post("chat/completions", json=body)
            except (httpx.TimeoutException, TimeoutError):
                raise ModelTimeoutError() from None
            except httpx.TransportError:
                raise ModelUnavailableError() from None
        self._raise_for(response)
        try:
            data = response.json()
            choice = data["choices"][0]
            text = choice["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError):
            raise ModelInvalidResponseError() from None
        usage = _usage(data, messages, text)
        if self.budget is not None:
            self.budget.record(usage.total)
        seconds = time.perf_counter() - start
        log.info(
            "sprachmodell_antwort",
            extra={"tokens": usage.total, "sekunden": round(seconds, 2), "zeichen": len(text)},
        )
        return ChatResult(
            text=text,
            model=str(data.get("model") or self.settings.llm_model),
            finish_reason=choice.get("finish_reason"),
            usage=usage,
            seconds=seconds,
        )

    async def stream(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        seed: int | None = 0,
    ) -> AsyncIterator[str]:
        """Liefert die Antwort in Teilen, sobald der Endpunkt sie sendet."""
        self._guard(messages, max_tokens)
        body = self._body(messages, max_tokens, temperature, seed, None, True)
        parts: list[str] = []
        usage: Usage | None = None
        done = False
        async with _semaphore(self.settings.llm_base_url, self.settings.llm_max_concurrency):
            try:
                async with self._http.stream("POST", "chat/completions", json=body) as response:
                    if response.status_code >= 400:
                        await response.aread()
                        self._raise_for(response)
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            done = True
                            break
                        try:
                            chunk = json.loads(payload)
                        except ValueError:
                            raise ModelInvalidResponseError() from None
                        if chunk.get("usage"):
                            usage = _usage(chunk, messages, "")
                        for choice in chunk.get("choices") or []:
                            piece = (choice.get("delta") or {}).get("content")
                            if piece:
                                parts.append(piece)
                                yield piece
            except httpx.TimeoutException:
                raise ModelTimeoutError() from None
            except httpx.TransportError:
                raise ModelStreamAbortedError() from None
        if not done:
            raise ModelStreamAbortedError()
        if self.budget is not None:
            text = "".join(parts)
            self.budget.record((usage or _usage({}, messages, text)).total)

    async def structured[T: BaseModel](
        self,
        messages: list[dict[str, str]],
        model: type[T],
        *,
        name: str,
        max_tokens: int = 2048,
        seed: int | None = 0,
    ) -> Structured[T]:
        """Antwort nach JSON-Schema, mit Pydantic geprüft, mit genau einem zweiten Versuch."""
        response_format = json_schema_format(name, model)
        conversation = list(messages)
        results: list[ChatResult] = []
        for attempt in (1, 2):
            result = await self.chat(
                conversation, max_tokens=max_tokens, seed=seed, response_format=response_format
            )
            results.append(result)
            try:
                value = model.model_validate(json.loads(_strip_fences(result.text)))
            except (ValueError, ValidationError) as exc:
                reason = "kein JSON" if isinstance(exc, json.JSONDecodeError) else "Schema verletzt"
                log.info("sprachmodell_struktur_ungueltig", extra={"versuch": attempt})
                conversation = [
                    *messages,
                    {"role": "assistant", "content": result.text},
                    {"role": "user", "content": REPAIR_PROMPT.format(error=reason)},
                ]
                continue
            return Structured(value=value, attempts=attempt, results=results)
        raise StructuredOutputError()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Einbettungen über `/v1/embeddings`, nur mit `LLM_EMBEDDING_MODEL`."""
        if not self.settings.llm_embedding_model:
            raise ModelUnavailableError()
        async with _semaphore(self.settings.llm_base_url, self.settings.llm_max_concurrency):
            try:
                response = await self._http.post(
                    "embeddings", json={"model": self.settings.llm_embedding_model, "input": texts}
                )
            except httpx.TimeoutException:
                raise ModelTimeoutError() from None
            except httpx.TransportError:
                raise ModelUnavailableError() from None
        self._raise_for(response)
        try:
            rows = sorted(response.json()["data"], key=lambda r: r["index"])
            return [[float(v) for v in row["embedding"]] for row in rows]
        except (ValueError, KeyError, TypeError):
            raise ModelInvalidResponseError() from None
