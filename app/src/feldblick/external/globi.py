"""Dokumentierte Interaktionen aus Global Biotic Interactions (GloBI).

Abgefragt werden vier Arten von Interaktionen eines Taxons, jeweils mit den einzelnen
Beobachtungen, weil nur sie die Quellenangaben der Studien tragen. Zusammengefasst
wird nach Art der Interaktion und Partnertaxon mit der Zahl der Nachweise und den
zitierten Studien. An GloBI geht nur der wissenschaftliche Name.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.external.cache import CachedResponse, fetch_json

SERVICE = "globi"
API = "https://api.globalbioticinteractions.org"
LIMIT = 500
MAX_PARTNERS = 25
MAX_STUDIES = 5
FIELDS = (
    "source_taxon_name",
    "interaction_type",
    "target_taxon_name",
    "target_taxon_path",
    "study_citation",
    "study_source_citation",
    "study_doi",
)
# Art der Interaktion aus Sicht der Pflanze, mit den Namen der GloBI-API.
INTERACTIONS: dict[str, tuple[str, str]] = {
    "pollinatedBy": ("bestäubt von", "pollinated by"),
    "visitedBy": ("besucht von", "visited by"),
    "eatenBy": ("gefressen von", "eaten by"),
    "hasParasite": ("parasitiert von", "parasitized by"),
}
LICENSE = "je Studie, siehe Quellenangaben"
CITATION = (
    "Poelen, J. H., Simons, J. D. und Mungall, C. J. (2014). Global Biotic Interactions: "
    "An open infrastructure to share and analyze species-interaction datasets. "
    "Ecological Informatics 24, 148-159. https://doi.org/10.1016/j.ecoinf.2014.08.005"
)


def citation(response: CachedResponse) -> str:
    return f"{CITATION}. Abfrage {response.url} am {response.retrieved_at:%d.%m.%Y}"


@dataclass
class Partner:
    name: str
    path: str | None
    records: int = 0
    studies: dict[str, str | None] = field(default_factory=dict)

    def as_json(self) -> dict[str, Any]:
        return {
            "taxon": self.name,
            "pfad": self.path,
            "nachweise": self.records,
            "studien": [
                {"zitat": text, "doi": doi}
                for text, doi in list(self.studies.items())[:MAX_STUDIES]
            ],
            "studien_gesamt": len(self.studies),
        }


def summarize(content: Any, interaction: str) -> dict[str, Any]:
    """Fasst die Beobachtungen nach Partnertaxon zusammen, häufigste zuerst."""
    columns = list((content or {}).get("columns") or [])
    rows = (content or {}).get("data") or []
    index = {name: columns.index(name) for name in FIELDS if name in columns}

    def value(row: list[Any], name: str) -> Any:
        position = index.get(name)
        return row[position] if position is not None and position < len(row) else None

    partners: dict[str, Partner] = {}
    for row in rows:
        if value(row, "interaction_type") not in (None, interaction):
            continue
        name = value(row, "target_taxon_name")
        if not name or str(name).lower() in ("no name", "unknown"):
            continue
        partner = partners.setdefault(
            str(name), Partner(str(name), value(row, "target_taxon_path"))
        )
        partner.records += 1
        study = value(row, "study_source_citation") or value(row, "study_citation")
        if study:
            partner.studies.setdefault(str(study).strip(), value(row, "study_doi"))
    ordered = sorted(partners.values(), key=lambda p: (-p.records, p.name))
    de, en = INTERACTIONS[interaction]
    return {
        "art": interaction,
        "bezeichnung": {"de": de, "en": en},
        "nachweise": sum(p.records for p in ordered),
        "partner_gesamt": len(ordered),
        "partner": [p.as_json() for p in ordered[:MAX_PARTNERS]],
        "gekuerzt": len(rows) >= LIMIT,
    }


class Globi:
    def __init__(
        self, db: AsyncSession, settings: Settings, http: httpx.AsyncClient, ttl_days: int
    ) -> None:
        self.db = db
        self.settings = settings
        self.http = http
        self.ttl_days = ttl_days

    async def interactions(self, name: str, interaction: str) -> CachedResponse:
        return await fetch_json(
            self.db,
            self.settings,
            self.http,
            SERVICE,
            f"{API}/interaction",
            {
                "sourceTaxon": name,
                "interactionType": interaction,
                "includeObservations": "true",
                "limit": LIMIT,
                "fields": ",".join(FIELDS),
            },
            ttl_days=self.ttl_days,
        )
