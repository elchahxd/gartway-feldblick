"""Textgewinnung aus PDF-Dateien mit Seitennummern, in einem eigenen Prozess.

pypdf liest nur die Textinhalte der Seiten. Es führt weder JavaScript noch Formularaktionen
aus und öffnet keine eingebetteten Dateien. Der Kindprozess läuft ohne die Umgebung des
App-Workers und mit Grenzen für Speicher, Rechenzeit und Dauer. Eine präparierte Datei kann
so weder den Worker anhalten noch seinen Speicher füllen, und sie sieht keine Geheimnisse.

Aufruf im Kindprozess: `python -m feldblick.reports.extract <datei> <hoechstens_seiten>`.
Die Ausgabe ist JSON mit `seiten` (Text je Seite) oder `fehler` (Code).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

MAGIC = b"%PDF-"
MAX_PAGES = 1000
MAX_PAGE_CHARS = 20_000
MAX_TOTAL_CHARS = 4_000_000
MEMORY_BYTES = 1536 * 1024**2
CPU_SECONDS = 240
TIMEOUT_SECONDS = 300.0


class ExtractError(Exception):
    """Erwarteter Fehler einer Datei, mit kurzem Code für Oberfläche und Schnittstelle."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def is_pdf(head: bytes) -> bool:
    return head.startswith(MAGIC)


def read_pages(path: Path, max_pages: int) -> list[str]:
    """Text je Seite. Läuft im Kindprozess."""
    from pypdf import PdfReader

    with path.open("rb") as handle:
        if not is_pdf(handle.read(len(MAGIC))):
            raise ExtractError("kein_pdf")
    try:
        reader = PdfReader(path, strict=False)
        if reader.is_encrypted:
            raise ExtractError("pdf_verschluesselt")
        if len(reader.pages) > max_pages:
            raise ExtractError("zu_viele_seiten")
        pages: list[str] = []
        total = 0
        for page in reader.pages:
            text = (page.extract_text() or "")[:MAX_PAGE_CHARS]
            total += len(text)
            if total > MAX_TOTAL_CHARS:
                raise ExtractError("zu_viel_text")
            pages.append(text)
    except ExtractError:
        raise
    except MemoryError:
        raise ExtractError("pdf_zu_aufwendig") from None
    except Exception:
        # Fehler des Parsers bei kaputten oder präparierten Dateien sind vielfältig.
        raise ExtractError("pdf_unlesbar") from None
    return pages


def _limit() -> None:
    import resource

    for kind, limit in ((resource.RLIMIT_AS, MEMORY_BYTES), (resource.RLIMIT_CPU, CPU_SECONDS)):
        _, hard = resource.getrlimit(kind)
        value = limit if hard == resource.RLIM_INFINITY else min(limit, hard)
        resource.setrlimit(kind, (value, value))


def main(argv: list[str]) -> int:
    _limit()
    try:
        result: dict[str, object] = {"seiten": read_pages(Path(argv[0]), int(argv[1]))}
    except ExtractError as error:
        result = {"fehler": error.code}
    sys.stdout.write(json.dumps(result, ensure_ascii=False))
    return 0


async def extract(
    path: Path, *, max_pages: int = MAX_PAGES, seconds: float = TIMEOUT_SECONDS
) -> list[str]:
    """Text je Seite aus einem Kindprozess mit Grenzen."""
    environment = {"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8", "PYTHONUTF8": "1"}
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "feldblick.reports.extract",
        str(path),
        str(max_pages),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=environment,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), seconds)
    except TimeoutError:
        process.kill()
        await process.wait()
        raise ExtractError("pdf_zu_aufwendig") from None
    if process.returncode != 0:
        raise ExtractError("pdf_zu_aufwendig")
    try:
        data = json.loads(output)
    except ValueError:
        raise ExtractError("pdf_unlesbar") from None
    if "fehler" in data:
        raise ExtractError(str(data["fehler"]))
    return [str(page) for page in data["seiten"]]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
