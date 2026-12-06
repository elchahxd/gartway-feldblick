"""Bilder eines Prüfsatzes nach seinem Manifest laden.

`pruefsaetze bauen` stellt einen Satz neu aus den Quellen zusammen. Auf einem anderen Rechner,
etwa für das Messpaket, soll aber genau derselbe Satz entstehen. Diese Funktion liest dafür das
Manifest im Repository und lädt jede Datei von ihrer `media_url`. Liegt die Datei in einem
ZIP-Archiv, liest sie nur diesen Eintrag über HTTP-Range-Anfragen. Jede Datei muss die
Prüfsumme aus dem Manifest haben, sonst gilt sie als fehlend.
"""

from __future__ import annotations

import asyncio
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import httpx

from feldblick.external import USER_AGENT
from feldblick.validation import fetch
from feldblick.validation import manifest as manifest_module
from feldblick.validation.manifest import Entry

PARALLEL = 8


@dataclass
class Ergebnis:
    slug: str
    vorhanden: int = 0
    geladen: int = 0
    fehlend: list[str] = field(default_factory=list)


def _im_archiv(url: str) -> bool:
    pfad = PurePosixPath(httpx.URL(url).path)
    return pfad.suffix == ".zip" or (pfad.name == "content" and pfad.parent.suffix == ".zip")


def _aus_archiv(url: str, eintraege: list[tuple[Entry, Path]], ergebnis: Ergebnis) -> None:
    """Liest die Einträge aus einem entfernten ZIP-Archiv. Gesucht wird nach Dateiname."""
    with httpx.Client(timeout=fetch.TIMEOUT, headers={"user-agent": USER_AGENT}) as http:
        archiv = zipfile.ZipFile(fetch.RemoteZip(url, http))
        namen: dict[str, zipfile.ZipInfo] = {}
        for datei in archiv.infolist():
            if not datei.is_dir() and not datei.filename.startswith("__MACOSX"):
                namen.setdefault(PurePosixPath(datei.filename).name, datei)
        for eintrag, ziel in eintraege:
            name = f"{eintrag.external_id}{PurePosixPath(eintrag.file or '').suffix}"
            info = namen.get(name) or namen.get(PurePosixPath(eintrag.file or "").name)
            if info is None:
                ergebnis.fehlend.append(eintrag.id)
                continue
            ziel.parent.mkdir(parents=True, exist_ok=True)
            teil = ziel.with_name(ziel.name + ".teil")
            teil.write_bytes(archiv.read(info))
            if fetch.sha256_file(teil) != eintrag.sha256:
                teil.unlink()
                ergebnis.fehlend.append(eintrag.id)
                continue
            teil.replace(ziel)
            ergebnis.geladen += 1


async def holen(manifest_pfad: Path, daten: Path, log: Callable[[str], None] = print) -> Ergebnis:
    """Lädt die fehlenden Dateien eines Satzes nach `daten/<slug>/`."""
    satz = manifest_module.read(manifest_pfad)
    ordner = daten / satz.slug
    ergebnis = Ergebnis(satz.slug)
    offen: list[tuple[Entry, Path]] = []
    for eintrag in satz.entries:
        if eintrag.file is None:
            continue
        ziel = ordner / eintrag.file
        if await asyncio.to_thread(fetch.existing, ziel, eintrag.sha256):
            ergebnis.vorhanden += 1
        elif eintrag.media_url is None:
            ergebnis.fehlend.append(eintrag.id)
        else:
            offen.append((eintrag, ziel))
    archive: dict[str, list[tuple[Entry, Path]]] = {}
    einzeln: list[tuple[Entry, Path]] = []
    for eintrag, ziel in offen:
        url = str(eintrag.media_url)
        if _im_archiv(url):
            archive.setdefault(url, []).append((eintrag, ziel))
        else:
            einzeln.append((eintrag, ziel))
    if offen:
        log(f"{satz.slug}: {len(offen)} Dateien zu laden")
    for url, eintraege in archive.items():
        await asyncio.to_thread(_aus_archiv, url, eintraege, ergebnis)
    grenze = asyncio.Semaphore(PARALLEL)

    async def laden(http: httpx.AsyncClient, eintrag: Entry, ziel: Path) -> None:
        async with grenze:
            try:
                await fetch.download(http, str(eintrag.media_url), ziel, eintrag.sha256)
            except (httpx.HTTPError, ValueError, OSError):
                ergebnis.fehlend.append(eintrag.id)
                return
            ergebnis.geladen += 1

    if einzeln:
        async with fetch.client() as http:
            await asyncio.gather(*(laden(http, e, z) for e, z in einzeln))
    return ergebnis
