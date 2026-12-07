"""Liste sensibler Taxa einer Instanz.

Die Liste wird von Hand gepflegt oder aus einer Datei mit Quelle und Lizenz übernommen. Für ein
Taxon der Liste verallgemeinern öffentliche Ansichten und Exporte die Koordinaten auf das Raster
`sensitive_grid_degrees` der Instanz. Die Spalte `taxon.sensitive` folgt der Liste, damit Export,
Begutachtung und Freigabe dieselbe Angabe lesen.

Eine Datei ist JSON (`{"taxa": [{"name": …} oder {"gbif_key": …}]}`) oder CSV mit einer Spalte
`name` oder `gbif_key`. Namen werden nur in den bekannten Taxa der Instanz gesucht, es geht keine
Anfrage an einen externen Dienst. Unbekannte Einträge nennt das Ergebnis.
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import (
    ResultStatus,
    SensitiveTaxon,
    SpeciesPrediction,
    StructureCluster,
    StructureResult,
    Taxon,
)

HAND = "hand"
FILE = "datei"
MAX_ROWS = 5000
MAX_BYTES = 2_000_000
# Größter Schlüssel, wie bei Kennungen der Schnittstelle.
GBIF_KEY_MAX = 2**53 - 1

# Datenlizenzen, unter denen eine Liste übernommen werden darf. Keine NC- und ND-Lizenzen.
LICENSES = ("CC0-1.0", "CC-BY-4.0", "dl-de/zero-2-0", "dl-de/by-2-0", "ODC-PDDL-1.0")


class ListError(ValueError):
    """Datei oder Angaben lassen sich nicht übernehmen."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class ImportResult:
    added: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Entry:
    name: str | None = None
    gbif_key: int | None = None

    @property
    def label(self) -> str:
        return self.name or str(self.gbif_key)


