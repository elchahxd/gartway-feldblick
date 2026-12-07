"""Wiederholungsspeicher ohne Geheimnisse und mit geprüften Projekten

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Ältere Einträge können einmalig ausgegebene Geheimnisse enthalten und nennen nicht die
    # Projekte, deren Zugang vor einer Wiederholung erneut zu prüfen ist. Sie entfallen alle.
    # Der Speicher hält ohnehin nur die Antworten der letzten 24 Stunden.
    op.execute("DELETE FROM idempotency_record")
    op.add_column(
        "idempotency_record",
        sa.Column("project_ids", JSONB(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "idempotency_record",
        sa.Column("secret_withheld", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )


def downgrade() -> None:
    op.drop_column("idempotency_record", "secret_withheld")
    op.drop_column("idempotency_record", "project_ids")
