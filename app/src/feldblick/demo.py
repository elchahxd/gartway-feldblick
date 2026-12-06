"""Demo mit Fotos aus offenen Quellen.

Das Manifest `daten/demo/manifest.json` nennt je Foto Adresse, Prüfsumme, Lizenz, Urheber und
Erhebung. Die Einrichtung lädt die Fotos mit Prüfsumme, übernimmt die Kandidatenliste, falls
noch keine vorliegt, legt drei Demokonten und ein Projekt mit drei Erhebungen und Probeflächen
an und nimmt die Fotos über denselben Weg auf wie ein Upload. Liegt ein Demo-Paket mit
vorberechneten Ergebnissen vor, werden dessen Ergebnisse über die Übernahmefunktion der Worker
eingespielt. Aufträge ohne Ergebnis im Paket bleiben in der Warteschlange und laufen auf dem
Analyse-Worker.

Ein Demo-Paket entsteht mit `feldblick demo paket` aus einer Installation, in der die Demofotos
mit echten Modellen ausgewertet wurden. Es enthält je Foto und Analyseart den Umschlag des
Workers mit Modell, Revision, Parametern, Startwert und Codeversion sowie die Ergebnisdateien.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from geoalchemy2 import WKTElement
from sqlalchemy import func, select

from feldblick import instance_store
from feldblick.accounts import create_account, set_role
from feldblick.analysis import pathways
from feldblick.auth.passwords import generate_password, hash_password
from feldblick.config import Settings
from feldblick.db import session as db_session
from feldblick.db.models import (
    Account,
    CandidateList,
    Job,
    JobStatus,
    Photo,
    Plot,
    PlotOrigin,
    Project,
    ProjectMember,
    Provenance,
    Queue,
    Role,
    SamplingDesign,
    Survey,
    SurveyMethod,
)
from feldblick.external import USER_AGENT
from feldblick.jobs import queue, results
from feldblick.photos.hooks import after_upload
from feldblick.photos.ingest import UploadOptions, ingest_file
from feldblick.photos.storage import Storage
from feldblick.taxa import candidates
from feldblick.validation import fetch

REPO = Path(__file__).resolve().parents[3]
MANIFEST = REPO / "daten" / "demo" / "manifest.json"
PAKET = REPO / "daten" / "demo" / "paket"
KANDIDATEN = REPO / "daten" / "kandidaten" / "gefaesspflanzen-de"
BANNER = "Demonstration mit Fotos aus offenen Quellen"
BANNER_EN = "Demonstration with photos from open sources"
MARKER = "demo"
PAKET_VERSION = 1

# Erfassung mit Begutachtung, Projektleitung und Administration.
ACCOUNTS: tuple[tuple[str, str, tuple[Role, ...]], ...] = (
    ("erfassung@example.org", "Erfassung und Begutachtung", (Role.CONTRIBUTOR, Role.REVIEWER)),
    ("projektleitung@example.org", "Projektleitung", (Role.MANAGER,)),
    ("administration@example.org", "Administration", (Role.ADMIN,)),
)

Melden = Callable[[str], None]


@dataclass
class SetupResult:
    created: bool
    project_id: uuid.UUID
    photos: int
    passwords: dict[str, str] = field(default_factory=dict)
    replayed: int = 0


def load_manifest(path: Path = MANIFEST) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


# --- Fotos laden ---------------------------------------------------------------------------


def _from_zip(url: str, member: str, target: Path, expected: str) -> None:
    """Lädt einen Eintrag eines großen Archivs über Range-Anfragen."""
    partial = target.with_name(target.name + ".teil")
    with httpx.Client(
        headers={"user-agent": USER_AGENT}, timeout=fetch.TIMEOUT, follow_redirects=True
    ) as http:
        archive = zipfile.ZipFile(fetch.RemoteZip(url, http))
        with archive.open(member) as source, partial.open("wb") as handle:
            shutil.copyfileobj(source, handle)
    if fetch.sha256_file(partial) != expected:
        partial.unlink(missing_ok=True)
        raise ValueError(f"Prüfsumme stimmt nicht für {target.name}")
    partial.replace(target)


async def fetch_photos(manifest: dict[str, Any], folder: Path, report: Melden) -> None:
    """Lädt fehlende Fotos nach dem Manifest. Vorhandene, passende Dateien bleiben."""
    photos = manifest["fotos"]
    async with fetch.client() as http:
        for number, photo in enumerate(photos, start=1):
            target = folder / photo["datei"]
            if target.exists() and fetch.sha256_file(target) == photo["sha256"]:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            report(f"Lade Foto {number} von {len(photos)}, {photo['datei']}")
            if photo.get("zip_eintrag"):
                await asyncio.to_thread(
                    _from_zip, photo["url"], photo["zip_eintrag"], target, photo["sha256"]
                )
            else:
                await fetch.download(http, photo["url"], target, photo["sha256"])


# --- Einrichtung ---------------------------------------------------------------------------


async def demo_project(db: Any) -> Project | None:
    project: Project | None = await db.scalar(
        select(Project).where(Project.settings[MARKER].is_not(None)).limit(1)
    )
    return project


async def _accounts(db: Any) -> tuple[dict[str, Account], dict[str, str]]:
    accounts: dict[str, Account] = {}
    passwords: dict[str, str] = {}
    for email, name, roles in ACCOUNTS:
        existing = await db.scalar(select(Account).where(Account.email == email))
        if existing is None:
            password = generate_password()
            existing = await create_account(db, email, name, password, roles[0])
            passwords[email] = password
        for role in roles[1:]:
            await set_role(db, existing, role)
        accounts[email] = existing
    return accounts, passwords


async def _area_m2(db: Any, geometry: dict[str, Any]) -> float:
    text = json.dumps(geometry)
    value = await db.scalar(select(func.ST_Area(func.geography(func.ST_GeomFromGeoJSON(text)))))
    return round(float(value or 0.0), 1)


async def _surveys(db: Any, manifest: dict[str, Any], project: Project) -> dict[str, Survey]:
    surveys: dict[str, Survey] = {}
    for entry in manifest["erhebungen"]:
        survey = Survey(
            project_id=project.id,
            name=entry["name"],
            description=entry["beschreibung"],
            method=SurveyMethod(entry["methode"]),
            sampling_design=SamplingDesign.OPPORTUNISTIC,
            plot_size_m2=entry.get("flaeche_je_probe_m2"),
        )
        if entry.get("gebiet"):
            polygon = {"type": "Polygon", "coordinates": [entry["gebiet"]]}
            survey.area = func.ST_Multi(func.ST_GeomFromGeoJSON(json.dumps(polygon)))
            survey.total_area_m2 = await _area_m2(db, polygon)
        db.add(survey)
        await db.flush()
        for plot in entry.get("probeflaechen", []):
            polygon = {"type": "Polygon", "coordinates": [plot["ring"]]}
            db.add(
                Plot(
                    survey_id=survey.id,
                    code=plot["code"],
                    geom=func.ST_GeomFromGeoJSON(json.dumps(polygon)),
                    area_m2=await _area_m2(db, polygon),
                    origin=PlotOrigin.IMPORT,
                )
            )
        surveys[entry["schluessel"]] = survey
    await db.flush()
    return surveys


async def _photos(
    db: Any,
    settings: Settings,
    manifest: dict[str, Any],
    folder: Path,
    project: Project,
    surveys: dict[str, Survey],
    uploader: Account,
    report: Melden,
) -> list[uuid.UUID]:
    storage = Storage(settings.data_dir)
    accepted: list[uuid.UUID] = []
    for photo in manifest["fotos"]:
        source = folder / photo["datei"]
        # Die Aufnahme löscht ihre Eingabe, die geladene Datei bleibt für einen neuen Start.
        copy = storage.tmp / f"demo-{uuid.uuid4().hex}"
        copy.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.copyfile, source, copy)
        options = UploadOptions(
            project_id=project.id,
            uploaded_by=uploader.id,
            survey_id=surveys[photo["erhebung"]].id,
            license=photo["lizenz"],
            creator=photo["urheber"],
            source_url=photo["quelle"],
            quality=pathways.active().quality,
        )
        result = await ingest_file(
            db, storage, copy, Path(photo["datei"]).name, options, settings.upload_max_pixels
        )
        if result.photo_id is None:
            report(f"{photo['datei']} nicht aufgenommen, {result.code}")
            continue
        row = await db.get(Photo, uuid.UUID(result.photo_id))
        place = photo.get("ort")
        if place and row.location is None:
            # Ort laut Quelle, verallgemeinert auf eine Rasterzelle oder ein Gebiet.
            row.location = WKTElement(f"POINT({place['lon']} {place['lat']})", srid=4326)
            row.location_source = Provenance.IMPORT
            row.location_accuracy_m = place["genauigkeit_m"]
        accepted.append(row.id)
    await db.flush()
    await after_upload(db, accepted)
    return accepted


async def setup(
    settings: Settings,
    manifest: dict[str, Any],
    folder: Path,
    report: Melden,
) -> SetupResult:
    """Richtet die Demo einmal ein. Ein zweiter Aufruf ändert nichts."""
    async with db_session.session_scope() as db:
        existing = await demo_project(db)
        if existing is not None:
            # Fotos, die beim ersten Lauf fehlten, kommen nach. Der Rest bleibt unverändert.
            known = set(
                (
                    await db.scalars(select(Photo.sha256).where(Photo.project_id == existing.id))
                ).all()
            )
            missing = {
                **manifest,
                "fotos": [f for f in manifest["fotos"] if f["sha256"] not in known],
            }
            added: list[uuid.UUID] = []
            uploader = await db.scalar(
                select(Account).where(Account.email == "erfassung@example.org")
            )
            if missing["fotos"] and uploader is not None:
                names = {e["name"]: e["schluessel"] for e in manifest["erhebungen"]}
                rows = (
                    await db.scalars(select(Survey).where(Survey.project_id == existing.id))
                ).all()
                surveys = {names[r.name]: r for r in rows if r.name in names}
                added = await _photos(
                    db, settings, missing, folder, existing, surveys, uploader, report
                )
            return SetupResult(False, existing.id, len(known) + len(added))
        if not await db.scalar(select(func.count()).select_from(CandidateList)):
            # Ohne Kandidatenliste schlägt die Artbestimmung fehl. Die Listen der übrigen
            # Artengruppen kommen mit, damit Ausschnitte von Insekten bestimmt werden können.
            for liste in sorted(p.parent for p in KANDIDATEN.parent.glob("*/manifest.json")):
                await candidates.load(db, liste, settings.data_dir)
        accounts, passwords = await _accounts(db)
        admin = accounts["administration@example.org"]
        description = manifest["projekt"]["beschreibung"]
        project = Project(
            name=manifest["projekt"]["name"],
            description=description,
            default_license="CC-BY-4.0",
            settings={MARKER: {"manifest": manifest["version"]}},
            created_by=admin.id,
        )
        db.add(project)
        await db.flush()
        for account in accounts.values():
            db.add(ProjectMember(project_id=project.id, account_id=account.id))
        surveys = await _surveys(db, manifest, project)
        photos = await _photos(
            db,
            settings,
            manifest,
            folder,
            project,
            surveys,
            accounts["erfassung@example.org"],
            report,
        )
        await instance_store.update(
            db, admin.id, {"banner_text": BANNER, "banner_text_en": BANNER_EN}
        )
        return SetupResult(True, project.id, len(photos), passwords)


async def reset_passwords() -> dict[str, str]:
    """Neue Passwörter für die Demokonten, etwa wenn die erste Ausgabe verloren ist."""
    passwords: dict[str, str] = {}
    async with db_session.session_scope() as db:
        for email, _name, _roles in ACCOUNTS:
            account = await db.scalar(select(Account).where(Account.email == email))
            if account is None:
                continue
            password = generate_password()
            account.password_hash = hash_password(password)
            passwords[email] = password
    return passwords


# --- Demo-Paket ----------------------------------------------------------------------------


def _blob(folder: Path, digest: str) -> Path:
    return folder / "dateien" / digest


async def export_package(settings: Settings, target: Path) -> int:
    """Schreibt die Ergebnisse der Worker für die Demofotos als Demo-Paket."""
    async with db_session.session_scope() as db:
        project = await demo_project(db)
        if project is None:
            raise ValueError("Keine Demo eingerichtet.")
        rows = (
            await db.execute(
                select(Job, Photo.sha256)
                .join(Photo, Job.photo_id == Photo.id)
                .where(
                    Photo.project_id == project.id,
                    Job.status == JobStatus.SUCCEEDED,
                    Job.queue != Queue.APP,
                )
                .order_by(Job.finished_at)
            )
        ).all()
    entries: dict[tuple[str, str], dict[str, Any]] = {}
    (target / "dateien").mkdir(parents=True, exist_ok=True)
    for job, photo_sha in rows:
        envelope = {k: v for k, v in job.result.items() if k != "dateien"}
        envelope["worker_id"] = job.worker_id
        files: dict[str, str] = {}
        for name in envelope.get("files", []):
            source = results.result_dir(settings.data_dir, job.id) / name
            digest = fetch.sha256_file(source)
            if not _blob(target, digest).exists():
                shutil.copyfile(source, _blob(target, digest))
            files[name] = digest
        # Das jüngste Ergebnis je Foto und Analyseart gilt.
        entries[(photo_sha, job.kind)] = {
            "foto_sha256": photo_sha,
            "art": job.kind,
            "umschlag": envelope,
            "dateien": files,
        }
    package = {
        "version": PAKET_VERSION,
        "erstellt": datetime.now(UTC).isoformat(timespec="seconds"),
        "ergebnisse": sorted(entries.values(), key=lambda e: (e["foto_sha256"], e["art"])),
    }
    (target / "paket.json").write_text(
        json.dumps(package, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return len(entries)


def load_package(folder: Path) -> dict[tuple[str, str], dict[str, Any]]:
    data = json.loads((folder / "paket.json").read_text(encoding="utf-8"))
    if data.get("version") != PAKET_VERSION:
        raise ValueError("Unbekannte Version des Demo-Pakets.")
    return {(e["foto_sha256"], e["art"]): e for e in data["ergebnisse"]}


async def replay(settings: Settings, folder: Path, project_id: uuid.UUID) -> int:
    """Spielt vorberechnete Ergebnisse für wartende Aufträge der Demo ein.

    Jedes Ergebnis geht durch dieselbe Übernahme wie die Lieferung eines Workers, mit dessen
    Kennung. Neue Aufträge, die eine Übernahme auslöst, werden in der nächsten Runde bedient."""
    package = load_package(folder)
    storage = Storage(settings.data_dir)
    applied = 0
    while True:
        async with db_session.session_scope() as db:
            rows = (
                await db.execute(
                    select(Job, Photo.sha256)
                    .join(Photo, Job.photo_id == Photo.id)
                    .where(Photo.project_id == project_id, Job.status == JobStatus.QUEUED)
                    .order_by(Job.created_at)
                )
            ).all()
            matched = [(job, package.get((sha, job.kind))) for job, sha in rows]
            todo = [(job, entry) for job, entry in matched if entry is not None]
            for job, entry in todo:
                envelope = entry["umschlag"]
                await queue.start(db, job, envelope["worker_id"])
                uploads: dict[str, results.StoredFile] = {}
                for name, digest in entry["dateien"].items():
                    copy = storage.tmp / f"paket-{uuid.uuid4().hex}"
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    await asyncio.to_thread(shutil.copyfile, _blob(folder, digest), copy)
                    media = await asyncio.to_thread(results.sniff_result_file, copy)
                    uploads[name] = results.StoredFile(
                        name, copy, digest, media or "", copy.stat().st_size
                    )
                await results.accept(
                    db, settings.data_dir, job.id, json.dumps(envelope), uploads, settings
                )
                applied += 1
        if not todo:
            return applied
