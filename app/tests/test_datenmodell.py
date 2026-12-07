"""Migrationen hin und zurück, Unveränderlichkeit des Audits, räumliche Abfragen."""

from __future__ import annotations

import asyncio

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db import migrate
from feldblick.db import session as db_session

from .conftest import create_database, drop_database

ERWARTET = {
    "account", "account_role", "session", "api_key",
    "project", "project_member", "survey", "plot",
    "photo", "job", "worker",
    "taxon", "taxon_source", "candidate_list", "candidate_list_taxon",
    "species_prediction", "detection", "structure_projection", "structure_result",
    "structure_cluster", "habitat_context", "evidence", "summary", "review",
    "dataset", "dataset_item", "validation_run", "validation_result", "trl_assessment",
    "gpu_session", "model_registry", "instance_settings", "external_cache", "audit_event",
    "protected_area", "report", "report_section",
}  # fmt: skip


async def _tabellen(url: str) -> set[str]:
    conn = await asyncpg.connect("postgresql://" + url.split("://", 1)[1])
    try:
        rows = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        return {r["tablename"] for r in rows}
    finally:
        await conn.close()


@pytest.mark.db
def test_migrationen_hin_und_zurueck() -> None:
    name, url = create_database()
    try:
        migrate.upgrade(url)
        assert asyncio.run(_tabellen(url)) >= ERWARTET
        migrate.downgrade(url)
        assert asyncio.run(_tabellen(url)) <= {"alembic_version", "spatial_ref_sys"}
        migrate.upgrade(url)
        assert asyncio.run(_tabellen(url)) >= ERWARTET
    finally:
        drop_database(name)


async def _spalten(url: str) -> set[tuple[str, str]]:
    conn = await asyncpg.connect("postgresql://" + url.split("://", 1)[1])
    try:
        rows = await conn.fetch(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'public'"
        )
        return {(r["table_name"], r["column_name"]) for r in rows}
    finally:
        await conn.close()


@pytest.mark.db
def test_migrationen_der_version_0_1_1_hin_und_zurueck() -> None:
    """Von 0.1.0 (Revision 0007) auf 0.1.1 und zurück, danach wieder auf 0.1.1."""
    name, url = create_database()
    try:
        migrate.upgrade(url, "0007")
        vorher = asyncio.run(_spalten(url))
        migrate.upgrade(url)
        assert asyncio.run(_revision(url)) == "0011"
        neu = asyncio.run(_spalten(url))
        assert vorher < neu
        migrate.downgrade(url, "0007")
        assert asyncio.run(_revision(url)) == "0007"
        # Die vorige Version findet alle ihre Spalten wieder.
        assert vorher <= asyncio.run(_spalten(url))
        migrate.upgrade(url)
        assert asyncio.run(_revision(url)) == "0011"
        assert asyncio.run(_spalten(url)) == neu
    finally:
        drop_database(name)


async def _revision(url: str, neu: str | None = None) -> str | None:
    db_session.configure(url, pool_size=1)
    try:
        if neu is not None:
            async with db_session.engine().begin() as conn:
                await conn.execute(text("UPDATE alembic_version SET version_num = :v"), {"v": neu})
        return await db_session.schema_revision()
    finally:
        await db_session.dispose()


@pytest.mark.db
def test_vorige_version_startet_auf_dem_schema_einer_neueren() -> None:
    name, url = create_database()
    try:
        assert asyncio.run(_revision(url)) is None
        assert migrate.upgrade_unless_newer(url, None)
        stand = asyncio.run(_revision(url))
        assert stand is not None
        assert migrate.is_known(stand)
        # Eine neuere Version hat das Schema erweitert. Diese Version kennt die Revision nicht,
        # migriert nicht und lässt die Datenbank unverändert.
        neuer = asyncio.run(_revision(url, "0099_aus_einer_neueren_version"))
        assert not migrate.is_known("0099_aus_einer_neueren_version")
        assert not migrate.upgrade_unless_newer(url, neuer)
        assert asyncio.run(_revision(url)) == "0099_aus_einer_neueren_version"
        assert asyncio.run(_tabellen(url)) >= ERWARTET
    finally:
        drop_database(name)


