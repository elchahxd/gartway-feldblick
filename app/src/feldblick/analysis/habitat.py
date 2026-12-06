"""Lebensraumkontext je Foto und Probefläche.

Der Kontext verbindet drei Angaben mit Belegen: die Landbedeckung am Ort und im
Umkreis aus ESA WorldCover, die Schutzgebiete am Ort und das nächste Schutzgebiet
laut BfN sowie den Lebensraumvorschlag aus dem Foto. Passen Vorschlag und
Landbedeckung nicht zusammen, hält der Kontext den Widerspruch fest und entscheidet
nicht zwischen beiden.

Eine Höhe wird nicht erhoben (siehe `docs/lebensraum.md`). Fällt ein Dienst aus,
bleibt die Angabe mit Grund leer, der Kontext entsteht trotzdem.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, cast

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import evidence, external
from feldblick.analysis.pathways import HabitatRules, active
from feldblick.config import Settings
from feldblick.db.models import EvidenceKind, HabitatContext, Job, Photo, Plot
from feldblick.errors import ExternalServiceError, ServiceDisabledError
from feldblick.geo import protected, worldcover
from feldblick.jobs.results import StoredFile, handles
from feldblick.logs import get_logger
from feldblick.worker import app_task
from feldblick_protokoll import HABITATS, HabitatPayload, ResultEnvelope

log = get_logger("feldblick.lebensraum")

TASK = "habitat_context"
HABITAT_LABELS: dict[str, tuple[str, str]] = {
    "gruenland": ("Grünland", "Grassland"),
    "acker": ("Acker", "Arable field"),
    "bluehstreifen": ("Blühstreifen", "Flower strip"),
    "saum_hecke": ("Saum und Hecke", "Field margin and hedgerow"),
    "wald": ("Wald", "Woodland"),
    "feuchtgebiet": ("Feuchtgebiet", "Wetland"),
    "siedlung": ("Siedlung", "Settlement"),
}
assert set(HABITAT_LABELS) == set(HABITATS)


def habitat_label(name: str) -> dict[str, str]:
    de, en = HABITAT_LABELS[name]
    return {"de": de, "en": en}


# --- Abgleich -------------------------------------------------------------------


@dataclass(frozen=True)
class Comparison:
    status: str
    photo: str | None
    probability: float | None
    fitting: list[str]
    landcover: list[int]

    def as_json(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "foto": self.photo,
            "wahrscheinlichkeit": self.probability,
            "passende_lebensraeume": self.fitting,
            "landbedeckung_klassen": self.landcover,
        }

    def sentence(self) -> str | None:
        """Satz für die Spalte `conflict`, nur bei einem Widerspruch."""
        if self.status != "widerspruch" or self.photo is None:
            return None
        classes = ", ".join(
            worldcover.CLASSES[c][0] for c in self.landcover if c in worldcover.CLASSES
        )
        return (
            f"Das Foto spricht automatisch für {HABITAT_LABELS[self.photo][0]} "
            f"({round((self.probability or 0) * 100)} Prozent), die Landbedeckung am Ort "
            f"laut ESA WorldCover ist {classes or 'ohne Angabe'}."
        )[:300]


def compare(
    scores: dict[str, float] | None, landcover: dict[str, Any] | None, rules: HabitatRules
) -> Comparison | None:
    """Gleicht den Lebensraumvorschlag mit der Landbedeckung ab.

    Zählt die Klasse am Ort und jede Klasse mit mindestens `min_share` Flächenanteil im
    Umkreis. Unter `min_confidence` gilt der Vorschlag als zu unsicher für einen Abgleich."""
    if not scores or not landcover or landcover.get("klasse") is None:
        return None
    top = max(HABITATS, key=lambda h: (scores.get(h, 0.0), h))
    probability = round(float(scores.get(top, 0.0)), 4)
    classes = [int(landcover["klasse"])]
    for code, share in (landcover.get("anteile") or {}).items():
        if float(share) >= rules.min_share and int(code) not in classes:
            classes.append(int(code))
    fitting: list[str] = []
    for code in classes:
        for name in rules.landcover.get(cast(Any, code), []):
            if name not in fitting:
                fitting.append(name)
    if probability < rules.min_confidence:
        status = "nicht_beurteilt"
    elif top in fitting:
        status = "uebereinstimmung"
    else:
        status = "widerspruch"
    return Comparison(status, top, probability, fitting, classes)


def _apply_comparison(context: HabitatContext, rules: HabitatRules) -> None:
    suggestion = dict(context.habitat_suggestion or {})
    result = compare(suggestion.get("werte"), context.landcover_composition or None, rules)
    if suggestion:
        suggestion["abgleich"] = result.as_json() if result else None
        context.habitat_suggestion = suggestion
    context.conflict = result.sentence() if result else None


# --- Ort ------------------------------------------------------------------------


@dataclass(frozen=True)
class Place:
    lon: float
    lat: float
    shape: Any
    radius_m: float
    project_id: uuid.UUID
    photo_id: uuid.UUID | None
    plot_id: uuid.UUID | None


async def place_of_photo(db: AsyncSession, photo: Photo) -> Place | None:
    row = (
        await db.execute(
            select(func.ST_X(Photo.location), func.ST_Y(Photo.location)).where(
                Photo.id == photo.id, Photo.location.is_not(None)
            )
        )
    ).first()
    if row is None:
        return None
    lon, lat = float(row[0]), float(row[1])
    return Place(
        lon,
        lat,
        func.ST_SetSRID(func.ST_MakePoint(lon, lat), 4326),
        worldcover.DEFAULT_RADIUS_M,
        photo.project_id,
        photo.id,
        None,
    )


async def place_of_plot(db: AsyncSession, plot: Plot, project_id: uuid.UUID) -> Place:
    """Mittelpunkt der Probefläche, Umkreis mindestens 250 m und mindestens bis zum Rand."""
    centre = func.ST_PointOnSurface(Plot.geom)
    lon, lat, reach = (
        await db.execute(
            select(
                func.ST_X(centre),
                func.ST_Y(centre),
                func.ST_MaxDistance(
                    func.ST_Transform(Plot.geom, 3857), func.ST_Transform(centre, 3857)
                )
                * func.cos(func.radians(func.ST_Y(centre))),
            ).where(Plot.id == plot.id)
        )
    ).one()
    shape = select(Plot.geom).where(Plot.id == plot.id).scalar_subquery()
    radius = max(worldcover.DEFAULT_RADIUS_M, float(reach or 0.0))
    return Place(float(lon), float(lat), shape, round(radius, 1), project_id, None, plot.id)


# --- Aufgabe -------------------------------------------------------------------


async def _landcover(
    db: AsyncSession, settings: Settings, place: Place
) -> tuple[dict[str, Any], uuid.UUID | None]:
    try:
        async with external.client() as http:
            found = await worldcover.read_landcover(
                db, settings, http, place.lat, place.lon, place.radius_m
            )
    except ServiceDisabledError:
        return {"status": "abgeschaltet", "quelle": "ESA WorldCover"}, None
    except ExternalServiceError:
        return {"status": "nicht_erreichbar", "quelle": "ESA WorldCover"}, None
    except (ValueError, KeyError, IndexError) as exc:
        log.warning("landbedeckung_unlesbar", extra={"fehler": type(exc).__name__})
        return {"status": "nicht_lesbar", "quelle": "ESA WorldCover"}, None
    content = found.as_json() | {
        "status": "ok",
        "quelle": "ESA WorldCover 10 m 2021 v200",
        "zwischenspeicher": found.from_cache,
    }
    evidence_id = await evidence.store(
        db,
        kind=EvidenceKind.LANDCOVER,
        source="ESA WorldCover",
        title=f"Landbedeckung im Umkreis von {round(found.radius_m)} m",
        citation=worldcover.CITATION,
        license_=worldcover.LICENSE,
        url=found.url,
        content=content | {"pruefsummen": found.checksums},
        project_id=place.project_id,
        photo_id=place.photo_id,
    )
    return content, evidence_id


async def _protected(
    db: AsyncSession, place: Place
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[uuid.UUID], bool]:
    if not await protected.imported(db):
        return [], None, [], False
    inside = await protected.containing(db, place.shape)
    near = await protected.nearest(db, place.lon, place.lat, exclude=[h.id for h in inside])
    ids: list[uuid.UUID] = []
    for hit in [*inside, *([near] if near else [])]:
        content = hit.as_json()
        content.pop("abstand_m", None)
        ids.append(
            await evidence.store(
                db,
                kind=EvidenceKind.PROTECTED_AREA,
                source=protected.SOURCE,
                title=f"{protected.category_label(hit.category)['de']} {hit.name}",
                citation=protected.citation(hit.imported_at),
                license_=protected.LICENSE,
                url=None,
                content=content,
                project_id=place.project_id,
                photo_id=place.photo_id,
            )
        )
    return [h.as_json() for h in inside], near.as_json() if near else None, ids, True


async def _plot_suggestion(db: AsyncSession, plot_id: uuid.UUID) -> dict[str, Any] | None:
    """Mittel der Lebensraumvorschläge aus den Fotos der Probefläche."""
    rows = list(
        await db.scalars(
            select(HabitatContext.habitat_suggestion)
            .join(Photo, Photo.id == HabitatContext.photo_id)
            .where(
                Photo.plot_id == plot_id,
                HabitatContext.current,
                HabitatContext.habitat_suggestion.is_not(None),
            )
        )
    )
    values = [r["werte"] for r in rows if r and r.get("werte")]
    if not values:
        return None
    mean = {h: round(sum(float(v.get(h, 0.0)) for v in values) / len(values), 6) for h in HABITATS}
    top = max(HABITATS, key=lambda h: (mean[h], h))
    return {
        "werte": mean,
        "vorschlag": top,
        "wahrscheinlichkeit": mean[top],
        "fotos": len(values),
        "automatisch": True,
        "herkunft": "mittel_der_fotos",
    }


async def _current(
    db: AsyncSession, photo_id: uuid.UUID | None, plot_id: uuid.UUID | None
) -> HabitatContext | None:
    query = select(HabitatContext).where(HabitatContext.current)
    if photo_id is not None:
        query = query.where(HabitatContext.photo_id == photo_id)
    else:
        query = query.where(HabitatContext.plot_id == plot_id, HabitatContext.photo_id.is_(None))
    return cast(
        HabitatContext | None,
        await db.scalar(query.order_by(HabitatContext.created_at.desc()).limit(1)),
    )


async def build(db: AsyncSession, settings: Settings, place: Place) -> HabitatContext:
    """Legt einen neuen aktuellen Kontext an. Ein vorhandener Vorschlag wird übernommen."""
    previous = await _current(db, place.photo_id, place.plot_id)
    landcover, landcover_id = await _landcover(db, settings, place)
    inside, near, area_ids, imported = await _protected(db, place)
    if place.plot_id is not None and place.photo_id is None:
        suggestion = await _plot_suggestion(db, place.plot_id)
    else:
        suggestion = previous.habitat_suggestion if previous else None
    evidence_ids = [str(i) for i in ([landcover_id] if landcover_id else []) + area_ids]
    if previous is not None:
        await db.execute(
            update(HabitatContext).where(HabitatContext.id == previous.id).values(current=False)
        )
    context = HabitatContext(
        photo_id=place.photo_id,
        plot_id=place.plot_id,
        landcover_class=str(landcover["klasse"]) if landcover.get("klasse") else None,
        landcover_composition=landcover,
        protected_areas=inside,
        nearest_protected_area=near
        if near
        else ({"status": "nicht_importiert"} if not imported else None),
        elevation_m=None,
        habitat_suggestion=suggestion,
        evidence_ids=evidence_ids,
        current=True,
    )
    _apply_comparison(context, active().habitat)
    db.add(context)
    await db.flush()
    return context


@app_task(TASK)
async def run(db: AsyncSession, settings: Settings, job: Job) -> dict[str, Any]:
    """Lebensraumkontext eines Fotos oder einer Probefläche."""
    if job.params.get("plot_id"):
        plot = await db.get(Plot, uuid.UUID(str(job.params["plot_id"])))
        if plot is None or job.project_id is None:
            return {"ohne_ort": True}
        place: Place | None = await place_of_plot(db, plot, job.project_id)
    else:
        photo = await db.get(Photo, job.photo_id, with_for_update=True) if job.photo_id else None
        place = await place_of_photo(db, photo) if photo else None
    if place is None:
        return {"ohne_ort": True}
    context = await build(db, settings, place)
    return {
        "kontext_id": str(context.id),
        "landbedeckung": context.landcover_composition.get("status"),
        "schutzgebiete": len(context.protected_areas),
        "widerspruch": context.conflict is not None,
    }


@handles("habitat")
async def take_habitat(
    db: Any, job: Job, envelope: ResultEnvelope, _files: dict[str, StoredFile]
) -> None:
    """Übernimmt den Lebensraumvorschlag in den aktuellen Kontext des Fotos."""
    payload = cast(HabitatPayload, envelope.payload)
    if job.photo_id is None:
        return
    photo = await db.get(Photo, job.photo_id, with_for_update=True)
    if photo is None:
        return
    scores = {str(k): float(v) for k, v in payload.scores.items()}
    top = max(HABITATS, key=lambda h: (scores[h], h))
    suggestion = {
        "werte": scores,
        "vorschlag": top,
        "wahrscheinlichkeit": round(scores[top], 4),
        "prompt_set": payload.prompt_set,
        "auftrag": str(job.id),
        "modell": envelope.model.name,
        "revision": envelope.model.revision,
        "startwert": envelope.seed,
        "codeversion": envelope.code_version,
        "automatisch": True,
    }
    context = await _current(db, photo.id, None)
    if context is None:
        context = HabitatContext(photo_id=photo.id, plot_id=photo.plot_id, current=True)
        context.landcover_composition = {"status": "ausstehend"}
        context.protected_areas = []
        context.evidence_ids = []
        db.add(context)
    context.habitat_suggestion = suggestion
    _apply_comparison(context, active().habitat)
    await db.flush()
