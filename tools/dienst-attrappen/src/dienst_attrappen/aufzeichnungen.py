"""Antworten von GBIF, GloBI und EoL aus Aufzeichnungen, mit Schaltern für Fehlerfälle."""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

DATEN = Path(__file__).parent / "daten"
GLOBI_SPALTEN = [
    "source_taxon_name",
    "interaction_type",
    "target_taxon_name",
    "target_taxon_path",
    "study_citation",
    "study_source_citation",
    "study_doi",
]
GLOBI_TYPEN = {"pollinatedBy", "visitedBy", "eatenBy", "hasParasite"}


def kurzname(name: str) -> str:
    """Dateiname aus einem wissenschaftlichen Namen, etwa bellis-perennis."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _datei(pfad: str) -> Any | None:
    datei = DATEN / pfad
    return json.loads(datei.read_text("utf-8")) if datei.is_file() else None


@dataclass
class Dienste:
    """Antwortet wie GBIF, GloBI und EoL.

    `aus` schaltet Hosts ab (Verbindungsfehler), `status` liefert je Host einen festen
    Statuscode, `fehler_vorab` je Host so viele Antworten mit 503, bevor die echte
    Antwort kommt, und `verzoegerung` hält jede Antwort an."""

    aus: set[str] = field(default_factory=set)
    status: dict[str, int] = field(default_factory=dict)
    fehler_vorab: Counter[str] = field(default_factory=Counter)
    verzoegerung: float = 0.0
    anfragen: list[httpx.Request] = field(default_factory=list)
    gleichzeitig: Counter[str] = field(default_factory=Counter)
    hoechstens: Counter[str] = field(default_factory=Counter)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.antwort)

    async def antwort(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        self.anfragen.append(request)
        self.gleichzeitig[host] += 1
        self.hoechstens[host] = max(self.hoechstens[host], self.gleichzeitig[host])
        try:
            if self.verzoegerung:
                await asyncio.sleep(self.verzoegerung)
            if host in self.aus:
                raise httpx.ConnectError("abgeschaltet", request=request)
            if self.fehler_vorab[host] > 0:
                self.fehler_vorab[host] -= 1
                return httpx.Response(503, headers={"retry-after": "0"})
            if host in self.status:
                return httpx.Response(self.status[host])
            return self._inhalt(request)
        finally:
            self.gleichzeitig[host] -= 1

    def _inhalt(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        pfad = request.url.path
        p = request.url.params
        if host == "api.gbif.org":
            return self._gbif(pfad, p)
        if host == "api.globalbioticinteractions.org" and pfad == "/interaction":
            art = p.get("interactionType", "")
            if art not in GLOBI_TYPEN:
                return httpx.Response(500, text="unsupported interaction type")
            daten = _datei(f"globi/{kurzname(p.get('sourceTaxon', ''))}-{art}.json")
            return httpx.Response(200, json=daten or {"columns": GLOBI_SPALTEN, "data": []})
        if host == "eol.org":
            if pfad == "/api/search/1.0.json":
                daten = _datei(f"eol/suche-{kurzname(p.get('q', ''))}.json")
                return httpx.Response(200, json=daten or {"totalResults": 0, "results": []})
            treffer = re.fullmatch(r"/api/pages/1\.0/(\d+)\.json", pfad)
            if treffer:
                daten = _datei(f"eol/seite-{treffer[1]}.json")
                return httpx.Response(200, json=daten) if daten else httpx.Response(404)
        return httpx.Response(404, json={"fehler": "keine Aufzeichnung"})

    @staticmethod
    def _gbif(pfad: str, p: httpx.QueryParams) -> httpx.Response:
        if pfad == "/v1/species/match":
            daten = _datei(f"gbif/match-{kurzname(p.get('name', ''))}.json")
            return httpx.Response(200, json=daten or _datei("gbif/match-unbekannt.json"))
        treffer = re.fullmatch(
            r"/v1/species/(\d+)(?:/(vernacularNames|iucnRedListCategory))?", pfad
        )
        if treffer is None:
            return httpx.Response(404)
        schluessel, teil = treffer[1], treffer[2]
        if teil == "vernacularNames":
            daten = _datei(f"gbif/volksnamen-{schluessel}.json")
            leer = {"offset": 0, "limit": 500, "endOfRecords": True, "results": []}
            return httpx.Response(200, json=daten or leer)
        if teil == "iucnRedListCategory":
            daten = _datei(f"gbif/iucn-{schluessel}.json")
            return httpx.Response(200, json=daten) if daten else httpx.Response(204)
        daten = _datei(f"gbif/art-{schluessel}.json")
        return httpx.Response(200, json=daten) if daten else httpx.Response(404)

    def hosts(self) -> list[str]:
        return [a.url.host for a in self.anfragen]
