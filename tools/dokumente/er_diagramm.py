"""Erzeugt das ER-Diagramm aus dem Datenmodell und schreibt es in docs/architektur.md.

Aufruf: uv run python tools/dokumente/er_diagramm.py [--pruefen]
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import Table

from feldblick.db.models import Base

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "docs" / "architektur.md"
BEGIN = "<!-- er-diagramm:anfang -->"
END = "<!-- er-diagramm:ende -->"


def _type(column_type: object) -> str:
    name = type(column_type).__name__.lower()
    return {"uuid": "uuid", "geometry": "geometry", "jsonb": "jsonb"}.get(name, name)


def diagram() -> str:
    lines = ["```mermaid", "erDiagram"]
    tables: list[Table] = sorted(Base.metadata.tables.values(), key=lambda t: t.name)
    for table in tables:
        lines.append(f"    {table.name} {{")
        for column in table.columns:
            key = " PK" if column.primary_key else (" FK" if column.foreign_keys else "")
            lines.append(f"        {_type(column.type)} {column.name}{key}")
        lines.append("    }")
    relations = set()
    for table in tables:
        for fk in table.foreign_keys:
            target = fk.column.table.name
            relations.add(f'    {target} ||--o{{ {table.name} : "{fk.parent.name}"')
    lines.extend(sorted(relations))
    lines.append("```")
    return "\n".join(lines)


def render(current: str) -> str:
    start = current.index(BEGIN) + len(BEGIN)
    stop = current.index(END)
    return current[:start] + "\n" + diagram() + "\n" + current[stop:]


def main() -> int:
    current = TARGET.read_text(encoding="utf-8")
    updated = render(current)
    if "--pruefen" in sys.argv:
        if updated != current:
            sys.stderr.write("docs/architektur.md ist nicht aktuell. Bitte neu erzeugen.\n")
            return 1
        return 0
    TARGET.write_text(updated, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
