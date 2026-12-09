"""Prüfung einer laufenden Instanz für `feldblick pruefen`.

Die Prüfung liest nur. Sie meldet, ob Datenbank, Konto der Administration, Kandidatenliste,
App-Worker, Worker je Warteschlange und Sprachmodell bereitstehen, und nennt bei jedem
fehlenden Teil den nächsten Schritt aus dem Betriebshandbuch. Geheimnisse und Adressen mit
Zugangsdaten erscheinen in keiner Zeile.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.db.models import AccountRole, CandidateList, Job, JobStatus, Queue, Role, Worker


class Outcome(enum.StrEnum):
    OK = "in Ordnung"
    NOTE = "Hinweis"
    FAILED = "fehlt"


@dataclass(frozen=True)
class Check:
    name: str
    outcome: Outcome
    detail: str


async def database_checks(
    session: AsyncSession, settings: Settings, now: datetime | None = None
) -> list[Check]:
    """Prüfungen, die die Datenbank brauchen."""
    now = now or datetime.now(UTC)
    checks = [Check("Datenbank", Outcome.OK, "erreichbar")]
    version = await session.scalar(text("SELECT version_num FROM alembic_version"))
    checks.append(Check("Schema", Outcome.OK, f"Fassung {version}"))

    admins = await session.scalar(
        select(func.count()).select_from(AccountRole).where(AccountRole.role == Role.ADMIN)
    )
    checks.append(
        Check("Administration", Outcome.OK, f"{admins} {'Konto' if admins == 1 else 'Konten'}")
        if admins
        else Check(
            "Administration",
            Outcome.FAILED,
            "Kein Konto. Anlegen mit feldblick konto anlegen --rolle administration.",
        )
    )

    lists = (await session.execute(select(CandidateList.slug, CandidateList.size))).all()
    checks.append(
        Check(
            "Kandidatenliste",
            Outcome.OK,
            ", ".join(f"{slug} mit {size} Arten" for slug, size in lists),
        )
        if lists
        else Check(
            "Kandidatenliste",
            Outcome.FAILED,
            "Keine Liste. Übernehmen mit feldblick kandidaten laden "
            "/app/daten/kandidaten/gefaesspflanzen-de.",
        )
    )

    # Der App-Worker meldet keinen Herzschlag. Er fehlt, wenn seine Aufträge liegen bleiben.
    stale = await session.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.queue == Queue.APP,
            Job.status == JobStatus.QUEUED,
            Job.created_at < now - timedelta(minutes=5),
        )
    )
    checks.append(
        Check(
            "App-Worker",
            Outcome.FAILED,
            f"{stale} Aufträge warten seit über fünf Minuten. Dienst app-worker prüfen.",
        )
        if stale
        else Check("App-Worker", Outcome.OK, "keine liegengebliebenen Aufträge")
    )

    since = now - timedelta(minutes=settings.gpu_heartbeat_timeout_minutes)
    workers = (await session.execute(select(Worker).where(Worker.last_seen_at >= since))).scalars()
    served: dict[str, list[str]] = {Queue.CPU.value: [], Queue.GPU.value: []}
    for worker in workers:
        for queue in worker.queues:
            if str(queue) in served:
                served[str(queue)].append(worker.id)
    for queue, ids in served.items():
        name = f"Warteschlange {queue}"
        if ids:
            checks.append(Check(name, Outcome.OK, "bedient von " + ", ".join(sorted(ids))))
        elif queue == Queue.GPU.value and settings.gpu_provider != "none":
            checks.append(Check(name, Outcome.OK, f"GPU nach Bedarf über {settings.gpu_provider}"))
        else:
            checks.append(Check(name, Outcome.FAILED, _missing_worker(queue)))
    return checks


def _missing_worker(queue: str) -> str:
    if queue == Queue.CPU.value:
        return "Kein Analyse-Worker verbunden. Mit dem Profil analyse starten."
    return (
        "Kein Worker für die Warteschlange GPU. Ohne GPU ANALYSE_QUEUES=CPU,GPU setzen, "
        "sonst einen Worker mit GPU verbinden."
    )


async def language_model_check(settings: Settings, client: httpx.AsyncClient) -> Check:
    """Fragt die Modelle des Endpunkts ab. Ohne Sprachmodell fehlen nur die Beschreibungen."""
    headers = {}
    if settings.llm_api_key is not None:
        headers["authorization"] = f"Bearer {settings.llm_api_key.get_secret_value()}"
    try:
        answer = await client.get(
            settings.llm_base_url.rstrip("/") + "/models", headers=headers, timeout=10.0
        )
        answer.raise_for_status()
        names = [str(m.get("id")) for m in answer.json().get("data", [])]
    except (httpx.HTTPError, ValueError, AttributeError):
        return Check(
            "Sprachmodell",
            Outcome.NOTE,
            "Nicht erreichbar. Läuft das Profil sprachmodell, lädt es vermutlich noch das Modell, "
            "das dauert nach dem Start etwa eine Minute. Sonst entstehen Beschreibungen erst mit "
            "diesem Profil.",
        )
    if settings.llm_model not in names:
        return Check(
            "Sprachmodell", Outcome.NOTE, f"Erreichbar, aber ohne das Modell {settings.llm_model}."
        )
    return Check("Sprachmodell", Outcome.OK, f"{settings.llm_model} bereit")


def failed(checks: list[Check]) -> bool:
    return any(c.outcome is Outcome.FAILED for c in checks)
