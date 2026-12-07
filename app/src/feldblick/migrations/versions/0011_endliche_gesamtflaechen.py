"""Gesamtflächen von Erhebungen nur als endliche Zahl

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def clear(bind: sa.engine.Connection) -> int:
    """Leert Gesamtflächen, die keine endliche Zahl sind.

    Die Schnittstelle nimmt nur endliche Flächen an und hat solche Werte schon bisher als leer
    gezeigt. Ohne Gesamtfläche nennt die Dichte den Hinweis `gesamtflaeche_fehlt` und rechnet
    nicht hoch, bis die Projektleitung eine Fläche einträgt.
    """
    result = bind.execute(
        sa.text(
            "UPDATE survey SET total_area_m2 = NULL"
            " WHERE total_area_m2 IN ('Infinity'::float8, '-Infinity'::float8, 'NaN'::float8)"
        )
    )
    return int(result.rowcount or 0)


def upgrade() -> None:
    clear(op.get_bind())


def downgrade() -> None:
    # Die geleerten Werte waren nicht nutzbar und werden nicht wiederhergestellt.
    pass
