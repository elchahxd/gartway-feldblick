"""Vertragstests aus der OpenAPI-Beschreibung mit Schemathesis.

Schemathesis erzeugt aus der Beschreibung gültige und ungültige Anfragen für jede Operation, die
ein API-Schlüssel erreicht, und prüft die Antworten gegen die Beschreibung: kein Serverfehler,
nur beschriebene Statuscodes, Inhaltstyp, Kopfzeilen und Schema der Antwort sowie die Abweisung
ungültiger Eingaben. Die Anwendung läuft in diesem Prozess mit eigener Datenbank, dem Simulator
für Sprachmodell und GPU und ohne Netz. Pfade mit Projekt nutzen das Projekt des Schlüssels,
damit die Anfragen über die Rechteprüfung hinaus bis in die Fachlogik reichen.
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any

import pytest
import schemathesis
from hypothesis import HealthCheck, settings
from schemathesis.specs.openapi.checks import positive_data_acceptance
from sqlalchemy import text

from feldblick import apikeys, external
from feldblick.accounts import create_account
from feldblick.db import session as db_session
from feldblick.db.models import Project, ProjectMember, Role
from feldblick.entwicklung import ROOT, _mock_transport
from feldblick.server.app import create_app
from feldblick.server.idempotency import VALID_KEY

from .hilfen import einstellungen

TABLES_SQL = """
SELECT tablename FROM pg_tables
WHERE schemaname = 'public' AND tablename NOT IN ('alembic_version', 'spatial_ref_sys')
"""

# Ereignisströme enden erst mit dem Auftrag und haben kein Schema im Sinne des Vertrags.
AUSGENOMMEN = r"/events$"

# Schemagültige Eingaben dürfen fachlich abgewiesen werden, etwa ein Webhook auf einem nicht
# freigegebenen Host. Die Abweisung ungültiger Eingaben bleibt geprüft (E-159).
OHNE = [positive_data_acceptance]


async def _anlegen(url: str) -> dict[str, str]:
    """Leert die Datenbank und legt Konto, Projekt und Schlüssel an."""
    engine = db_session.configure(url, pool_size=2)
    try:
        async with engine.begin() as conn:
            tables = [r[0] for r in (await conn.execute(text(TABLES_SQL))).all()]
            await conn.execute(text("SET session_replication_role = replica"))
            await conn.execute(text(f"TRUNCATE {', '.join(tables)} CASCADE"))
            await conn.execute(text("SET session_replication_role = DEFAULT"))
        async with db_session.session_scope() as db:
            konto = await create_account(
                db, "vertrag@example.org", "Vertrag", "vertrag-passwort-lang", Role.MANAGER
            )
            projekt = Project(name="Vertrag", default_license="CC-BY-4.0")
            db.add(projekt)
            await db.flush()
            db.add(ProjectMember(project_id=projekt.id, account_id=konto.id))
            neu = apikeys.create(
                "vertrag", konto.id, [projekt.id], ["lesen", "auftraege"], None, per_minute=100_000
            )
            db.add(neu.key)
            return {"projekt": str(projekt.id), "schluessel": neu.secret}
    finally:
        await db_session.dispose()


@pytest.fixture(scope="module")
def anlage(database_url: str, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    werte = asyncio.run(_anlegen(database_url))
    daten: Path = tmp_path_factory.mktemp("vertrag")
    settings = einstellungen(DATABASE_URL=database_url, DATA_DIR=str(daten))
    return {**werte, "app": create_app(settings), "settings": settings}


@pytest.fixture
def api_schema(anlage: dict[str, Any]) -> Any:
    return schemathesis.openapi.from_asgi("/api/v1/openapi.json", anlage["app"])


def _mit_schluessel(ctx: Any) -> bool:
    """Nur Operationen, die ein API-Schlüssel erreicht."""
    return "x-feldblick-recht" in ctx.operation.definition.raw


schema = (
    schemathesis.pytest.from_fixture("api_schema")
    .include(func=_mit_schluessel)
    .exclude(path_regex=AUSGENOMMEN)
)


@pytest.mark.db
@schema.parametrize()
@settings(
    max_examples=6,
    deadline=None,
    # Feste Beispiele, damit `make check` bei gleichem Stand gleich ausgeht.
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
def test_vertrag(case: Any, anlage: dict[str, Any]) -> None:
    # Externe Dienste antworten aus den Attrappen des Entwicklungsbetriebs.
    external.TRANSPORT = _mock_transport(
        anlage["settings"], [ROOT / "daten" / "kandidaten" / "gefaesspflanzen-de"]
    )
    # Jede Anfrage erhält einen eigenen Idempotenzschlüssel, sonst wären Wiederholungen
    # desselben Schlüssels mit anderem Inhalt zu Recht Konflikte. Ungültige bleiben.
    kopf = case.headers or {}
    if VALID_KEY.match(str(kopf.get("Idempotency-Key", ""))):
        kopf["Idempotency-Key"] = uuid.uuid4().hex
    pfad = case.path_parameters or {}
    # Nur gültige Kennungen werden ersetzt, ungültige bleiben für die Prüfung der Abweisung.
    if "project_id" in pfad and _uuid(pfad["project_id"]):
        pfad["project_id"] = anlage["projekt"]
    case.call_and_validate(headers={"X-API-Key": anlage["schluessel"]}, excluded_checks=OHNE)


def _uuid(wert: object) -> bool:
    try:
        uuid.UUID(str(wert))
    except ValueError:
        return False
    return True
