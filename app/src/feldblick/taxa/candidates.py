"""Kandidatenlisten bauen, laden und für den Analyse-Worker bereitstellen.

Eine Liste liegt als Ordner mit `liste.json` (Taxa in Reihenfolge der Nachweise)
und `manifest.json` (Abfrage, Abrufzeit, Prüfsumme, Quellen) vor. `laden` übernimmt
sie in die Tabellen `taxon`, `candidate_list` und `candidate_list_taxon` und legt die
Fassung für den Worker unter `DATA_DIR/kandidaten/<slug>.json` ab. Jede Artengruppe
(`GROUPS`) grenzt ihre Liste über Wurzeltaxa des GBIF Backbone ab.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import CandidateList, CandidateListTaxon, Taxon
from feldblick.taxa.gbif import GbifClient, pick_name

TRACHEOPHYTA = 7707728
DEFAULT_SLUG = "gefaesspflanzen-de"
DEFAULT_GROUP = "gefaesspflanzen"
LIST_FILE = "liste.json"
MANIFEST_FILE = "manifest.json"
MERGE_NOTE = (
    "Gleichnamige Arten unter mehreren GBIF-Schlüsseln sind zu einem Eintrag zusammengeführt, "
    "die übrigen Schlüssel stehen in merged_keys."
)
RANKS = ("kingdom", "phylum", "class", "order", "family", "genus")


@dataclass(frozen=True)
class Root:
    """Wurzeltaxon einer Artengruppe im GBIF Backbone."""

    key: int
    name: str
    rank: str


@dataclass(frozen=True)
class SpeciesGroup:
    """Artengruppe mit eigener Kandidatenliste, abgegrenzt über Wurzeltaxa (E-249)."""

    group: str
    slug: str
    name: str
    scope: str
    roots: tuple[Root, ...]
    size: int


GROUPS: dict[str, SpeciesGroup] = {
    group.group: group
    for group in (
        SpeciesGroup(
            DEFAULT_GROUP,
            DEFAULT_SLUG,
            "Gefäßpflanzen Deutschland",
            "Gefäßpflanzen (Tracheophyta)",
            (Root(TRACHEOPHYTA, "Tracheophyta", "PHYLUM"),),
            4000,
        ),
        SpeciesGroup(
            "bestaeuber",
            "bestaeuber-de",
            "Bestäuber Deutschland",
            "Wildbienen als die sechs europäischen Familien der Anthophila samt Honigbiene, "
            "Schwebfliegen (Syrphidae) und Tagfalter als die sechs Familien der Papilionoidea "
            "einschließlich der Dickkopffalter",
            (
                Root(7901, "Andrenidae", "FAMILY"),
                Root(4334, "Apidae", "FAMILY"),
                Root(7905, "Colletidae", "FAMILY"),
                Root(7908, "Halictidae", "FAMILY"),
                Root(7911, "Megachilidae", "FAMILY"),
                Root(4345, "Melittidae", "FAMILY"),
                Root(6920, "Syrphidae", "FAMILY"),
                Root(6953, "Hesperiidae", "FAMILY"),
                Root(9417, "Papilionidae", "FAMILY"),
                Root(5481, "Pieridae", "FAMILY"),
                Root(5473, "Lycaenidae", "FAMILY"),
                Root(1933999, "Riodinidae", "FAMILY"),
                Root(7017, "Nymphalidae", "FAMILY"),
            ),
            800,
        ),
        SpeciesGroup(
            "pilze",
            "grosspilze-de",
            "Großpilze Deutschland",
            "Großpilze als Ständerpilze der Klassen Agaricomycetes, Dacrymycetes und "
            "Tremellomycetes und Schlauchpilze der Klasse Pezizomycetes, ohne Flechten",
            (
                Root(186, "Agaricomycetes", "CLASS"),
                Root(273, "Dacrymycetes", "CLASS"),
                Root(149, "Tremellomycetes", "CLASS"),
                Root(316, "Pezizomycetes", "CLASS"),
            ),
            1500,
        ),
        SpeciesGroup(
            "moose",
            "moose-de",
            "Moose Deutschland",
            "Moose im weiteren Sinn als Laubmoose (Bryophyta), Lebermoose (Marchantiophyta) "
            "und Hornmoose (Anthocerotophyta)",
            (
                Root(35, "Bryophyta", "PHYLUM"),
                Root(9, "Marchantiophyta", "PHYLUM"),
                Root(13, "Anthocerotophyta", "PHYLUM"),
            ),
            500,
        ),
    )
}


def default_query(year_to: int, group: SpeciesGroup = GROUPS[DEFAULT_GROUP]) -> dict[str, Any]:
    keys = [root.key for root in group.roots]
    return {
        "country": "DE",
        "taxon_key": keys[0] if len(keys) == 1 else keys,
        "basis_of_record": "HUMAN_OBSERVATION",
        "occurrence_status": "PRESENT",
        "year": f"2000,{year_to}",
    }


def root_keys(query: dict[str, Any]) -> list[int]:
    """Wurzeltaxa aus der Abfrage einer geladenen Liste, ohne Angabe die Gefäßpflanzen."""
    raw = (query.get("params") or {}).get("taxon_key", TRACHEOPHYTA)
    return [int(k) for k in raw] if isinstance(raw, list) else [int(raw)]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


async def _taxon(client: GbifClient, key: int, count: int) -> dict[str, Any]:
    species, names = await asyncio.gather(client.species(key), client.vernacular_names(key))
    name_de, source_de = pick_name(names, "deu")
    name_en, source_en = pick_name(names, "eng")
    return {
        "taxon_key": key,
        "scientific_name": species.get("scientificName"),
        "canonical_name": species.get("canonicalName") or species.get("scientificName"),
        "rank": species.get("rank", "SPECIES"),
        **{rank: species.get(rank) for rank in RANKS},
        "name_de": name_de,
        "name_en": name_en,
        "name_sources": {"de": source_de, "en": source_en},
        "occurrences": count,
    }


class _Keyed(Protocol):
    @property
    def key(self) -> int: ...


def unique_counts[T: _Keyed](counts: list[T]) -> list[T]:
    """Ohne doppelte Schlüssel. Die Facettenseiten von GBIF können sich bei gleicher Zahl
    an der Seitengrenze überschneiden."""
    seen: set[int] = set()
    result = []
    for item in counts:
        if item.key not in seen:
            seen.add(item.key)
            result.append(item)
    return result


def merge_same_names(taxa: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ein Eintrag je Artname. GBIF führt manche Arten unter zwei Schlüsseln mit gleichem Namen
    und anderer Autorschaft. Beide bekämen dieselben Textmerkmale und teilten sich die
    Wahrscheinlichkeit. Es bleibt der Eintrag mit den meisten Nachweisen, er übernimmt die
    Nachweise der übrigen und nennt ihre Schlüssel in ``merged_keys``."""
    kept: dict[str, dict[str, Any]] = {}
    for entry in sorted(taxa, key=lambda t: -int(t.get("occurrences") or 0)):
        name = str(entry["canonical_name"])
        first = kept.get(name)
        if first is None:
            kept[name] = dict(entry)
            continue
        first["occurrences"] = int(first.get("occurrences") or 0) + int(
            entry.get("occurrences") or 0
        )
        first["merged_keys"] = [*first.get("merged_keys", []), int(entry["taxon_key"])]
        for field in ("name_de", "name_en"):
            if not first.get(field) and entry.get(field):
                first[field] = entry[field]
                first["name_sources"] = {
                    **(first.get("name_sources") or {}),
                    field[-2:]: (entry.get("name_sources") or {}).get(field[-2:]),
                }
    return sorted(kept.values(), key=lambda t: -int(t.get("occurrences") or 0))


