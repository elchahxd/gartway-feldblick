"""Kennzahlen des Betriebs im Textformat von Prometheus.

Die Werte stammen aus der Datenbank und dem Dateisystem zum Zeitpunkt der Abfrage. Zähler, die
nur ein einzelner Prozess kennt, gibt es nicht, deshalb liefern Server und Worker dieselben Werte.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.config import Settings
from feldblick.db.models import AlertState, GpuSession, GpuState, Job, JobStatus, Queue, Worker
from feldblick.gpu.controller import budget
from feldblick.monitoring.alerts import SERVICES, disk_share, last_backup
from feldblick.version import commit, version

WINDOW = timedelta(hours=24)
CONNECTED = timedelta(minutes=5)
QUANTILES = (0.5, 0.9)


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _labels(labels: dict[str, str]) -> str:
    if not labels:
        return ""
    inner = ",".join(f'{k}="{_escape(v)}"' for k, v in labels.items())
    return "{" + inner + "}"


class Exposition:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def metric(
        self,
        name: str,
        kind: str,
        text: str,
        samples: Iterable[tuple[dict[str, str], float]],
    ) -> None:
        self.lines.append(f"# HELP {name} {text}")
        self.lines.append(f"# TYPE {name} {kind}")
        for labels, value in samples:
            self.lines.append(f"{name}{_labels(labels)} {value:g}")

    def text(self) -> str:
        return "\n".join(self.lines) + "\n"


async def render(db: AsyncSession, settings: Settings, now: datetime) -> str:
    out = Exposition()
    out.metric(
        "feldblick_info",
        "gauge",
        "Version und Commit der Anwendung.",
        [({"version": version(), "commit": (commit() or "unbekannt")[:12]}, 1)],
    )
    counts = {
        (q, s): int(n)
        for q, s, n in await db.execute(
            select(Job.queue, Job.status, func.count(Job.id)).group_by(Job.queue, Job.status)
        )
    }
    out.metric(
        "feldblick_auftraege",
        "gauge",
        "Aufträge je Warteschlange und Status.",
        [
            ({"warteschlange": q.value, "status": s.value}, counts.get((q, s), 0))
            for q in Queue
            for s in (JobStatus.QUEUED, JobStatus.RUNNING)
        ],
    )
    oldest = {
        q: t
        for q, t in await db.execute(
            select(Job.queue, func.min(Job.created_at))
            .where(Job.status == JobStatus.QUEUED)
            .group_by(Job.queue)
        )
    }
    out.metric(
        "feldblick_warteschlange_alter_sekunden",
        "gauge",
        "Wartezeit des ältesten wartenden Auftrags je Warteschlange.",
        [
            ({"warteschlange": q.value}, (now - oldest[q]).total_seconds())
            for q in Queue
            if q in oldest
        ],
    )
    seconds = func.extract("epoch", Job.finished_at - Job.started_at)
    recent = (Job.finished_at >= now - WINDOW, Job.started_at.is_not(None))
    rows = await db.execute(
        select(
            Job.kind,
            func.count(Job.id),
            func.sum(seconds),
            *[func.percentile_cont(q).within_group(seconds) for q in QUANTILES],
        )
        .where(Job.status == JobStatus.SUCCEEDED, *recent)
        .group_by(Job.kind)
        .order_by(Job.kind)
    )
    summary: list[tuple[dict[str, str], float]] = []
    totals: list[tuple[dict[str, str], float]] = []
    numbers: list[tuple[dict[str, str], float]] = []
    for kind, count, total, *quantiles in rows:
        for q, value in zip(QUANTILES, quantiles, strict=True):
            summary.append(({"art": kind, "quantile": str(q)}, float(value or 0)))
        totals.append(({"art": kind}, float(total or 0)))
        numbers.append(({"art": kind}, int(count)))
    out.metric(
        "feldblick_auftrag_dauer_sekunden",
        "summary",
        "Dauer erfolgreicher Aufträge der letzten 24 Stunden je Art.",
        summary,
    )
    out.lines += [f"feldblick_auftrag_dauer_sekunden_sum{_labels(lab)} {v:g}" for lab, v in totals]
    out.lines += [
        f"feldblick_auftrag_dauer_sekunden_count{_labels(lab)} {v:g}" for lab, v in numbers
    ]
    failed = {
        kind: int(n)
        for kind, n in await db.execute(
            select(Job.kind, func.count(Job.id))
            .where(Job.status == JobStatus.FAILED, Job.finished_at >= now - WINDOW)
            .group_by(Job.kind)
        )
    }
    out.metric(
        "feldblick_auftraege_fehlgeschlagen",
        "gauge",
        "Fehlgeschlagene Aufträge der letzten 24 Stunden je Art.",
        [({"art": k}, v) for k, v in sorted(failed.items())],
    )
    out.metric(
        "feldblick_dienst_fehler",
        "gauge",
        "Fehlgeschlagene Aufträge der letzten 24 Stunden, die einen externen Dienst oder das "
        "Sprachmodell brauchen.",
        [({"dienst": SERVICES[k][1], "art": k}, failed.get(k, 0)) for k in SERVICES],
    )
    workers = list(await db.scalars(select(Worker).where(Worker.last_seen_at >= now - CONNECTED)))
    out.metric(
        "feldblick_worker_verbunden",
        "gauge",
        "Analyse-Worker mit Herzschlag in den letzten 5 Minuten je Warteschlange.",
        [
            ({"warteschlange": q.value}, sum(1 for w in workers if q.value in (w.queues or [])))
            for q in (Queue.CPU, Queue.GPU)
        ],
    )
    sessions = int(await db.scalar(select(func.count(GpuSession.id))) or 0)
    active = int(
        await db.scalar(
            select(func.count(GpuSession.id)).where(
                GpuSession.state.in_((GpuState.STARTING, GpuState.READY, GpuState.STOPPING))
            )
        )
        or 0
    )
    out.metric(
        "feldblick_gpu_sitzungen_gesamt", "counter", "GPU-Sitzungen seit Beginn.", [({}, sessions)]
    )
    out.metric("feldblick_gpu_aktiv", "gauge", "1, solange eine GPU-Sitzung läuft.", [({}, active)])
    current = await budget(db, settings, now)
    out.metric(
        "feldblick_gpu_kosten_euro",
        "gauge",
        "Geschätzte GPU-Kosten im laufenden Monat.",
        [({}, round(current.spent_eur, 4))],
    )
    out.metric(
        "feldblick_gpu_budget_euro", "gauge", "Monatsbudget der GPU.", [({}, current.limit_eur)]
    )
    path = settings.data_dir if settings.data_dir.exists() else settings.data_dir.parent
    share = await asyncio.to_thread(disk_share, path)
    out.metric(
        "feldblick_platte_belegt_anteil",
        "gauge",
        "Belegter Anteil des Dateisystems mit dem Datenverzeichnis.",
        [({}, round(share, 4))],
    )
    last = await last_backup(db)
    out.metric(
        "feldblick_sicherung_alter_sekunden",
        "gauge",
        "Alter der zuletzt vermerkten Sicherung.",
        [({}, round((now - last).total_seconds()))] if last else [],
    )
    alerts = {
        code: int(n)
        for code, n in await db.execute(
            select(AlertState.code, func.count(AlertState.key))
            .where(AlertState.active)
            .group_by(AlertState.code)
        )
    }
    out.metric(
        "feldblick_stoerungen_aktiv",
        "gauge",
        "Bestehende Störungen je Regel der Überwachung.",
        [({"regel": k}, v) for k, v in sorted(alerts.items())],
    )
    return out.text()
