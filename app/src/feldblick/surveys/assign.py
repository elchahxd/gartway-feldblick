"""Zuordnung von Fotos zu Probeflächen über den Aufnahmeort.

Ein Foto mit Ort gehört zu der Probefläche seiner Erhebung, in der es liegt. Liegt es in
keiner, zählt die nächste Probefläche innerhalb eines Puffers aus der Genauigkeit des
Ortes (höchstens `MAX_BUFFER_M`). Kommen mehrere in Frage, wird die nächste gewählt und
die Zuordnung als mehrdeutig vermerkt. Eine Zuordnung von Hand bleibt bestehen. Weicht der
Ort von ihr ab, steht die Abweichung beim Foto.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import Photo, Plot, Provenance

MAX_BUFFER_M = 30.0


@dataclass(frozen=True)
class Assignment:
    photo_id: str
    plot_id: str | None
    status: str  # zugeordnet, mehrdeutig, ausserhalb, ohne_ort, von_hand, abweichung
    note: str | None = None

    def as_json(self) -> dict[str, str | None]:
        return {
            "photo_id": self.photo_id,
            "plot_id": self.plot_id,
            "status": self.status,
            "note": self.note,
        }


async def candidates(
    db: AsyncSession, photo: Photo, buffer_m: float
) -> list[tuple[uuid.UUID, str, float]]:
    """Probeflächen der Erhebung im Puffer um den Ort, nächste zuerst, mit Abstand in Metern."""
    geography = func.geography
    distance = func.ST_Distance(geography(Plot.geom), geography(Photo.location))
    rows = await db.execute(
        select(Plot.id, Plot.code, distance)
        .select_from(Plot)
        .join(Photo, Photo.id == photo.id)
        .where(
            Plot.survey_id == photo.survey_id,
            func.ST_DWithin(geography(Plot.geom), geography(Photo.location), buffer_m),
        )
        .order_by(distance, Plot.code)
    )
    return [(r[0], r[1], float(r[2])) for r in rows]


def buffer_for(photo: Photo) -> float:
    return min(float(photo.location_accuracy_m or 0.0), MAX_BUFFER_M)


async def assign_photo(db: AsyncSession, photo: Photo) -> Assignment:
    """Ordnet ein Foto zu oder vermerkt, warum nicht. Ändert nur Zuordnungen über den Ort."""
    if photo.survey_id is None or photo.location is None:
        return Assignment(str(photo.id), _id(photo.plot_id), "ohne_ort")
    found = await candidates(db, photo, buffer_for(photo))
    manual = photo.plot_id is not None and photo.plot_source is Provenance.REVIEW
    if manual:
        # Die Wahl passt, wenn die gewählte Fläche dem Ort so nah ist wie die nächste,
        # in der Schnittmenge zweier Flächen also jede von beiden.
        chosen = [c for c in found if c[0] == photo.plot_id]
        if found and not (chosen and chosen[0][2] <= found[0][2]):
            nearest = found[0]
            note = (
                f"Der Aufnahmeort liegt in Probefläche {nearest[1]}."
                if nearest[2] == 0.0
                else f"Der Aufnahmeort liegt am nächsten an Probefläche {nearest[1]}."
            )
            photo.plot_note = note
            return Assignment(str(photo.id), _id(photo.plot_id), "abweichung", note)
        photo.plot_note = None
        return Assignment(str(photo.id), _id(photo.plot_id), "von_hand")
    if not found:
        photo.plot_id = None
        photo.plot_source = None
        photo.plot_note = "Der Aufnahmeort liegt in keiner Probefläche."
        return Assignment(str(photo.id), None, "ausserhalb", photo.plot_note)
    plot_id, _code, distance = found[0]
    photo.plot_id = plot_id
    photo.plot_source = Provenance.EXIF
    inside = [c for c in found if c[2] == 0.0]
    if len(found) > 1 and len(inside) != 1:
        others = ", ".join(c[1] for c in found[1:4])
        photo.plot_note = f"Mehrdeutig, auch {others} liegt im Puffer der Ortsgenauigkeit."
        return Assignment(str(photo.id), str(plot_id), "mehrdeutig", photo.plot_note)
    photo.plot_note = (
        None
        if distance == 0.0
        else f"Zugeordnet über den Puffer, {distance:.1f} m entfernt.".replace(".", ",", 1)
    )
    return Assignment(str(photo.id), str(plot_id), "zugeordnet", photo.plot_note)


def _id(value: uuid.UUID | None) -> str | None:
    return str(value) if value else None