def parse(content: bytes, file_name: str) -> list[Entry]:
    """Einträge aus JSON oder CSV. Leere Zeilen fallen weg, doppelte zählen einmal."""
    if len(content) > MAX_BYTES:
        raise ListError("datei_zu_gross")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ListError("datei_unlesbar") from None
    rows: list[dict[str, Any]]
    if file_name.lower().endswith(".json"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            raise ListError("datei_unlesbar") from None
        raw = data.get("taxa") if isinstance(data, dict) else data
        if not isinstance(raw, list):
            raise ListError("datei_unlesbar")
        rows = [r if isinstance(r, dict) else {"name": r} for r in raw]
    else:
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or not {"name", "gbif_key"} & set(reader.fieldnames):
            raise ListError("spalte_fehlt")
        rows = list(reader)
    entries: list[Entry] = []
    for row in rows:
        name = " ".join(str(row.get("name") or "").split()) or None
        key_text = str(row.get("gbif_key") or "").strip()
        if key_text and not (
            key_text.isascii() and key_text.isdigit() and 1 <= int(key_text) <= GBIF_KEY_MAX
        ):
            raise ListError("gbif_key_ungueltig")
        entry = Entry(name, int(key_text) if key_text else None)
        if (entry.name or entry.gbif_key) and entry not in entries:
            entries.append(entry)
    if not entries:
        raise ListError("datei_leer")
    if len(entries) > MAX_ROWS:
        raise ListError("datei_zu_gross")
    return entries


async def find(db: AsyncSession, entry: Entry) -> Taxon | None:
    """Taxon zu einem Eintrag, nach GBIF-Schlüssel oder nach Namen ohne Autor."""
    if entry.gbif_key is not None:
        return await db.scalar(select(Taxon).where(Taxon.gbif_key == entry.gbif_key))
    if entry.name is None:
        return None
    lowered = entry.name.lower()
    return await db.scalar(
        select(Taxon)
        .where(
            (func.lower(Taxon.canonical_name) == lowered)
            | (func.lower(Taxon.scientific_name) == lowered)
        )
        .order_by(Taxon.id)
        .limit(1)
    )


async def add(
    db: AsyncSession,
    taxon: Taxon,
    *,
    origin: str,
    source: str,
    license: str | None,
    note: str | None,
    actor: uuid.UUID | None,
) -> SensitiveTaxon | None:
    """Nimmt ein Taxon in die Liste auf. None, wenn es schon darin steht."""
    present = await db.scalar(select(SensitiveTaxon).where(SensitiveTaxon.taxon_id == taxon.id))
    if present is not None:
        return None
    entry = SensitiveTaxon(
        taxon_id=taxon.id,
        origin=origin,
        source=source,
        license=license,
        note=note,
        created_by=actor,
    )
    db.add(entry)
    taxon.sensitive = True
    await db.flush()
    await db.refresh(entry)
    return entry


async def remove(db: AsyncSession, entry: SensitiveTaxon) -> None:
    taxon = await db.get(Taxon, entry.taxon_id)
    if taxon is not None:
        taxon.sensitive = False
    await db.delete(entry)
    await db.flush()


async def import_entries(
    db: AsyncSession,
    entries: list[Entry],
    *,
    source: str,
    license: str,
    actor: uuid.UUID | None,
) -> ImportResult:
    """Übernimmt Einträge aus einer Datei mit Quelle und Lizenz."""
    if license not in LICENSES:
        raise ListError("lizenz_nicht_offen")
    if not source.strip():
        raise ListError("quelle_fehlt")
    result = ImportResult()
    for entry in entries:
        taxon = await find(db, entry)
        if taxon is None:
            result.unknown.append(entry.label)
            continue
        added = await add(
            db,
            taxon,
            origin=FILE,
            source=source.strip(),
            license=license,
            note=None,
            actor=actor,
        )
        (result.added if added is not None else result.kept).append(taxon.canonical_name)
    return result


async def protection_required(db: AsyncSession, photo_ids: Select[Any]) -> bool:
    """Ob die Orte dieser Fotos nur verallgemeinert erscheinen dürfen.

    Freigabe und Export fragen hier, bevor sie ihre Darstellung wählen. Es zählt jede aktuelle
    fachliche Zuordnung eines sensiblen Taxons zu einem der Fotos, unabhängig von Probefläche,
    Status der Begutachtung und Optionen der Darstellung. Das sind bei Artbestimmungen das
    vorgeschlagene und das von Fachleuten gesetzte Taxon, jedes Mitglied der Vorhersagemenge und
    der erste Kandidat des Modells, dazu benannte Cluster der Strukturanalyse, aus denen auch die
    Deckungsanteile der Probeflächen stammen. Verworfene Artbestimmungen zählen nicht.
    """
    sensitive = list(await db.execute(select(Taxon.id, Taxon.gbif_key).where(Taxon.sensitive)))
    if not sensitive:
        return False
    ids = {row[0] for row in sensitive}
    keys = {int(row[1]) for row in sensitive if row[1] is not None}
    cluster = await db.scalar(
        select(StructureCluster.id)
        .join(StructureResult, StructureResult.id == StructureCluster.result_id)
        .where(
            StructureResult.photo_id.in_(photo_ids),
            StructureResult.current,
            StructureCluster.label_taxon_id.in_(ids),
        )
        .limit(1)
    )
    if cluster is not None:
        return True
    current = (
        SpeciesPrediction.photo_id.in_(photo_ids),
        SpeciesPrediction.current,
        SpeciesPrediction.status != ResultStatus.REJECTED,
    )
    direct = await db.scalar(
        select(SpeciesPrediction.id)
        .where(
            *current,
            or_(SpeciesPrediction.top_taxon_id.in_(ids), SpeciesPrediction.final_taxon_id.in_(ids)),
        )
        .limit(1)
    )
    if direct is not None:
        return True
    if not keys:
        return False
    first = SpeciesPrediction.candidates[0]["taxon_key"].astext
    rows = await db.execute(select(SpeciesPrediction.prediction_set, first).where(*current))
    for members, candidate in rows:
        named = {*members, candidate} - {None, ""}
        if any(_key(value) in keys for value in named):
            return True
    return False


def _key(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
