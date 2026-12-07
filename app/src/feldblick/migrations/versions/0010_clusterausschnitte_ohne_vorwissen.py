"""Bestimmungen von Clusterausschnitten ohne Vorwissen

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def requeue(bind: sa.engine.Connection) -> int:
    """Legt für jede betroffene Bestimmung einen Auftrag des App-Workers an.

    Der Auftrag `species_prior` stellt die Bestimmung aus dem Bild allein wieder her und
    berechnet die Vorschläge des Clusters neu. Die Rechnung braucht Kalibrierung und
    Schwellen der Instanz und läuft deshalb im App-Worker und nicht in der Migration.
    """
    result = bind.execute(
        sa.text(
            "INSERT INTO job (queue, kind, params, priority, photo_id, project_id, idempotency_key)"
            " SELECT 'APP', 'species_prior', jsonb_build_object('prediction_id', s.id::text),"
            " 100, s.photo_id, p.project_id, 'species_prior:' || s.id::text || :suffix"
            " FROM species_prediction s JOIN photo p ON p.id = s.photo_id"
            " WHERE s.current AND s.params ? 'cluster' AND (s.prior_used OR s.needs_review"
            " OR s.params->'vorwissen'->>'grund' IS DISTINCT FROM :grund)"
            " ON CONFLICT (idempotency_key) DO NOTHING"
        ),
        {"suffix": ":clusterausschnitt", "grund": "clusterausschnitt"},
    )
    return int(result.rowcount or 0)


def upgrade() -> None:
    # Frühere Versionen wandten das Vorwissen des Projekts auch auf Ausschnitte eines Clusters
    # an, wenn die Projektleitung es ein- oder ausschaltete.
    requeue(op.get_bind())


def downgrade() -> None:
    # Die zurückgesetzten Bestimmungen bleiben. Sie entsprechen dem Stand, den auch die
    # vorige Version für neue Ausschnitte anlegt.
    pass
