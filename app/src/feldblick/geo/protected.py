"""Schutzgebiete des Bundesamtes für Naturschutz (BfN) aus dem WFS nach PostGIS.

Der Import fragt je Kategorie eine Ebene des WFS mit `GetFeature` ab, als GeoJSON in
WGS84 und seitenweise mit `count` und `startIndex`. Die Ebenennamen stammen aus der
öffentlichen Beschreibung des Dienstes. Aus der Entwicklungsumgebung war der Dienst
nicht erreichbar, deshalb lassen sie sich beim Aufruf überschreiben.

Zur Laufzeit fragt die Anwendung den Dienst nicht ab. Sie sucht nur in der Tabelle
`protected_area`, welche Gebiete einen Ort enthalten und welches Gebiet am nächsten
liegt. Abstände rechnet sie in der UTM-Zone des Ortes. Aussagen zum Schutzstatus
erscheinen immer mit Quelle, also „laut BfN“.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.db.models import ProtectedArea
from feldblick.errors import ExternalServiceError, ServiceDisabledError
from feldblick.external import USER_AGENT, switches
from feldblick.geo import utm_epsg
from feldblick.jobs import queue
from feldblick.logs import get_logger

log = get_logger("feldblick.schutzgebiete")

SERVICE = "bfn"
SOURCE = "BfN"
LICENSE = "dl-de/by-2-0"
LICENSE_URL = "https://www.govdata.de/dl-de/by-2-0"
PAGE_SIZE = 1000
MAX_PAGES = 500
NEAREST_CANDIDATES = 10
# Deutschland mit Rand, in Grad. Liegen Koordinaten außerhalb und vertauscht innerhalb,
# hat der Dienst Breite und Länge in umgekehrter Folge geliefert.
LON_RANGE = (5.0, 16.0)
LAT_RANGE = (47.0, 56.0)


@dataclass(frozen=True)
class Category:
    code: str
    de: str
    en: str
    layer: str


# Ebenen nach der öffentlichen Beschreibung des Dienstes, nicht gegen den Dienst geprüft.
CATEGORIES: tuple[Category, ...] = (
    Category(
        "NSG", "Naturschutzgebiet", "Nature reserve", "bfn_sch_Schutzgebiet:Naturschutzgebiete"
    ),
    Category(
        "FFH",
        "FFH-Gebiet",
        "Habitats Directive site",
        "bfn_sch_Schutzgebiet:Fauna_Flora_Habitat_Gebiete",
    ),
    Category(
        "VSG",
        "Vogelschutzgebiet",
        "Birds Directive site",
        "bfn_sch_Schutzgebiet:Vogelschutzgebiete",
    ),
    Category("NLP", "Nationalpark", "National park", "bfn_sch_Schutzgebiet:Nationalparke"),
    Category(
        "BR",
        "Biosphärenreservat",
        "Biosphere reserve",
        "bfn_sch_Schutzgebiet:Biosphaerenreservate",
    ),
    Category(
        "LSG",
        "Landschaftsschutzgebiet",
        "Landscape protection area",
        "bfn_sch_Schutzgebiet:Landschaftsschutzgebiete",
    ),
)
BY_CODE = {c.code: c for c in CATEGORIES}

ID_FIELDS = ("SITECODE", "CDDA_CODE", "GEBIETSNR", "KENNUNG", "CODE", "ID", "id")
NAME_FIELDS = ("NAME", "GEBIETSNAME", "Name", "name", "SITENAME")


def citation(imported_at: datetime) -> str:
    return (
        f"Schutzgebiete in Deutschland, Bundesamt für Naturschutz (BfN), {LICENSE}, "
        f"importiert am {imported_at:%d.%m.%Y}"
    )


def category_label(code: str) -> dict[str, str]:
    category = BY_CODE.get(code)
    return {"de": category.de, "en": category.en} if category else {"de": code, "en": code}


# --- Import -------------------------------------------------------------------


@dataclass
class LayerResult:
    category: str
    layer: str
    features: int = 0
    pages: int = 0
    swapped_axes: int = 0
    skipped: int = 0
    sha256: str = ""


@dataclass
class ImportResult:
    url: str
    retrieved_at: datetime
    layers: list[LayerResult] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(layer.features for layer in self.layers)

    def manifest(self) -> dict[str, Any]:
        return {
            "quelle": "Bundesamt für Naturschutz (BfN), Schutzgebiete in Deutschland",
            "dienst": self.url,
            "lizenz": LICENSE,
            "lizenz_url": LICENSE_URL,
            "zitierweise": citation(self.retrieved_at),
            "abgerufen_am": self.retrieved_at.isoformat(),
            "objekte": self.total,
            "ebenen": [
                {
                    "kategorie": layer.category,
                    "ebene": layer.layer,
                    "objekte": layer.features,
                    "seiten": layer.pages,
                    "uebersprungen": layer.skipped,
                    "achsen_getauscht": layer.swapped_axes,
                    "sha256": layer.sha256,
                }
                for layer in self.layers
            ],
        }


def _positions(geometry: dict[str, Any]) -> Iterable[list[float]]:
    coordinates = geometry.get("coordinates") or []
    if geometry.get("type") == "Polygon":
        coordinates = [coordinates]
    for polygon in coordinates:
        for ring in polygon:
            yield from ring


def _swap(geometry: dict[str, Any]) -> dict[str, Any]:
    def flip(value: Any) -> Any:
        if value and isinstance(value[0], int | float):
            return [value[1], value[0], *value[2:]]
        return [flip(v) for v in value]

    return {**geometry, "coordinates": flip(geometry["coordinates"])}


def normalize_axes(geometry: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Vertauscht Breite und Länge, wenn die Koordinaten erkennbar in Folge Breite, Länge stehen.

    Die Bereiche für Deutschland überschneiden sich nicht, die Erkennung ist eindeutig."""
    first = next(iter(_positions(geometry)), None)
    if first is None:
        return geometry, False
    x, y = first[0], first[1]
    looks_swapped = LAT_RANGE[0] <= x <= LAT_RANGE[1] and LON_RANGE[0] <= y <= LON_RANGE[1]
    return (_swap(geometry), True) if looks_swapped else (geometry, False)