async def build(
    target: Path,
    *,
    size: int,
    group: str = DEFAULT_GROUP,
    slug: str | None = None,
    http: httpx.AsyncClient | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Fragt GBIF ab und schreibt Liste und Manifest. Liefert das Manifest."""
    definition = GROUPS[group]
    slug = slug or definition.slug
    now = now or datetime.now(UTC)
    query = default_query(now.year, definition)
    own = http is None
    http = http or httpx.AsyncClient(timeout=60)
    try:
        client = GbifClient(http)
        counts = unique_counts(await client.top_species(query, size))
        taxa = merge_same_names(
            list(await asyncio.gather(*[_taxon(client, c.key, c.count) for c in counts]))
        )
    finally:
        if own:
            await http.aclose()
    folder = target / slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder / LIST_FILE).write_text(_json({"id": slug, "taxa": taxa}), encoding="utf-8")
    manifest = {
        "id": slug,
        "name": definition.name,
        "group": definition.group,
        "scope": definition.scope,
        "roots": [{"taxon_key": r.key, "name": r.name, "rank": r.rank} for r in definition.roots],
        "size": len(taxa),
        "requested_size": size,
        "postprocessing": MERGE_NOTE,
        "retrieved_at": now.isoformat(timespec="seconds"),
        "query": {
            "endpoint": "https://api.gbif.org/v1/occurrence/search",
            "params": query,
            "facet": "speciesKey",
            "sort": "Zahl der Nachweise, absteigend",
        },
        "list_sha256": _sha256(folder / LIST_FILE),
        "sources": [
            {
                "name": "GBIF Occurrence Search, Facette speciesKey",
                "citation": f"GBIF.org ({now:%d.%m.%Y}) GBIF Occurrence Search, "
                "https://www.gbif.org",
                "note": "Gezählt werden Nachweise, nicht Individuen.",
            },
            {
                "name": "GBIF Backbone Taxonomy",
                "citation": "GBIF Secretariat: GBIF Backbone Taxonomy. "
                "https://doi.org/10.15468/39omei",
                "license": "CC-BY-4.0",
            },
            {
                "name": "Volksnamen aus den Checklisten im GBIF-Artenindex",
                "note": "Quelle je Name in name_sources.",
            },
        ],
    }
    (folder / MANIFEST_FILE).write_text(_json(manifest), encoding="utf-8")
    return manifest


def read(folder: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Liest Manifest und Liste und prüft die Prüfsumme."""
    manifest = json.loads((folder / MANIFEST_FILE).read_text(encoding="utf-8"))
    if _sha256(folder / LIST_FILE) != manifest["list_sha256"]:
        raise ValueError(f"Prüfsumme von {folder / LIST_FILE} stimmt nicht mit dem Manifest")
    data = json.loads((folder / LIST_FILE).read_text(encoding="utf-8"))
    taxa: list[dict[str, Any]] = data["taxa"]
    return manifest, taxa


def worker_path(data_dir: Path, slug: str) -> Path:
    return data_dir / "kandidaten" / f"{slug}.json"


async def load(db: AsyncSession, folder: Path, data_dir: Path) -> CandidateList:
    """Übernimmt eine Liste in die Datenbank und legt die Fassung für den Worker ab."""
    manifest, listed = read(folder)
    keys: set[int] = set()
    taxa = []
    for entry in merge_same_names(listed):
        if int(entry["taxon_key"]) not in keys:
            keys.add(int(entry["taxon_key"]))
            taxa.append(entry)
    ids: dict[int, int] = {}
    for item in taxa:
        values = {
            "gbif_key": int(item["taxon_key"]),
            "scientific_name": item["scientific_name"],
            "canonical_name": item["canonical_name"],
            "rank": item.get("rank") or "SPECIES",
            "kingdom": item.get("kingdom"),
            "phylum": item.get("phylum"),
            "class_name": item.get("class"),
            "order_name": item.get("order"),
            "family": item.get("family"),
            "genus": item.get("genus"),
            "name_de": item.get("name_de"),
            "name_en": item.get("name_en"),
        }
        base = insert(Taxon).values(**values)
        upsert = base.on_conflict_do_update(
            index_elements=["gbif_key"],
            set_={k: base.excluded[k] for k in values if k != "gbif_key"},
        ).returning(Taxon.id)
        ids[int(item["taxon_key"])] = int((await db.execute(upsert)).scalar_one())
    existing = await db.scalar(select(CandidateList).where(CandidateList.slug == manifest["id"]))
    if existing is None:
        existing = CandidateList(
            slug=manifest["id"], name=manifest["name"], group=manifest["group"]
        )
        db.add(existing)
    existing.query = manifest["query"]
    existing.retrieved_at = datetime.fromisoformat(manifest["retrieved_at"])
    existing.size = len(taxa)
    existing.manifest_sha256 = hashlib.sha256((folder / MANIFEST_FILE).read_bytes()).hexdigest()
    await db.flush()
    await db.execute(delete(CandidateListTaxon).where(CandidateListTaxon.list_id == existing.id))
    for position, item in enumerate(taxa):
        db.add(
            CandidateListTaxon(
                list_id=existing.id,
                taxon_id=ids[int(item["taxon_key"])],
                position=position,
                occurrence_count=int(item.get("occurrences") or 0),
            )
        )
    await db.flush()
    export = worker_path(data_dir, manifest["id"])
    export.parent.mkdir(parents=True, exist_ok=True)
    worker_taxa = [
        {
            "taxon_key": int(item["taxon_key"]),
            "scientific_name": item["scientific_name"],
            "canonical_name": item["canonical_name"],
            **{rank: item.get(rank) for rank in RANKS},
            "name_en": item.get("name_en"),
        }
        for item in taxa
    ]
    await asyncio.to_thread(
        export.write_text,
        _json(
            {"id": manifest["id"], "sha256_manifest": existing.manifest_sha256, "taxa": worker_taxa}
        ),
        "utf-8",
    )
    return existing
