"""Wahl der Kandidatenliste je Artbestimmung.

Die Regeln stehen in `config/analysewege.yaml` unter `species_lists`. Vorrang hat die Gruppe
einer Markierung, aus der ein Ausschnitt stammt, dann die Liste, die ein Projekt festlegt, dann
das Motiv der Bildzuordnung für die dort genannten Aufnahmearten. Sonst gilt die Standardliste.
Ist die gewählte Liste nicht geladen, gilt ebenfalls die Standardliste. Der Auftrag trägt die
Liste und den Grund der Wahl, die Bestimmung übernimmt beides.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis.pathways import SpeciesLists
from feldblick.db.models import CandidateList, Detection, Photo, Project

DETECTION = "markierung"
PROJECT = "projekt"
SUBJECT = "bildzuordnung"
DEFAULT = "standard"


@dataclass(frozen=True)
class Choice:
    slug: str
    reason: str
    detail: dict[str, Any] = field(default_factory=dict)

    def params(self) -> dict[str, Any]:
        choice = {"grund": self.reason, **self.detail}
        return {"candidate_list": self.slug, "kandidatenliste": choice}


def top_subject(scores: dict[str, Any] | None) -> tuple[str, float] | None:
    if not scores:
        return None
    name = max(scores, key=lambda k: float(scores[k]))
    return name, float(scores[name])


def decide(
    rules: SpeciesLists,
    loaded: set[str],
    *,
    capture_kind: str | None = None,
    subjects: dict[str, Any] | None = None,
    project_list: str | None = None,
    detection_group: str | None = None,
) -> Choice:
    """Liste nach Vorrang. `loaded` sind die Kennungen der geladenen Listen."""
    wanted: Choice | None = None
    if detection_group and detection_group in rules.detection_groups:
        wanted = Choice(
            rules.detection_groups[detection_group],
            DETECTION,
            {"markierungsgruppe": detection_group},
        )
    elif project_list:
        wanted = Choice(project_list, PROJECT)
    elif capture_kind in rules.capture_kinds:
        top = top_subject(subjects)
        if top and top[0] in rules.subjects and top[1] >= rules.min_confidence:
            wanted = Choice(
                rules.subjects[top[0]].candidate_list,
                SUBJECT,
                {"motiv": top[0], "wahrscheinlichkeit": round(top[1], 4)},
            )
    if wanted is None:
        return Choice(rules.default, DEFAULT)
    if wanted.slug not in loaded and wanted.slug != rules.default:
        return Choice(
            rules.default, DEFAULT, {"nicht_geladen": wanted.slug, "statt": wanted.reason}
        )
    return wanted


async def loaded_lists(db: AsyncSession) -> set[str]:
    return set(await db.scalars(select(CandidateList.slug)))


async def project_list(db: AsyncSession, project_id: Any) -> str | None:
    """Kennung der Liste, die ein Projekt festlegt."""
    slug = await db.scalar(
        select(CandidateList.slug)
        .join(Project, Project.candidate_list_id == CandidateList.id)
        .where(Project.id == project_id)
    )
    return str(slug) if slug else None


async def choose(
    db: AsyncSession,
    rules: SpeciesLists,
    photo: Photo,
    *,
    detection: Detection | None = None,
    whole_photo: bool = True,
) -> Choice:
    """Liste für eine Artbestimmung des Fotos. Das Motiv zählt nur für das ganze Foto."""
    scores = dict(photo.capture_kind_scores or {})
    kind = photo.capture_kind.value if photo.capture_kind and whole_photo else None
    return decide(
        rules,
        await loaded_lists(db),
        capture_kind=kind,
        subjects=scores.get("motiv"),
        project_list=await project_list(db, photo.project_id),
        detection_group=detection.group_name if detection else None,
    )