def _first(properties: dict[str, Any], names: tuple[str, ...]) -> str | None:
    for name in names:
        value = properties.get(name)
        if value not in (None, ""):
            return str(value)
    return None


def feature_row(feature: dict[str, Any]) -> tuple[str, str, dict[str, Any], dict[str, Any]] | None:
    """Kennung, Name, Eigenschaften und Geometrie eines GeoJSON-Objekts, sonst None."""
    geometry = feature.get("geometry") or {}
    if geometry.get("type") not in ("Polygon", "MultiPolygon"):
        return None
    properties = dict(feature.get("properties") or {})
    source_id = _first(properties, ID_FIELDS) or (str(feature["id"]) if feature.get("id") else None)
    if source_id is None:
        return None
    name = _first(properties, NAME_FIELDS) or source_id
    return source_id[:120], name[:300], properties, geometry


def _request_params(layer: str, start: int) -> dict[str, str]:
    return {
        "SERVICE": "WFS",
        "VERSION": "2.0.0",
        "REQUEST": "GetFeature",
        "TYPENAMES": layer,
        "OUTPUTFORMAT": "application/json",
        "SRSNAME": "EPSG:4326",
        "COUNT": str(PAGE_SIZE),
        "STARTINDEX": str(start),
    }


async def _store(
    db: AsyncSession, category: str, rows: list[tuple[str, str, dict[str, Any], dict[str, Any]]]
) -> None:
    for source_id, name, properties, geometry in rows:
        shape = func.ST_Multi(
            func.ST_CollectionExtract(
                func.ST_MakeValid(
                    func.ST_SetSRID(
                        func.ST_Force2D(func.ST_GeomFromGeoJSON(json.dumps(geometry))), 4326
                    )
                ),
                3,
            )
        )
        statement = insert(ProtectedArea).values(
            source=SOURCE,
            category=category,
            source_id=source_id,
            name=name,
            geom=shape,
            properties=properties,
            imported_at=func.now(),
        )
        await db.execute(
            statement.on_conflict_do_update(
                constraint="protected_area_source",
                set_={
                    "name": statement.excluded.name,
                    "geom": statement.excluded.geom,
                    "properties": statement.excluded.properties,
                    "imported_at": statement.excluded.imported_at,
                },
            )
        )


async def import_layer(
    db: AsyncSession, http: httpx.AsyncClient, url: str, category: Category
) -> LayerResult:
    """Lädt eine Ebene seitenweise und schreibt sie in `protected_area`."""
    result = LayerResult(category=category.code, layer=category.layer)
    digest = hashlib.sha256()
    start = 0
    for _ in range(MAX_PAGES):
        try:
            response = await http.get(
                url,
                params=_request_params(category.layer, start),
                headers={"user-agent": USER_AGENT, "accept": "application/json"},
                timeout=120,
            )
            response.raise_for_status()
            content = response.json()
        except (httpx.HTTPError, ValueError):
            log.warning("wfs_fehler", extra={"ebene": category.layer, "start": start})
            raise ExternalServiceError(SERVICE) from None
        digest.update(response.content)
        features = content.get("features") or []
        rows = []
        for feature in features:
            row = feature_row(feature)
            if row is None:
                result.skipped += 1
                continue
            geometry, swapped = normalize_axes(row[3])
            result.swapped_axes += int(swapped)
            rows.append((row[0], row[1], row[2], geometry))
        await _store(db, category.code, rows)
        result.features += len(rows)
        result.pages += 1
        if len(features) < PAGE_SIZE:
            break
        start += len(features)
    result.sha256 = digest.hexdigest()
    return result


