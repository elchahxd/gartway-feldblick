"""Abfragen an die GBIF-API für Kandidatenlisten.

Genutzt werden die Facettensuche über Nachweise (häufigste Arten eines Gebiets) und
die Artseiten des GBIF Backbone mit Klassifikation und Volksnamen. Anfragen laufen
mit begrenzter Gleichzeitigkeit und wiederholen sich bei 429 und 5xx mit Pause.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

import httpx

from feldblick.external import USER_AGENT

API = "https://api.gbif.org/v1"
FACET_PAGE = 1000
RETRIES = 5


class GbifError(RuntimeError):
    """Die GBIF-API hat nicht wie erwartet geantwortet."""


@dataclass(frozen=True)
class SpeciesCount:
    key: int
    count: int


class GbifClient:
    def __init__(self, http: httpx.AsyncClient, *, parallel: int = 6) -> None:
        self._http = http
        self._limit = asyncio.Semaphore(parallel)

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        pause = 1.0
        for _ in range(RETRIES):
            async with self._limit:
                try:
                    response = await self._http.get(
                        f"{API}{path}", params=params, headers={"user-agent": USER_AGENT}
                    )
                except httpx.HTTPError:
                    response = None
            if response is not None and response.status_code == 200:
                return response.json()
            if response is not None and response.status_code not in (429, 500, 502, 503, 504):
                raise GbifError(f"{path}: {response.status_code}")
            await asyncio.sleep(pause)
            pause = min(pause * 2, 30)
        raise GbifError(f"{path}: keine Antwort")

    async def top_species(self, query: dict[str, Any], size: int) -> list[SpeciesCount]:
        """Arten mit den meisten Nachweisen für die Abfrage, absteigend sortiert."""
        found: list[SpeciesCount] = []
        offset = 0
        while len(found) < size:
            limit = min(FACET_PAGE, size - len(found))
            body = await self._get(
                "/occurrence/search",
                {
                    **query,
                    "limit": 0,
                    "facet": "speciesKey",
                    "facetLimit": limit,
                    "facetOffset": offset,
                },
            )
            counts = (body.get("facets") or [{}])[0].get("counts", [])
            found.extend(SpeciesCount(int(c["name"]), int(c["count"])) for c in counts)
            if len(counts) < limit:
                break
            offset += limit
        return found[:size]

    async def species(self, key: int) -> dict[str, Any]:
        result: dict[str, Any] = await self._get(f"/species/{key}")
        return result

    async def vernacular_names(self, key: int) -> list[dict[str, Any]]:
        body = await self._get(f"/species/{key}/vernacularNames", {"limit": 300})
        results: list[dict[str, Any]] = body.get("results", [])
        return results


def _spelling_key(name: str) -> str:
    """Schreibweise ohne Umlaute, so zählen „Löwenzahn“ und „Loewenzahn“ als ein Name."""
    folded = name.strip().casefold()
    for umlaut, ersatz in (("ä", "ae"), ("ö", "oe"), ("ü", "ue")):
        folded = folded.replace(umlaut, ersatz)
    return folded


# ß nach kurzem Vokal gehört zur Rechtschreibung vor 1996, etwa „Vergißmeinnicht“ oder „Walnuß“.
_OLD_SPELLING = re.compile(r"(?<!e)iß|nuß|luß|aß|(?<![a-zäöüß])roß", re.IGNORECASE)


# ae, oe und ue stehen in rein umschriebenen Namen für Umlaute, außer nach q und nach Vokalen
# wie in „Quecke“ oder „Feuer“. Eigennamen behalten ihre Schreibweise.
_TRANSLITERATION = re.compile(r"(?<![aeiouqAEIOUQ])(ae|oe|ue|Ae|Oe|Ue)(?![aeio])")
_UMLAUTS = {"ae": "ä", "oe": "ö", "ue": "ü", "Ae": "Ä", "Oe": "Ö", "Ue": "Ü"}
_PROPER_NAMES = ("Carmichael", "Hoelscher", "Loesel", "Oehlker")


# Schweizer Schreibung ohne ß in Wortstämmen, die in Pflanzennamen nach langem Vokal oder
# Doppellaut stehen, etwa „Weisse Zaunrübe“ oder „Gänsefuss“. Andere ss bleiben, wie in „Nuss“.
_SWISS = re.compile(r"(wei|gro|fu|sü|gei|strau)ss", re.IGNORECASE)


def eszett(name: str) -> str:
    """Setzt ß, wo ein Name der Schweizer Schreibung folgt."""
    return _SWISS.sub(lambda m: m.group(1) + "ß", name)


def restore_umlauts(name: str) -> str:
    """Setzt Umlaute in einem deutschen Namen, der nur in Umschrift vorliegt."""
    if not name.isascii():
        return name
    words = name.split(" ")
    return " ".join(
        word
        if word.startswith(_PROPER_NAMES)
        else _TRANSLITERATION.sub(lambda m: _UMLAUTS[m.group(1)], word)
        for word in words
    )


def _best_spelling(entries: list[dict[str, Any]], chosen: dict[str, Any]) -> dict[str, Any]:
    """Unter den Varianten desselben Namens die mit Umlauten und ß, sonst die gewählte."""
    key = _spelling_key(str(chosen["vernacularName"]))
    for entry in entries:
        name = str(entry["vernacularName"])
        if (
            _spelling_key(name) == key
            and any(z in name for z in "äöüÄÖÜß")
            and not _OLD_SPELLING.search(name)
        ):
            # Die Großschreibung am Anfang folgt dem gewählten Namen.
            first = str(chosen["vernacularName"]).strip()[:1]
            return {**entry, "vernacularName": first + name.strip()[1:]}
    return chosen


def pick_name(names: list[dict[str, Any]], language: str) -> tuple[str | None, str | None]:
    """Volksname einer Sprache: der bevorzugte, sonst der häufigste über die Quellen.

    Schreibvarianten mit und ohne Umlaute zählen zusammen, die Variante mit Umlauten und ß
    gewinnt. Liefert Name und Quelle."""
    entries = [n for n in names if n.get("language") == language and n.get("vernacularName")]
    if not entries:
        return None, None
    preferred = [n for n in entries if n.get("preferred")]
    if preferred:
        chosen = _best_spelling(entries, preferred[0])
        return _finish(str(chosen["vernacularName"]), language), chosen.get("source")
    tally = Counter(_spelling_key(str(n["vernacularName"])) for n in entries)
    best = tally.most_common(1)[0][0]
    chosen = next(n for n in entries if _spelling_key(str(n["vernacularName"])) == best)
    chosen = _best_spelling(entries, chosen)
    return _finish(str(chosen["vernacularName"]), language), chosen.get("source")


def _finish(name: str, language: str) -> str:
    return eszett(restore_umlauts(name.strip())) if language == "deu" else name.strip()
