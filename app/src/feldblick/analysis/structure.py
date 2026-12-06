"""Übernahme der Strukturanalyse: Ergebnis, Cluster, Vielfaltskennwert und Kacheln.

Die Merkmalskarten zeigen Bildmerkmale, keine Arten. Der Kennwert der Vielfalt ist
der Shannon-Index über die Flächenanteile der Cluster und beschreibt die Vielfalt
der Bildstruktur.
"""

from __future__ import annotations

import asyncio
import math
import uuid
from pathlib import Path
from typing import Any, cast

from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import Job, Photo, StructureCluster, StructureProjection, StructureResult
from feldblick.jobs.results import StoredFile, handles
from feldblick.photos.derivatives import write_pyramid
from feldblick_protokoll import ResultEnvelope, StructurePayload

PYRAMID_FROM = 1024
IMAGE_ROLES = ("pca", "varimax", "clusters")
DIVERSITY_LABEL = {
    "de": "Vielfalt der Bildstruktur, nicht der Arten",
    "en": "Diversity of image structure, not of species",
}
COLOR_NOTE = {
    "de": "Farben zeigen Bildmerkmale, keine Arten.",
    "en": "Colours show image features, not species.",
}
PREVIEW_NOTE = {
    "de": "Vorschauqualität auf der CPU, verkleinert und ohne Spiegelungen.",
    "en": "Preview quality on the CPU, downscaled and without flips.",
}


def shannon(shares: list[float]) -> float:
    """Shannon-Index H = -Σ p ln p über positive Anteile."""
    return round(-sum(p * math.log(p) for p in shares if p > 0), 6)


def _pyramids(files: dict[str, StoredFile], roles: dict[str, str]) -> dict[str, str]:
    made: dict[str, str] = {}
    for role in IMAGE_ROLES:
        name = roles.get(role)
        if name is None or name not in files:
            continue
        stored = files[name]
        with Image.open(stored.path) as image:
            image.load()
            if max(image.size) < PYRAMID_FROM:
                continue
            target = stored.path.parent / "kacheln" / role
            write_pyramid(image.convert("RGB"), target, lossless=role == "clusters")
        made[role] = f"kacheln/{role}"
    return made


async def latest_projection(
    db: AsyncSession, survey_id: uuid.UUID | None
) -> StructureProjection | None:
    if survey_id is None:
        return None
    return await db.scalar(
        select(StructureProjection)
        .where(StructureProjection.survey_id == survey_id)
        .order_by(StructureProjection.created_at.desc())
        .limit(1)
    )


@handles("structure")
async def take_structure(
    db: AsyncSession, job: Job, envelope: ResultEnvelope, files: dict[str, StoredFile]
) -> None:
    payload = cast(StructurePayload, envelope.payload)
    if job.photo_id is None:
        return
    roles: dict[str, str] = {str(k): v for k, v in payload.files.items()}
    pyramids = await asyncio.to_thread(_pyramids, files, roles)
    stored: dict[str, Any] = {
        role: {
            "datei": name,
            "sha256": files[name].sha256,
            "media_type": files[name].media_type,
            "groesse": files[name].size_bytes,
        }
        for role, name in roles.items()
        if name in files
    }
    await db.execute(
        update(StructureResult)
        .where(StructureResult.photo_id == job.photo_id, StructureResult.current)
        .values(current=False)
    )
    projection_id = job.params.get("projection_id")
    result = StructureResult(
        photo_id=job.photo_id,
        job_id=job.id,
        projection_id=uuid.UUID(str(projection_id)) if projection_id else None,
        encoder=envelope.model.name,
        encoder_revision=envelope.model.revision,
        params=dict(envelope.params)
        | {
            "methode": payload.method,
            "ausschnitt": payload.patch_fraction,
            "spiegelungen": payload.flips,
            "arbeitsgroesse": list(payload.working_size) if payload.working_size else None,
            "bibliothek": payload.library,
            "shared_clusters": payload.shared_clusters,
        },
        seed=envelope.seed,
        code_version=envelope.code_version,
        quality=payload.quality,
        device=envelope.device,
        runtime_seconds=envelope.runtime_seconds,
        files=stored | {"kacheln": pyramids},
        diversity_index=shannon([c.area_fraction for c in payload.clusters]),
    )
    db.add(result)
    await db.flush()
    for cluster in payload.clusters:
        db.add(
            StructureCluster(
                result_id=result.id,
                index=cluster.index,
                color=cluster.color,
                area_fraction=cluster.area_fraction,
            )
        )
    await db.flush()


def projection_key(job_id: uuid.UUID, name: str) -> str:
    return f"ergebnisse/{job_id}/{name}"


async def share_projection(
    db: AsyncSession,
    result: StructureResult,
    photo: Photo,
    created_by: uuid.UUID | None,
    share_clusters: bool = False,
) -> StructureProjection:
    """Macht die Projektion eines Ergebnisses zur gemeinsamen Projektion der Erhebung.

    Mit `share_clusters` übernehmen weitere Analysen auch die Clusterzentren."""
    name = str(result.files["projection"]["datei"])
    assert result.job_id is not None
    projection = StructureProjection(
        survey_id=photo.survey_id,
        encoder=result.encoder,
        params={
            "quelle_ergebnis": str(result.id),
            "revision": result.encoder_revision,
            "angelegt_von": str(created_by) if created_by else None,
            "cluster_geteilt": share_clusters,
        },
        file_key=projection_key(result.job_id, name),
        source_photo_id=photo.id,
    )
    db.add(projection)
    await db.flush()
    return projection


def projection_path(data_dir: Path, file_key: str) -> Path:
    parts = file_key.split("/")
    if len(parts) != 3 or parts[0] != "ergebnisse" or any(p in {"", ".", ".."} for p in parts):
        raise ValueError("ungültiger Schlüssel")
    return data_dir.joinpath(*parts)
