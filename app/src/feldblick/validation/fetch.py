"""Herunterladen für Prüfsätze: begrenzt je Host, fortsetzbar und mit Prüfsumme.

Dateien entstehen zuerst mit der Endung `.teil` und werden erst nach vollständigem Empfang
umbenannt. Ein Abbruch hinterlässt so keine halbe Datei unter dem endgültigen Namen. Ein
erneuter Lauf überspringt vorhandene Dateien.

`RemoteZip` liest einzelne Einträge großer ZIP-Archive über HTTP-Range-Anfragen, ohne das
ganze Archiv zu laden.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
from pathlib import Path

import httpx

from feldblick.external import USER_AGENT
from feldblick.external.transport import HOST_LIMITS, ControlledTransport, HostLimit

TIMEOUT = httpx.Timeout(120.0, connect=20.0)
CHUNK = 1024 * 1024
BLOCK = 4 * 1024 * 1024

# Höflich unter den Grenzen der Quellen der Prüfsätze.
HOST_LIMITS.update(
    {
        "inaturalist-open-data.s3.amazonaws.com": HostLimit(concurrent=4, interval_seconds=0.1),
        "zenodo.org": HostLimit(concurrent=2, interval_seconds=0.5),
        "dataverse.nl": HostLimit(concurrent=2, interval_seconds=0.5),
        "commons.wikimedia.org": HostLimit(concurrent=1, interval_seconds=0.5),
        "upload.wikimedia.org": HostLimit(concurrent=2, interval_seconds=0.3),
    }
)


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=ControlledTransport(httpx.AsyncHTTPTransport()),
        timeout=TIMEOUT,
        follow_redirects=True,
        headers={"user-agent": USER_AGENT},
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def existing(target: Path, expected: str | None) -> str | None:
    """Prüfsumme einer vorhandenen, passenden Datei. Eine falsche Datei wird gelöscht."""
    if target.exists():
        found = sha256_file(target)
        if expected is None or found == expected:
            return found
        target.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    return None


async def download(
    http: httpx.AsyncClient, url: str, target: Path, expected: str | None = None
) -> str:
    """Lädt `url` nach `target` und liefert den SHA-256. Vorhandene Dateien bleiben."""
    found = await asyncio.to_thread(existing, target, expected)
    if found is not None:
        return found
    partial = target.with_name(target.name + ".teil")
    digest = hashlib.sha256()
    async with http.stream("GET", url) as response:
        response.raise_for_status()
        with partial.open("wb") as handle:
            async for chunk in response.aiter_bytes(CHUNK):
                handle.write(chunk)
                digest.update(chunk)
    found = digest.hexdigest()
    if expected is not None and found != expected:
        partial.unlink(missing_ok=True)
        raise ValueError(f"Prüfsumme stimmt nicht für {url}")
    partial.replace(target)
    return found


class RemoteZip(io.RawIOBase):
    """Lesbare und suchbare Datei über HTTP-Range-Anfragen mit Blockzwischenspeicher."""

    def __init__(self, url: str, http: httpx.Client) -> None:
        self.url = url
        self.http = http
        head = http.head(url, follow_redirects=True)
        head.raise_for_status()
        self.size = int(head.headers["content-length"])
        self.position = 0
        self.blocks: dict[int, bytes] = {}
        self.requests = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            self.position = offset
        elif whence == io.SEEK_CUR:
            self.position += offset
        else:
            self.position = self.size + offset
        return self.position

    def _block(self, index: int) -> bytes:
        if index not in self.blocks:
            start = index * BLOCK
            end = min(start + BLOCK, self.size) - 1
            response = self.http.get(
                self.url, headers={"range": f"bytes={start}-{end}"}, follow_redirects=True
            )
            if response.status_code != 206:
                raise OSError(f"Range-Anfrage abgelehnt: {response.status_code}")
            self.requests += 1
            if len(self.blocks) > 16:
                self.blocks.pop(next(iter(self.blocks)))
            self.blocks[index] = response.content
        return self.blocks[index]

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            size = self.size - self.position
        size = max(0, min(size, self.size - self.position))
        parts: list[bytes] = []
        while size > 0:
            index, offset = divmod(self.position, BLOCK)
            block = self._block(index)
            piece = block[offset : offset + size]
            if not piece:
                break
            parts.append(piece)
            self.position += len(piece)
            size -= len(piece)
        return b"".join(parts)

    def readinto(self, buffer: bytearray | memoryview) -> int:  # type: ignore[override]
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)
