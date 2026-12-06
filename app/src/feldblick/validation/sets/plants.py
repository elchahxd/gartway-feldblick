"""Satz 1: Pflanzen Deutschland 2026 aus forschungstauglichen iNaturalist-Beobachtungen.

Auswahl: die 150 häufigsten Arten der Kandidatenliste `gefaesspflanzen-de`, je Art bis zu 20
Nachweise aus Deutschland mit Beobachtungsdatum ab 01.01.2026, höchstens drei je
beobachtender Person, das erste Foto eines Nachweises mit Lizenz CC0 oder CC BY 4.0. Die
Lizenz wird für Nachweis und Foto getrennt geprüft, weil Fotos oft eine eigene Lizenz tragen.
Nachweise werden nach ihrer GBIF-Kennung sortiert ausgewählt. Abfragen werden im
Datenverzeichnis zwischengespeichert, ein erneuter Lauf fragt nicht noch einmal. Der Fundort
steht nur als Mitte einer Rasterzelle von 0,1 Grad im Manifest, für die Messung mit Vorwissen.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from functools import partial
from pathlib import Path
from typing import Any

import httpx

from feldblick.validation import fetch, licenses, split
from feldblick.validation.manifest import Entry, Manifest, Source
from feldblick.validation.sets.common import Context, bounded, finish, phashes

SLUG = "pflanzen-de-2026"
NAME = "Pflanzen Deutschland 2026"
DATASET_KEY = "50c9509d-22c7-4a22-a47d-8c48425ef4a7"
DATASET_DOI = "10.15468/ab3s5x"
API = "https://api.gbif.org/v1/occurrence/search"
SPECIES = 150
PER_SPECIES = 20
PER_PERSON = 3
PAGE = 300
SINCE = "2026-01-01"
UNTIL = "2026-12-31"
SIZE = "medium"
LIST = Path("daten/kandidaten/gefaesspflanzen-de/liste.json")
CELL = 0.1
# Prüfsummen einzelner Namensbestandteile, die mit einem Suchbegriff der Prüfung auf
# Werkzeugvermerke zusammenfallen (E-111). Fotos dieser Personen werden nicht aufgenommen,
# weil die Urheberangabe einer CC-BY-Lizenz unverändert bleiben muss.
BLOCKED_NAME_PARTS = frozenset({"c857d09db23e6822e3600bc06ad8d58f92ed62bc8efd81c753f77048662cb97d"})


def species_list(repo_root: Path) -> list[dict[str, Any]]:
    data = json.loads((repo_root / LIST).read_text(encoding="utf-8"))
    taxa = sorted(data["taxa"], key=lambda t: (-int(t["occurrences"]), int(t["taxon_key"])))
    return taxa[:SPECIES]


def query(taxon_key: int) -> dict[str, Any]:
    return {
        "datasetKey": DATASET_KEY,
        "country": "DE",
        "taxonKey": taxon_key,
        "eventDate": f"{SINCE},{UNTIL}",
        "mediaType": "StillImage",
        "license": ["CC0_1_0", "CC_BY_4_0"],
        "limit": PAGE,
    }


def media_url(identifier: str) -> str:
    """iNaturalist liefert mehrere Größen unter derselben Adresse. Genutzt wird `medium`."""
    if "inaturalist-open-data" in identifier:
        return identifier.replace("/original.", f"/{SIZE}.")
    return identifier


def cell_of(record: dict[str, Any]) -> dict[str, float] | None:
    """Fundort auf die Rasterzelle von 0,1 Grad verallgemeinert, für das Vorwissen."""
    lat, lon = record.get("decimalLatitude"), record.get("decimalLongitude")
    if lat is None or lon is None:
        return None
    return {
        "lat": round(math.floor(float(lat) / CELL) * CELL + CELL / 2, 2),
        "lon": round(math.floor(float(lon) / CELL) * CELL + CELL / 2, 2),
    }


def blocked_name(name: str) -> bool:
    return any(
        hashlib.sha256(part.encode("utf-8")).hexdigest() in BLOCKED_NAME_PARTS
        for part in re.findall(r"\w+", name.lower())
    )


def select(
    occurrences: list[dict[str, Any]], counters: dict[str, Counter[str]]
) -> list[dict[str, Any]]:
    """Höchstens 20 Nachweise je Art und drei je Person, je Nachweis das erste offene Foto."""
    chosen: list[dict[str, Any]] = []
    people = Counter[str]()
    for record in sorted(occurrences, key=lambda r: int(r["key"])):
        if len(chosen) >= PER_SPECIES:
            break
        if record.get("speciesKey") is None:
            counters["abgewiesen"]["ohne_art"] += 1
            continue
        if not licenses.acceptable(record.get("license"), licenses.OPEN_SET_1):
            counters["abgewiesen"]["lizenz_nachweis"] += 1
            continue
        person = str(record.get("recordedBy") or record.get("identifiedBy") or "unbekannt")
        if people[person] >= PER_PERSON:
            counters["abgewiesen"]["person_voll"] += 1
            continue
        medium = next(
            (
                m
                for m in record.get("media", [])
                if m.get("type") == "StillImage" and m.get("identifier")
            ),
            None,
        )
        if medium is None:
            counters["abgewiesen"]["ohne_foto"] += 1
            continue
        code = licenses.acceptable(medium.get("license"), licenses.OPEN_SET_1)
        if code is None:
            counters["abgewiesen"]["lizenz_foto"] += 1
            continue
        if blocked_name(
            f"{person} {medium.get('rightsHolder') or ''} {medium.get('creator') or ''}"
        ):
            counters["abgewiesen"]["name"] += 1
            continue
        people[person] += 1
        chosen.append({"record": record, "medium": medium, "license": code, "person": person})
    return chosen


async def build(ctx: Context) -> Manifest:
    folder = ctx.data(SLUG)
    taxa = species_list(ctx.repo_root)
    counters: dict[str, Counter[str]] = {"abgewiesen": Counter()}
    picked: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for position, taxon in enumerate(taxa, start=1):
        key = int(taxon["taxon_key"])
        cache = f"gbif-{key}.json"
        response = ctx.cached_json(SLUG, cache)
        if response is None:
            answer = await ctx.http.get(API, params=query(key))
            answer.raise_for_status()
            response = answer.json()
            ctx.store_json(SLUG, cache, response)
        for item in select(response.get("results", []), counters):
            picked.append((taxon, item))
        if position % 25 == 0:
            ctx.log(f"{SLUG}: {position} von {len(taxa)} Arten abgefragt")

    async def load(item: dict[str, Any]) -> tuple[str, str | None]:
        record = item["record"]
        target = folder / "bilder" / f"{record['key']}.jpg"
        url = media_url(item["medium"]["identifier"])
        try:
            return url, await fetch.download(ctx.http, url, target)
        except (httpx.HTTPError, ValueError):
            return url, None

    loaded = await bounded([partial(load, item) for _, item in picked])
    counters["abgewiesen"]["download"] += sum(1 for _, digest in loaded if digest is None)
    ctx.log(f"{SLUG}: {sum(1 for _, d in loaded if d)} Fotos geladen")
    files = {
        f"gbif-{item['record']['key']}": folder / "bilder" / f"{item['record']['key']}.jpg"
        for (_, item), (_, digest) in zip(picked, loaded, strict=True)
        if digest is not None
    }
    hashes = await phashes(files)
    groups = split.duplicate_groups(hashes)
    dropped = split.keep_first(groups)

    rows: list[tuple[str, dict[str, Any], dict[str, Any], str, str]] = []
    for (taxon, item), (url, digest) in zip(picked, loaded, strict=True):
        entry_id = f"gbif-{item['record']['key']}"
        if digest is None or entry_id in dropped:
            continue
        rows.append((entry_id, taxon, item, url, digest))
    parts = split.stratified(
        [(r[0], str(r[1]["taxon_key"])) for r in rows], fraction=0.4, seed=ctx.seed
    )
    entries = []
    for entry_id, taxon, item, url, digest in rows:
        record, medium = item["record"], item["medium"]
        entries.append(
            Entry(
                id=entry_id,
                source="gbif",
                external_id=str(record["key"]),
                media_url=url,
                file=f"bilder/{record['key']}.jpg",
                sha256=digest,
                license=item["license"],
                creator=str(medium.get("rightsHolder") or medium.get("creator") or item["person"]),
                source_dataset=f"iNaturalist Research-grade Observations, doi:{DATASET_DOI}",
                labels={
                    "taxon_key": int(taxon["taxon_key"]),
                    "name": taxon["canonical_name"],
                    "gattung": taxon.get("genus"),
                    "familie": taxon.get("family"),
                    "beobachtet": str(record.get("eventDate", ""))[:10],
                    "zelle": cell_of(record),
                    "beobachtung": record.get("references") or record.get("occurrenceID"),
                    "foto": medium.get("references"),
                    "phash": hashes[entry_id],
                },
                split=parts[entry_id],
                duplicate_group=groups.get(entry_id),
            )
        )
    per_species = Counter(e.labels["taxon_key"] for e in entries)
    counts = {
        "arten_angefragt": len(taxa),
        "arten_mit_eintrag": len(per_species),
        "arten_unter_20": sum(1 for t in taxa if per_species[int(t["taxon_key"])] < PER_SPECIES),
        "je_art_min": min(per_species.values()) if per_species else 0,
        "je_art_max": max(per_species.values()) if per_species else 0,
        "dubletten_entfernt": len(dropped),
        "personen": len({item["person"] for _, item in picked}),
        "abgewiesen": dict(sorted(counters["abgewiesen"].items())),
    }
    return finish(
        ctx,
        slug=SLUG,
        name=NAME,
        kind="SPECIES",
        selection={
            "kandidatenliste": "gefaesspflanzen-de",
            "arten": SPECIES,
            "je_art": PER_SPECIES,
            "je_person": PER_PERSON,
            "beobachtet_ab": SINCE,
            "lizenzen": sorted(licenses.OPEN_SET_1),
            "bildgroesse": SIZE,
            "abfrage": {k: v for k, v in query(0).items() if k != "taxonKey"},
            "kalibrieranteil": 0.4,
            "fundort_rasterzelle_grad": CELL,
            "dubletten_hamming_max": split.MAX_HAMMING,
        },
        sources=[
            Source(
                name="iNaturalist Research-grade Observations über GBIF",
                url=f"https://doi.org/{DATASET_DOI}",
                license="je Nachweis und Foto, hier nur CC0 1.0 und CC BY 4.0",
                citation=(
                    "iNaturalist contributors, iNaturalist (2026). iNaturalist Research-grade "
                    "Observations. iNaturalist.org. Occurrence dataset "
                    f"https://doi.org/{DATASET_DOI} accessed via GBIF.org on {ctx.now:%Y-%m-%d}."
                ),
                retrieved_at=ctx.now,
            )
        ],
        counts=counts,
        entries=entries,
    )
