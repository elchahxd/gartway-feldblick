"""GBIF als Quelle für ortsbezogenes Vorwissen und Belege.

Koordinaten verlassen die Anwendung nur als Mitte einer Rasterzelle
(`query_grid_degrees`, Standard 0,05 Grad). Abfragen über Deutschland oder eine Art
enthalten keine Koordinate. Jede Antwort geht durch den Zwischenspeicher.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.external.cache import CachedResponse, fetch_json

SERVICE = "gbif"
TRACHEOPHYTA = 7707728
FACET_LIMIT = 10000
LICENSE = "je Datensatz CC0 1.0, CC BY 4.0 oder CC BY-NC 4.0"
SPECIES_LICENSE = "CC BY 4.0"
BACKBONE_CITATION = (
    "GBIF Secretariat: GBIF Backbone Taxonomy. Checklist dataset https://doi.org/10.15468/39omei"
)
IUCN_CITATION = (
    "IUCN: The IUCN Red List of Threatened Species, über GBIF. "
    "Checklist dataset https://doi.org/10.15468/0qnb58"
)
IUCN_LICENSE = "CC BY 4.0"
VERNACULAR_LIMIT = 500
POINT_LIMIT = 100
# Einzelne Fundmeldungen erscheinen in der Oberfläche. Deshalb nur offene Lizenzen ohne NC.
POINT_LICENSES = ("CC0_1_0", "CC_BY_4_0")
POINT_LICENSE = "je Datensatz CC0 1.0 oder CC BY 4.0"


@dataclass(frozen=True)
class Cell:
    """Mitte einer Rasterzelle in Grad."""

    lat: float
    lon: float
    size: float

    @classmethod
    def around(cls, lat: float, lon: float, size: float) -> Cell:
        def center(value: float) -> float:
            return round(math.floor(value / size) * size + size / 2, 6)

        return cls(center(lat), center(lon), size)

    def label(self) -> str:
        return f"{self.lat:.6f},{self.lon:.6f}"


def citation(response: CachedResponse) -> str:
    return f"GBIF.org ({response.retrieved_at:%d.%m.%Y}) GBIF Occurrence Search, {response.url}"


def species_citation(response: CachedResponse, dataset: str = BACKBONE_CITATION) -> str:
    """Zitierweise nach den Vorgaben von GBIF mit Abfrageadresse und Abrufdatum."""
    return (
        f"GBIF.org ({response.retrieved_at:%d.%m.%Y}) GBIF Species API, {response.url}. "
        f"{dataset}, accessed via GBIF.org on {response.retrieved_at:%Y-%m-%d}"
    )


def species_page(key: int) -> str:
    return f"https://www.gbif.org/species/{key}"


def facet_counts(content: Any) -> dict[int, int]:
    facets = (content or {}).get("facets") or []
    if not facets:
        return {}
    return {int(c["name"]): int(c["count"]) for c in facets[0].get("counts", [])}


class Gbif:
    def __init__(
        self, db: AsyncSession, settings: Settings, http: httpx.AsyncClient, ttl_days: int
    ) -> None:
        self.db = db
        self.settings = settings
        self.http = http
        self.ttl_days = ttl_days
        self.base = settings.gbif_api_url

    async def _get(self, path: str, params: dict[str, Any]) -> CachedResponse:
        return await fetch_json(
            self.db,
            self.settings,
            self.http,
            SERVICE,
            f"{self.base}{path}",
            params,
            ttl_days=self.ttl_days,
        )

    async def species_near(
        self,
        cell: Cell,
        radius_km: float,
        years: tuple[int, int],
        root: int | list[int] = TRACHEOPHYTA,
    ) -> CachedResponse:
        """Nachweise je Art im Umkreis der Zellmitte. `root` nennt die Wurzeltaxa der Liste."""
        return await self._get(
            "/occurrence/search",
            {
                "geoDistance": f"{cell.label()},{radius_km:g}km",
                "taxon_key": root,
                "basis_of_record": "HUMAN_OBSERVATION",
                "year": f"{years[0]},{years[1]}",
                "limit": 0,
                "facet": "speciesKey",
                "facetLimit": FACET_LIMIT,
            },
        )

    async def region_of(self, cell: Cell) -> CachedResponse:
        """Verwaltungsgebiete (GADM) an der Zellmitte."""
        return await self._get(
            "/geocode/reverse", {"lat": f"{cell.lat:.6f}", "lng": f"{cell.lon:.6f}"}
        )

    async def occurrences_near(
        self, cell: Cell, radius_km: float, years: tuple[int, int], taxon_key: int
    ) -> CachedResponse:
        """Einzelne Fundmeldungen einer Art mit Koordinaten im Umkreis der Zellmitte."""
        return await self._get(
            "/occurrence/search",
            {
                "geoDistance": f"{cell.label()},{radius_km:g}km",
                "taxon_key": taxon_key,
                "basis_of_record": "HUMAN_OBSERVATION",
                "has_coordinate": "true",
                "has_geospatial_issue": "false",
                "year": f"{years[0]},{years[1]}",
                "license": list(POINT_LICENSES),
                "limit": POINT_LIMIT,
            },
        )

    async def species_in_region(
        self, gadm_gid: str, years: tuple[int, int], root: int | list[int] = TRACHEOPHYTA
    ) -> CachedResponse:
        return await self._get(
            "/occurrence/search",
            {
                "gadmGid": gadm_gid,
                "taxon_key": root,
                "basis_of_record": "HUMAN_OBSERVATION",
                "year": f"{years[0]},{years[1]}",
                "limit": 0,
                "facet": "speciesKey",
                "facetLimit": FACET_LIMIT,
            },
        )

    async def months(self, taxon_key: int) -> CachedResponse:
        """Monatsverteilung der Beobachtungen einer Art in Deutschland."""
        return await self._get(
            "/occurrence/search",
            {
                "country": "DE",
                "taxon_key": taxon_key,
                "basis_of_record": "HUMAN_OBSERVATION",
                "limit": 0,
                "facet": "month",
                "facetLimit": 12,
            },
        )

    async def match(self, name: str, kingdom: str | None = None) -> CachedResponse:
        """Namensabgleich gegen das GBIF Backbone, unscharf mit Angabe der Sicherheit."""
        params: dict[str, Any] = {"name": name, "strict": "false"}
        if kingdom:
            params["kingdom"] = kingdom
        return await self._get("/species/match", params)

    async def species(self, key: int) -> CachedResponse:
        return await self._get(f"/species/{key}", {})

    async def vernacular_names(self, key: int) -> CachedResponse:
        return await self._get(f"/species/{key}/vernacularNames", {"limit": VERNACULAR_LIMIT})

    async def iucn(self, key: int) -> CachedResponse:
        """Gefährdungskategorie der IUCN, leer wenn GBIF keine führt."""
        return await self._get(f"/species/{key}/iucnRedListCategory", {})


CLASSIFICATION = ("kingdom", "phylum", "class", "order", "family", "genus", "species")
LANGUAGES = {"deu": "de", "ger": "de", "de": "de", "eng": "en", "en": "en"}


def classification(content: Any) -> dict[str, str]:
    """Rangstufen aus einem Namensabgleich oder einer Artseite."""
    data = content or {}
    return {rank: str(data[rank]) for rank in CLASSIFICATION if data.get(rank)}


def names_by_language(content: Any, limit: int = 5) -> dict[str, list[str]]:
    """Deutsche und englische Namen, bevorzugte zuerst, dann nach Zahl der Quellen."""
    found: dict[str, dict[str, list[Any]]] = {"de": {}, "en": {}}
    for position, row in enumerate((content or {}).get("results", [])):
        language = LANGUAGES.get(str(row.get("language", "")).lower())
        name = str(row.get("vernacularName", "")).strip()
        if not language or not name:
            continue
        entry = found[language].setdefault(name.casefold(), [name, 0, 0, position])
        entry[1] += 1 if row.get("preferred") else 0
        entry[2] += 1
    result: dict[str, list[str]] = {}
    for language, entries in found.items():
        ordered = sorted(entries.values(), key=lambda e: (-e[1], -e[2], e[3]))
        if ordered:
            result[language] = [str(e[0]) for e in ordered[:limit]]
    return result


def open_license(value: object) -> bool:
    """Lizenz eines Datensatzes erlaubt die Anzeige, also CC0 1.0 oder CC BY 4.0."""
    if value is None:
        return True
    text = str(value).lower()
    return (
        "publicdomain/zero" in text
        or "licenses/by/4.0" in text
        or text
        in {
            "cc0_1_0",
            "cc_by_4_0",
        }
    )


def occurrence_points(content: Any, taxon_key: int) -> tuple[int, list[list[float]], list[str]]:
    """Gesamtzahl, Punkte (Breite, Länge, Jahr) und Datensätze der Fundmeldungen einer Art.

    Die Koordinaten werden auf vier Nachkommastellen gerundet, etwa 10 m. Mehr braucht die
    Minikarte nicht. Meldungen ohne offene Lizenz fallen auch dann weg, wenn der Dienst den
    Filter der Abfrage nicht beachtet hat."""
    if not isinstance(content, dict):
        return 0, [], []
    points: list[list[float]] = []
    datasets: set[str] = set()
    for entry in content.get("results") or []:
        if not isinstance(entry, dict) or entry.get("speciesKey") not in (taxon_key, None):
            continue
        if not open_license(entry.get("license")):
            continue
        lat, lon = entry.get("decimalLatitude"), entry.get("decimalLongitude")
        if not isinstance(lat, int | float) or not isinstance(lon, int | float):
            continue
        year = entry.get("year")
        points.append([round(lat, 4), round(lon, 4), int(year) if isinstance(year, int) else 0])
        if entry.get("datasetKey"):
            datasets.add(str(entry["datasetKey"]))
    total = content.get("count")
    return (int(total) if isinstance(total, int) else len(points)), points, sorted(datasets)


def state_gid(content: Any) -> tuple[str | None, str | None]:
    """Kennung und Name des Bundeslands aus der Rückwärtsgeokodierung."""
    for layer in content or []:
        if layer.get("type") == "GADM1":
            return str(layer.get("id")), str(layer.get("title"))
    return None, None
