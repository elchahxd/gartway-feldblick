"""Gemeinsame Filter für Alembic und den Vergleich von Modell und Datenbank."""

from __future__ import annotations

from geoalchemy2 import alembic_helpers

_IGNORED_TABLES = {"spatial_ref_sys", "alembic_version"}


def include_object(
    obj: object, name: str | None, type_: str, reflected: bool, compare_to: object
) -> bool:
    """Lässt Tabellen von PostGIS und die räumlichen Indizes von GeoAlchemy2 außen vor."""
    if type_ == "table" and name in _IGNORED_TABLES:
        return False
    helper = alembic_helpers.include_object
    return bool(helper(obj, name, type_, reflected, compare_to))  # type: ignore[no-untyped-call]
