"""Encyclopedia of Life (EoL) als Verweis auf die Artseite.

Genutzt wird die klassische API in Version 1. Die Suche liefert die Seitenkennung,
die Seite den wissenschaftlichen Namen, deutsche und englische Namen und Textinhalte
mit Lizenz. Texte werden nur übernommen, wenn ihre Lizenz zu den zugelassenen gehört
(CC0, gemeinfrei, CC BY). Die meisten Texte stehen unter CC BY-SA oder CC BY-NC und
erscheinen deshalb nur als Verweis.
"""

from __future__ import annotations

import html
import re
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.external.cache import CachedResponse, fetch_json

SERVICE = "eol"
API = "https://eol.org/api"
MAX_TEXT = 600
ALLOWED_LICENSES = {
    "http://creativecommons.org/publicdomain/zero/1.0/": "CC0 1.0",
    "http://creativecommons.org/licenses/publicdomain/": "gemeinfrei",
    "http://creativecommons.org/licenses/by/3.0/": "CC BY 3.0",
    "http://creativecommons.org/licenses/by/4.0/": "CC BY 4.0",
    "https://creativecommons.org/publicdomain/zero/1.0/": "CC0 1.0",
    "https://creativecommons.org/licenses/by/4.0/": "CC BY 4.0",
}
CITATION = "Encyclopedia of Life, https://eol.org"


def citation(response: CachedResponse) -> str:
    return f"{CITATION}. Abfrage {response.url} am {response.retrieved_at:%d.%m.%Y}"


def page_id(content: Any, name: str) -> int | None:
    """Seitenkennung des ersten Treffers mit genau diesem Namen."""
    for result in (content or {}).get("results") or []:
        title = str(result.get("title", "")).strip()
        if title.casefold() == name.casefold() and result.get("id"):
            return int(result["id"])
    return None


def page_url(identifier: int) -> str:
    return f"https://eol.org/pages/{identifier}"


def _plain(text: str) -> str:
    stripped = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(stripped)).strip()


def summarize_page(content: Any) -> dict[str, Any]:
    concept = (content or {}).get("taxonConcept") or content or {}
    names: dict[str, list[str]] = {}
    for row in concept.get("vernacularNames") or []:
        language = row.get("language")
        name = str(row.get("vernacularName", "")).strip()
        if language == "de" and name and row.get("eol_preferred"):
            names.setdefault("de", []).append(name)
    texts = []
    excluded = 0
    for item in concept.get("dataObjects") or []:
        if "Text" not in str(item.get("dataType", "")):
            continue
        license_ = ALLOWED_LICENSES.get(str(item.get("license", "")))
        if license_ is None or item.get("language") not in ("de", "en"):
            excluded += 1
            continue
        body = _plain(str(item.get("description", "")))
        if len(body) > MAX_TEXT:
            body = body[:MAX_TEXT].rsplit(" ", 1)[0] + " …"
        texts.append(
            {
                "titel": item.get("title"),
                "sprache": item.get("language"),
                "text": body,
                "lizenz": license_,
                "rechteinhaber": item.get("rightsHolder"),
                "quelle": item.get("source"),
            }
        )
    return {
        "wissenschaftlicher_name": concept.get("scientificName"),
        "namen": names,
        "texte": texts,
        "texte_ausgeschlossen": excluded,
    }


class Eol:
    def __init__(
        self, db: AsyncSession, settings: Settings, http: httpx.AsyncClient, ttl_days: int
    ) -> None:
        self.db = db
        self.settings = settings
        self.http = http
        self.ttl_days = ttl_days

    async def _get(self, path: str, params: dict[str, Any]) -> CachedResponse:
        return await fetch_json(
            self.db,
            self.settings,
            self.http,
            SERVICE,
            f"{API}{path}",
            params,
            ttl_days=self.ttl_days,
        )

    async def search(self, name: str) -> CachedResponse:
        return await self._get("/search/1.0.json", {"q": name, "exact": "true", "page": 1})

    async def page(self, identifier: int) -> CachedResponse:
        return await self._get(
            f"/pages/1.0/{identifier}.json",
            {
                "details": "true",
                "common_names": "true",
                "texts_per_page": 10,
                "images_per_page": 0,
                "videos_per_page": 0,
                "sounds_per_page": 0,
                "maps_per_page": 0,
                "licenses": "all",
                "language": "de",
            },
        )