async def import_all(
    db: AsyncSession,
    settings: Settings,
    http: httpx.AsyncClient,
    categories: Iterable[Category] = CATEGORIES,
) -> ImportResult:
    if not await switches.service_enabled(db, settings, SERVICE):
        raise ServiceDisabledError(SERVICE)
    result = ImportResult(url=settings.bfn_wfs_url, retrieved_at=await queue.db_now(db))
    for category in categories:
        layer = await import_layer(db, http, settings.bfn_wfs_url, category)
        log.info("schutzgebiete_ebene", extra={"ebene": category.layer, "objekte": layer.features})
        result.layers.append(layer)
    return result


def write_manifest(path: Path, result: ImportResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result.manifest(), ensure_ascii=False, indent=2) + "\n", "utf-8")


# --- Abfragen -------------------------------------------------------------------


@dataclass(frozen=True)
class AreaHit:
    id: str
    category: str
    name: str
    source_id: str
    source: str
    imported_at: datetime
    distance_m: float | None = None

    def as_json(self) -> dict[str, Any]:
        value: dict[str, Any] = {
            "id": self.id,
            "kategorie": self.category,
            "kategorie_name": category_label(self.category),
            "name": self.name,
            "kennung": self.source_id,
            "quelle": self.source,
            "angabe": f"laut {self.source}",
            "importiert_am": self.imported_at.isoformat(),
        }
        if self.distance_m is not None:
            value["abstand_m"] = round(self.distance_m, 1)
        return value


def _hit(row: Any, distance: float | None = None) -> AreaHit:
    return AreaHit(
        id=str(row.id),
        category=row.category,
        name=row.name,
        source_id=row.source_id,
        source=row.source,
        imported_at=row.imported_at,
        distance_m=distance,
    )


async def imported(db: AsyncSession) -> bool:
    return bool(await db.scalar(select(func.count()).select_from(ProtectedArea)))


def _point(lon: float, lat: float) -> Any:
    return func.ST_SetSRID(func.ST_MakePoint(lon, lat), 4326)


async def containing(db: AsyncSession, shape: Any) -> list[AreaHit]:
    """Schutzgebiete, die den Ort enthalten oder die Fläche schneiden."""
    rows = await db.execute(
        select(ProtectedArea)
        .where(func.ST_Intersects(ProtectedArea.geom, shape))
        .order_by(ProtectedArea.category, ProtectedArea.name)
    )
    return [_hit(r) for r in rows.scalars()]


async def nearest(
    db: AsyncSession, lon: float, lat: float, exclude: Iterable[str] = ()
) -> AreaHit | None:
    """Nächstes Schutzgebiet, das den Ort nicht enthält, mit Abstand in Metern in UTM.

    Die Vorauswahl nach Abstand in Grad nutzt den räumlichen Index, die Entscheidung
    fällt nach dem Abstand in der UTM-Zone des Ortes."""
    point = _point(lon, lat)
    epsg = utm_epsg(lon, lat)
    excluded = [*exclude]
    query = select(ProtectedArea).order_by(ProtectedArea.geom.op("<->")(point))
    if excluded:
        query = query.where(ProtectedArea.id.not_in(excluded))
    candidates = query.limit(NEAREST_CANDIDATES).subquery()
    distance = func.ST_Distance(
        func.ST_Transform(candidates.c.geom, epsg), func.ST_Transform(point, epsg)
    ).label("distance")
    row = (
        await db.execute(
            select(candidates, distance).order_by(distance, candidates.c.name).limit(1)
        )
    ).first()
    if row is None:
        return None
    return _hit(row, float(row.distance))


async def map_features(
    db: AsyncSession,
    bbox: tuple[float, float, float, float],
    categories: Iterable[str] | None,
    limit: int,
) -> tuple[list[dict[str, Any]], bool]:
    """Vereinfachte Umrisse für die Karte als GeoJSON-Objekte in WGS84."""
    west, south, east, north = bbox
    envelope = func.ST_MakeEnvelope(west, south, east, north, 4326)
    tolerance = max(east - west, north - south) / 2000
    shape = func.ST_AsGeoJSON(
        func.ST_SimplifyPreserveTopology(
            func.ST_Intersection(ProtectedArea.geom, envelope), tolerance
        ),
        6,
    )
    query = select(ProtectedArea, shape.label("shape")).where(
        ProtectedArea.geom.op("&&")(envelope), func.ST_Intersects(ProtectedArea.geom, envelope)
    )
    codes = list(categories or [])
    if codes:
        query = query.where(ProtectedArea.category.in_(codes))
    rows = (
        await db.execute(
            query.order_by(ProtectedArea.category, ProtectedArea.name).limit(limit + 1)
        )
    ).all()
    features = [
        {
            "type": "Feature",
            "id": str(area.id),
            "geometry": json.loads(geojson),
            "properties": {
                "kategorie": area.category,
                "kategorie_name": category_label(area.category),
                "name": area.name,
                "kennung": area.source_id,
                "quelle": area.source,
            },
        }
        for area, geojson in rows[:limit]
    ]
    return features, len(rows) > limit