EINFUEGEN = text(
    "INSERT INTO audit_event (actor_label, action, object_type) "
    "VALUES ('pruefung@example.org', 'settings.update', 'instance_settings') RETURNING id"
)


@pytest.mark.db
async def test_audit_event_ist_unveraenderlich(session: AsyncSession) -> None:
    event_id = (await session.execute(EINFUEGEN)).scalar_one()
    await session.commit()
    with pytest.raises(DBAPIError, match="unveränderlich"):
        await session.execute(
            text("UPDATE audit_event SET action = 'x' WHERE id = :id"), {"id": event_id}
        )
    await session.rollback()
    with pytest.raises(DBAPIError, match="unveränderlich"):
        await session.execute(text("DELETE FROM audit_event WHERE id = :id"), {"id": event_id})
    await session.rollback()
    with pytest.raises(DBAPIError, match="unveränderlich"):
        await session.execute(text("TRUNCATE audit_event"))
    await session.rollback()
    anzahl = (await session.execute(text("SELECT count(*) FROM audit_event"))).scalar_one()
    assert anzahl == 1


@pytest.mark.db
async def test_flaeche_und_abstand_in_utm(session: AsyncSession) -> None:
    """Eine Probefläche von 100 m mal 100 m in Brandenburg hat in UTM 32N 1 ha."""
    projekt = (
        await session.execute(
            text(
                "INSERT INTO project (name, default_license) VALUES ('Test', 'CC-BY-4.0') "
                "RETURNING id"
            )
        )
    ).scalar_one()
    erhebung = (
        await session.execute(
            text(
                "INSERT INTO survey (project_id, name, method, sampling_design) "
                "VALUES (:p, 'Wiese', 'QUADRAT', 'SYSTEMATIC') RETURNING id"
            ),
            {"p": projekt},
        )
    ).scalar_one()
    # Quadrat mit 100 m Kantenlänge in UTM 32N, zurück nach WGS84 gespeichert.
    await session.execute(
        text(
            "INSERT INTO plot (survey_id, code, geom, area_m2, origin) VALUES (:s, 'P01', "
            "ST_Transform(ST_MakeEnvelope(800000, 5820000, 800100, 5820100, 25832), 4326), "
            "0, 'MANUAL')"
        ),
        {"s": erhebung},
    )
    flaeche = (
        await session.execute(
            text("SELECT ST_Area(ST_Transform(geom, 25832)) FROM plot WHERE code = 'P01'")
        )
    ).scalar_one()
    assert flaeche == pytest.approx(10_000, rel=1e-6)
    abstand = (
        await session.execute(
            text(
                "SELECT ST_Distance(ST_Transform(geom, 25832), "
                "ST_SetSRID(ST_MakePoint(800600, 5820000), 25832)) FROM plot"
            )
        )
    ).scalar_one()
    assert abstand == pytest.approx(500, rel=1e-6)
    treffer = (
        await session.execute(
            text(
                "SELECT count(*) FROM plot WHERE ST_DWithin(ST_Transform(geom, 25832), "
                "ST_SetSRID(ST_MakePoint(800600, 5820000), 25832), 600)"
            )
        )
    ).scalar_one()
    assert treffer == 1


async def _unterschiede(url: str) -> list[object]:
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy.engine import Connection
    from sqlalchemy.ext.asyncio import create_async_engine

    from feldblick.db.models import Base
    from feldblick.migrations_hilfe import include_object

    def vergleich(conn: Connection) -> list[object]:
        context = MigrationContext.configure(
            conn, opts={"compare_type": True, "include_object": include_object}
        )
        return list(compare_metadata(context, Base.metadata))

    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            return await conn.run_sync(vergleich)
    finally:
        await engine.dispose()


@pytest.mark.db
async def test_modell_und_migration_stimmen_ueberein(database_url: str) -> None:
    """Psycopg steht unter LGPL, der Vergleich läuft deshalb über asyncpg."""
    assert await _unterschiede(database_url) == []
