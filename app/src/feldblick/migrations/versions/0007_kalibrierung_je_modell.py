"""Eine aktive Fassung je Aufgabe und Modell statt je Aufgabe

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index(
        "model_registry_one_active", table_name="model_registry", postgresql_where=sa.text("active")
    )
    op.create_index(
        "model_registry_one_active",
        "model_registry",
        ["task", "name"],
        unique=True,
        postgresql_where=sa.text("active"),
    )


def downgrade() -> None:
    # Vor 0007 durfte je Aufgabe nur eine Fassung aktiv sein. Aktiv bleibt die jüngste.
    op.execute(
        """
        UPDATE model_registry SET active = false
        WHERE active AND id NOT IN (
            SELECT DISTINCT ON (task) id FROM model_registry
            WHERE active ORDER BY task, created_at DESC
        )
        """
    )
    op.drop_index(
        "model_registry_one_active", table_name="model_registry", postgresql_where=sa.text("active")
    )
    op.create_index(
        "model_registry_one_active",
        "model_registry",
        ["task"],
        unique=True,
        postgresql_where=sa.text("active"),
    )
