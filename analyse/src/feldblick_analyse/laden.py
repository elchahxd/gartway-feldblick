"""Lädt Modellgewichte nach der Sperrdatei und prüft jede Datei mit SHA-256.

Gleicher Ablauf wie `deploy/modelle-laden.sh`, aber ohne curl, damit er im Abbild des
Analyse-Workers läuft. Eine Datei entsteht zuerst mit der Endung `.teil` und wird erst nach
passender Prüfsumme umbenannt. Vorhandene, passende Dateien bleiben unberührt. Modelle mit
Zugang "token" werden nur mit `HF_TOKEN` geladen, der Schlüssel geht nur an die Modellquelle.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from pathlib import Path

import httpx

from feldblick_analyse import lock

QUELLE = "https://huggingface.co"
BLOCK = 4 * 1024 * 1024


def _fetch(http: httpx.Client, url: str, target: Path, expected: str, token: str | None) -> bool:
    partial = target.with_name(target.name + ".teil")
    headers = {"authorization": f"Bearer {token}"} if token else {}
    digest = hashlib.sha256()
    with http.stream("GET", url, headers=headers) as response:
        if response.status_code != 200:
            return False
        with partial.open("wb") as handle:
            for chunk in response.iter_bytes(BLOCK):
                handle.write(chunk)
                digest.update(chunk)
    if digest.hexdigest() != expected:
        partial.unlink(missing_ok=True)
        return False
    partial.replace(target)
    return True


def load(
    root: Path,
    entries: Iterable[lock.LockedFile],
    *,
    only: Iterable[str] = (),
    selected: Iterable[str] = (),
    source: str = QUELLE,
    token: str | None = None,
    report: Callable[[str], None] = print,
    transport: httpx.BaseTransport | None = None,
) -> list[str]:
    """Lädt fehlende Dateien und liefert die Probleme. Leer heißt: alle ladbaren Dateien
    liegen wie gesperrt vor. `selected` nennt Modelle mit Zugang "auswahl", die zusätzlich zur
    Grundausstattung geladen werden, etwa das bevorzugte Modell eines Workers mit GPU."""
    wanted = set(only)
    chosen = wanted | set(selected)
    problems: list[str] = []
    present = loaded = skipped = 0
    timeout = httpx.Timeout(300.0, connect=30.0)
    with httpx.Client(timeout=timeout, follow_redirects=True, transport=transport) as http:
        for entry in entries:
            if wanted and entry.model not in wanted:
                continue
            if entry.access == "auswahl" and entry.model not in chosen:
                # Wie im Skript: Modelle mit Zugang "auswahl" nur, wenn sie genannt sind.
                continue
            target = root / entry.folder / entry.path
            if target.is_file() and lock.sha256_file(target) == entry.sha256:
                present += 1
                continue
            if entry.access == "token" and not token:
                # Wie im Skript: ein geschütztes Modell fehlt dann, der Worker nutzt die übrigen.
                report(f"{entry.model}: übersprungen, HF_TOKEN fehlt")
                skipped += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            report(f"{entry.model}: lade {entry.path}")
            url = f"{source}/{entry.source}/resolve/{entry.revision}/{entry.path}"
            secret = token if entry.access == "token" else None
            if _fetch(http, url, target, entry.sha256, secret):
                loaded += 1
            else:
                problems.append(f"{entry.model}: {entry.path} nicht geladen oder Prüfsumme falsch")
    # Auch ohne Download soll das Protokoll zeigen, dass die vorhandenen Dateien geprüft sind.
    # Gezählt werden Dateien der Sperrdatei, nicht Modelle.
    report(
        f"Modelldateien mit SHA-256 geprüft: {loaded} neu geladen, {present} schon vorhanden, "
        f"{skipped} übersprungen, {len(problems)} fehlerhaft"
    )
    return problems
