"""Prüfung einer laufenden Instanz mit `feldblick pruefen`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick import selfcheck
from feldblick.accounts import create_account
from feldblick.db.models import CandidateList, Role, Worker

from .hilfen import einstellungen

JETZT = datetime(2026, 7, 14, 10, 0, tzinfo=UTC)


def _nach_name(checks: list[selfcheck.Check]) -> dict[str, selfcheck.Check]:
    return {c.name: c for c in checks}


async def test_leere_instanz_nennt_die_naechsten_schritte(session: AsyncSession) -> None:
    checks = await selfcheck.database_checks(session, einstellungen(), JETZT)
    stand = _nach_name(checks)
    assert stand["Datenbank"].outcome is selfcheck.Outcome.OK
    assert stand["Administration"].outcome is selfcheck.Outcome.FAILED
    assert "konto anlegen" in stand["Administration"].detail
    assert "kandidaten laden" in stand["Kandidatenliste"].detail
    assert stand["Warteschlange CPU"].outcome is selfcheck.Outcome.FAILED
    assert selfcheck.failed(checks)


async def test_instanz_ohne_gpu_ist_vollstaendig(session: AsyncSession) -> None:
    await create_account(session, "admin@example.org", "Admin", "ein-langes-passwort", Role.ADMIN)
    session.add(CandidateList(slug="gefaesspflanzen-de", name="Gefäßpflanzen", group="pflanzen"))
    session.add(Worker(id="analyse-cpu", queues=["CPU", "GPU"], last_seen_at=JETZT))
    # Ein Worker ohne Herzschlag seit einer Stunde zählt nicht.
    session.add(Worker(id="alt", queues=["GPU"], last_seen_at=JETZT - timedelta(hours=1)))
    await session.commit()

    checks = await selfcheck.database_checks(session, einstellungen(), JETZT)
    stand = _nach_name(checks)
    assert not selfcheck.failed(checks)
    assert stand["Warteschlange GPU"].detail == "bedient von analyse-cpu"
    assert stand["Administration"].detail == "1 Konto"
    assert stand["App-Worker"].outcome is selfcheck.Outcome.OK


async def test_gpu_nach_bedarf_braucht_keinen_verbundenen_gpu_worker(
    session: AsyncSession,
) -> None:
    settings = einstellungen(
        GPU_PROVIDER="gce", GCE_PROJECT="p", GCE_ZONE="europe-west4-a", GCE_INSTANCE="gpu"
    )
    checks = await selfcheck.database_checks(session, settings, JETZT)
    gpu = _nach_name(checks)["Warteschlange GPU"]
    assert gpu.outcome is selfcheck.Outcome.OK
    assert "gce" in gpu.detail


async def test_sprachmodell_wird_nur_abgefragt_und_nie_mit_schluessel_ausgegeben() -> None:
    gesehen: list[httpx.Request] = []

    def antwort(anfrage: httpx.Request) -> httpx.Response:
        gesehen.append(anfrage)
        return httpx.Response(200, json={"data": [{"id": "simulator"}]})

    settings = einstellungen(LLM_API_KEY="geheimer-testwert")
    async with httpx.AsyncClient(transport=httpx.MockTransport(antwort)) as client:
        check = await selfcheck.language_model_check(settings, client)
    assert check.outcome is selfcheck.Outcome.OK
    assert gesehen[0].url.path.endswith("/models")
    assert "geheimer-testwert" not in check.detail

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _a: httpx.Response(503))
    ) as client:
        check = await selfcheck.language_model_check(settings, client)
    assert check.outcome is selfcheck.Outcome.NOTE
