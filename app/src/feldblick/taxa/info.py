"""Biodiversitätsinformationen zu einem Taxon aus GBIF, GloBI und EoL.

Die App-Aufgabe `taxon_info` fragt alle drei Dienste über den gemeinsamen Client ab,
fasst die Antworten je Dienst in `taxon_source` zusammen und legt jede abgerufene
Antwort als Beleg ab. Fällt ein Dienst aus oder ist er abgeschaltet, steht das als
Status beim Dienst, die übrigen Dienste werden trotzdem abgefragt.

Aussagen zur Gefährdung stehen nur als Angabe der Quelle („laut IUCN Red List, über
GBIF“). Feldblick bewertet die Gefährdung nicht selbst.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import evidence, external
from feldblick.config import Settings
from feldblick.db.models import EvidenceKind, Job, Taxon, TaxonSource
from feldblick.errors import ExternalServiceError, ServiceDisabledError
from feldblick.external import eol, globi
from feldblick.external import gbif as gbif_api
from feldblick.external.cache import CachedResponse
from feldblick.logs import get_logger
from feldblick.worker import app_task

log = get_logger("feldblick.taxoninfo")

TASK = "taxon_info"
SERVICES = ("gbif", "globi", "eol")
MIN_MATCH_CONFIDENCE = 90
IUCN_CODES = frozenset({"EX", "EW", "CR", "EN", "VU", "NT", "LC", "DD", "NE"})


@dataclass
class Collected:
    status: str = "ok"
    summary: dict[str, Any] = field(default_factory=dict)
    evidence_ids: list[str] = field(default_factory=list)
    retrieved_at: Any = None

    def seen(self, response: CachedResponse) -> None:
        if self.retrieved_at is None or response.retrieved_at > self.retrieved_at:
            self.retrieved_at = response.retrieved_at


async def _proof(
    db: AsyncSession,
    response: CachedResponse,
    *,
    kind: EvidenceKind,
    source: str,
    title: str,
    citation: str,
    license_: str,
    content: dict[str, Any] | None = None,
) -> str:
    body = {"abfrage": response.url, "zwischenspeicher": response.from_cache}
    body |= content or {}
    identifier = await evidence.store(
        db,
        kind=kind,
        source=source,
        title=title,
        citation=citation,
        license_=license_,
        url=response.url,
        content=body,
        retrieved_at=response.retrieved_at,
        sha256=response.sha256,
    )
    return str(identifier)


async def collect_gbif(
    db: AsyncSession, client: gbif_api.Gbif, taxon: Taxon
) -> tuple[Collected, int | None]:
    found = Collected()
    key = taxon.gbif_key
    if key is None:
        match = await client.match(taxon.canonical_name)
        found.seen(match)
        content = match.content or {}
        found.summary["abgleich"] = {
            "art": content.get("matchType"),
            "sicherheit": content.get("confidence"),
            "rang": content.get("rank"),
            "name": content.get("scientificName"),
        }
        found.evidence_ids.append(
            await _proof(
                db,
                match,
                kind=EvidenceKind.GBIF_SPECIES,
                source="GBIF",
                title=f"Namensabgleich {taxon.canonical_name}",
                citation=gbif_api.species_citation(match),
                license_=gbif_api.SPECIES_LICENSE,
            )
        )
        exact = content.get("matchType") in ("EXACT", "FUZZY")
        if not exact or int(content.get("confidence") or 0) < MIN_MATCH_CONFIDENCE:
            found.status = "kein_treffer"
            return found, None
        key = int(content["usageKey"])
    species = await client.species(key)
    names = await client.vernacular_names(key)
    iucn = await client.iucn(key)
    for response in (species, names, iucn):
        found.seen(response)
    data = species.content or {}
    category = (iucn.content or {}).get("code")
    found.summary |= {
        "schluessel": key,
        "wissenschaftlicher_name": data.get("scientificName"),
        "status": data.get("taxonomicStatus"),
        "rang": data.get("rank"),
        "klassifikation": gbif_api.classification(data),
        "namen": gbif_api.names_by_language(names.content),
        "gefaehrdung": {
            "code": category,
            "kategorie": (iucn.content or {}).get("category"),
            "angabe": "laut IUCN Red List, über GBIF",
        }
        if category in IUCN_CODES
        else None,
        "artseite": gbif_api.species_page(key),
    }
    title = data.get("canonicalName") or taxon.canonical_name
    found.evidence_ids += [
        await _proof(
            db,
            species,
            kind=EvidenceKind.GBIF_SPECIES,
            source="GBIF",
            title=f"Artseite {title}",
            citation=gbif_api.species_citation(species),
            license_=gbif_api.SPECIES_LICENSE,
        ),
        await _proof(
            db,
            names,
            kind=EvidenceKind.GBIF_SPECIES,
            source="GBIF",
            title=f"Volksnamen {title}",
            citation=gbif_api.species_citation(names),
            license_=gbif_api.SPECIES_LICENSE,
        ),
    ]
    if found.summary["gefaehrdung"] is not None:
        found.evidence_ids.append(
            await _proof(
                db,
                iucn,
                kind=EvidenceKind.GBIF_SPECIES,
                source="IUCN über GBIF",
                title=f"Gefährdungskategorie {title}",
                citation=gbif_api.species_citation(iucn, gbif_api.IUCN_CITATION),
                license_=gbif_api.IUCN_LICENSE,
            )
        )
    return found, key


async def collect_globi(db: AsyncSession, client: globi.Globi, name: str) -> Collected:
    found = Collected()
    groups = []
    failed = 0
    for interaction in globi.INTERACTIONS:
        try:
            response = await client.interactions(name, interaction)
        except ServiceDisabledError:
            raise
        except ExternalServiceError:
            failed += 1
            groups.append({"art": interaction, "status": "nicht_erreichbar"})
            continue
        found.seen(response)
        summary = globi.summarize(response.content, interaction)
        groups.append(summary | {"status": "ok"})
        found.evidence_ids.append(
            await _proof(
                db,
                response,
                kind=EvidenceKind.GLOBI,
                source="GloBI",
                title=f"Interaktionen {name}, {summary['bezeichnung']['de']}",
                citation=globi.citation(response),
                license_=globi.LICENSE,
                content={"nachweise": summary["nachweise"], "partner": summary["partner_gesamt"]},
            )
        )
    if failed == len(globi.INTERACTIONS):
        raise ExternalServiceError(globi.SERVICE)
    found.status = "teilweise" if failed else "ok"
    found.summary = {"name": name, "interaktionen": groups}
    return found


async def collect_eol(db: AsyncSession, client: eol.Eol, name: str) -> Collected:
    found = Collected()
    search = await client.search(name)
    found.seen(search)
    identifier = eol.page_id(search.content, name)
    if identifier is None:
        found.status = "kein_treffer"
        found.summary = {"name": name}
        found.evidence_ids.append(
            await _proof(
                db,
                search,
                kind=EvidenceKind.EOL,
                source="EoL",
                title=f"Suche {name}",
                citation=eol.citation(search),
                license_="ohne Inhalte",
            )
        )
        return found
    page = await client.page(identifier)
    found.seen(page)
    summary = eol.summarize_page(page.content)
    found.summary = {"seite": identifier, "adresse": eol.page_url(identifier)} | summary
    licenses = sorted({t["lizenz"] for t in summary["texte"]}) or ["nur Verweis"]
    found.evidence_ids.append(
        await _proof(
            db,
            page,
            kind=EvidenceKind.EOL,
            source="EoL",
            title=f"Seite {identifier} {name}",
            citation=eol.citation(page),
            license_=", ".join(licenses),
            content={"seite": identifier, "texte": len(summary["texte"])},
        )
    )
    return found


async def _save(db: AsyncSession, taxon_id: int, service: str, found: Collected) -> None:
    values = {
        "taxon_id": taxon_id,
        "service": service,
        "status": found.status,
        "summary": found.summary,
        "evidence_ids": found.evidence_ids,
        "retrieved_at": found.retrieved_at,
        "updated_at": func.now(),
    }
    statement = insert(TaxonSource).values(**values)
    await db.execute(
        statement.on_conflict_do_update(
            constraint="taxon_source_unique",
            set_={k: statement.excluded[k] for k in values if k not in ("taxon_id", "service")},
        )
    )


async def _guard(work: Callable[[], Awaitable[Collected]]) -> Collected:
    try:
        return await work()
    except ServiceDisabledError:
        return Collected(status="abgeschaltet")
    except ExternalServiceError:
        return Collected(status="nicht_erreichbar")


async def _update_taxon(db: AsyncSession, taxon: Taxon, summary: dict[str, Any], key: int) -> None:
    """Ergänzt fehlende Angaben am Taxon. Vorhandene Namen bleiben unverändert."""
    if taxon.gbif_key is None:
        taken = await db.scalar(select(Taxon.id).where(Taxon.gbif_key == key, Taxon.id != taxon.id))
        if taken is None:
            taxon.gbif_key = key
    names = summary.get("namen") or {}
    if not taxon.name_de and names.get("de"):
        taxon.name_de = names["de"][0][:300]
    if not taxon.name_en and names.get("en"):
        taxon.name_en = names["en"][0][:300]
    threat = summary.get("gefaehrdung") or {}
    if threat.get("code"):
        taxon.iucn_category = str(threat["code"])
    ranks = summary.get("klassifikation") or {}
    taxon.kingdom = taxon.kingdom or ranks.get("kingdom")
    taxon.phylum = taxon.phylum or ranks.get("phylum")
    taxon.class_name = taxon.class_name or ranks.get("class")
    taxon.order_name = taxon.order_name or ranks.get("order")
    taxon.family = taxon.family or ranks.get("family")
    taxon.genus = taxon.genus or ranks.get("genus")


async def collect(
    db: AsyncSession, settings: Settings, http: httpx.AsyncClient, taxon: Taxon, ttl_days: int
) -> dict[str, str]:
    name = taxon.canonical_name
    gbif_client = gbif_api.Gbif(db, settings, http, ttl_days)
    key: int | None = None

    async def gbif_work() -> Collected:
        nonlocal key
        found, key = await collect_gbif(db, gbif_client, taxon)
        return found

    results = {
        "gbif": await _guard(gbif_work),
        "globi": await _guard(
            lambda: collect_globi(db, globi.Globi(db, settings, http, ttl_days), name)
        ),
        "eol": await _guard(lambda: collect_eol(db, eol.Eol(db, settings, http, ttl_days), name)),
    }
    for service, found in results.items():
        await _save(db, taxon.id, service, found)
    if key is not None:
        await _update_taxon(db, taxon, results["gbif"].summary, key)
    return {service: found.status for service, found in results.items()}


@app_task(TASK)
async def run(db: AsyncSession, settings: Settings, job: Job) -> dict[str, Any]:
    """Fragt GBIF, GloBI und EoL zu einem Taxon ab und legt Zusammenfassung und Belege ab."""
    taxon = await db.get(Taxon, int(job.params["taxon_id"]), with_for_update=True)
    if taxon is None:
        return {"taxon": None}
    from feldblick.analysis import species

    instance = await species.instance_settings(db)
    async with external.client() as http:
        statuses = await collect(db, settings, http, taxon, instance.retention.external_cache_days)
    log.info("taxoninfo", extra={"taxon": taxon.id, **statuses})
    return {"taxon": taxon.id, "dienste": statuses}
