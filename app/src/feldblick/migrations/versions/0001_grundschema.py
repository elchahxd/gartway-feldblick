"""Grundschema

Revision ID: 0001
Revises:
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry, alembic_helpers  # noqa: F401  (registriert die PostGIS-Operationen)
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


AUDIT_FUNCTION = """
CREATE FUNCTION audit_event_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_event ist unveränderlich';
END;
$$
"""


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "account",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("language", sa.String(length=2), server_default="de", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("email = lower(email)", name="account_email_lower"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_table(
        "login_attempt",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column(
            "attempted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "login_attempt_key_time", "login_attempt", ["key_hash", "attempted_at"], unique=False
    )
    op.create_table(
        "audit_event",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("actor_id", sa.UUID(), nullable=True),
        sa.Column("actor_label", sa.String(length=320), nullable=False),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("object_type", sa.String(length=60), nullable=False),
        sa.Column("object_id", sa.String(length=80), nullable=True),
        sa.Column("before", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("request_id", sa.String(length=40), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_audit_event_action"), "audit_event", ["action"], unique=False)
    op.create_index(op.f("ix_audit_event_actor_id"), "audit_event", ["actor_id"], unique=False)
    op.create_table(
        "candidate_list",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("group", sa.String(length=40), nullable=False),
        sa.Column(
            "query", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("size", sa.Integer(), server_default="0", nullable=False),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug"),
    )
    op.create_table(
        "external_cache",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("service", sa.String(length=20), nullable=False),
        sa.Column("url", sa.String(length=1000), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "retrieved_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_index(op.f("ix_external_cache_service"), "external_cache", ["service"], unique=False)
    op.create_geospatial_table(
        "protected_area",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("category", sa.String(length=10), nullable=False),
        sa.Column("source_id", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column(
            "geom",
            Geometry(
                geometry_type="MULTIPOLYGON",
                srid=4326,
                dimension=2,
                spatial_index=False,
                from_text="ST_GeomFromEWKT",
                name="geometry",
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "properties",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column(
            "imported_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "category", "source_id", name="protected_area_source"),
    )
    op.create_geospatial_index(
        "idx_protected_area_geom",
        "protected_area",
        ["geom"],
        unique=False,
        postgresql_using="gist",
        postgresql_ops={},
    )
    op.create_table(
        "model_registry",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("task", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("source", sa.String(length=300), nullable=False),
        sa.Column("revision", sa.String(length=80), nullable=False),
        sa.Column("license", sa.String(length=60), nullable=False),
        sa.Column(
            "files", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "config", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("config_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("reason", sa.String(length=300), server_default="", nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "model_registry_one_active",
        "model_registry",
        ["task"],
        unique=True,
        postgresql_where=sa.text("active"),
    )
    op.create_table(
        "taxon",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("gbif_key", sa.BigInteger(), nullable=True),
        sa.Column("scientific_name", sa.String(length=300), nullable=False),
        sa.Column("canonical_name", sa.String(length=300), nullable=False),
        sa.Column("rank", sa.String(length=20), nullable=False),
        sa.Column("kingdom", sa.String(length=120), nullable=True),
        sa.Column("phylum", sa.String(length=120), nullable=True),
        sa.Column("class_name", sa.String(length=120), nullable=True),
        sa.Column("order_name", sa.String(length=120), nullable=True),
        sa.Column("family", sa.String(length=120), nullable=True),
        sa.Column("genus", sa.String(length=120), nullable=True),
        sa.Column("name_de", sa.String(length=300), nullable=True),
        sa.Column("name_en", sa.String(length=300), nullable=True),
        sa.Column("iucn_category", sa.String(length=4), nullable=True),
        sa.Column("sensitive", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("gbif_key"),
    )
    op.create_index(op.f("ix_taxon_canonical_name"), "taxon", ["canonical_name"], unique=False)
    op.create_index(op.f("ix_taxon_family"), "taxon", ["family"], unique=False)
    op.create_index(op.f("ix_taxon_genus"), "taxon", ["genus"], unique=False)
    op.create_table(
        "trl_assessment",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workflow", sa.String(length=40), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("rationale", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "evidence", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column(
            "missing", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column(
            "risks", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column(
            "assessed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint("level BETWEEN 1 AND 9", name="trl_level_range"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "worker",
        sa.Column("id", sa.String(length=120), nullable=False),
        sa.Column(
            "queues", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column(
            "capabilities",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("device", sa.String(length=120), nullable=True),
        sa.Column("code_version", sa.String(length=80), nullable=True),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("idle_reported_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "account_role",
        sa.Column("account_id", sa.UUID(), nullable=False),
        sa.Column(
            "role",
            sa.Enum(
                "CONTRIBUTOR",
                "REVIEWER",
                "MANAGER",
                "ADMIN",
                name="role",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id", "role"),
    )
    op.create_table(
        "api_key",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("account_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("prefix", sa.String(length=16), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "scopes", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column(
            "project_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("rate_limit_per_minute", sa.Integer(), server_default="60", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key_hash"),
    )
    op.create_index(op.f("ix_api_key_account_id"), "api_key", ["account_id"], unique=False)
    op.create_table(
        "candidate_list_taxon",
        sa.Column("list_id", sa.UUID(), nullable=False),
        sa.Column("taxon_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("occurrence_count", sa.BigInteger(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(["list_id"], ["candidate_list.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["taxon_id"], ["taxon.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("list_id", "taxon_id"),
    )
    op.create_table(
        "taxon_source",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("taxon_id", sa.BigInteger(), nullable=False),
        sa.Column("service", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column(
            "summary", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "evidence_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["taxon_id"], ["taxon.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("taxon_id", "service", name="taxon_source_unique"),
    )
    op.create_index(op.f("ix_taxon_source_taxon_id"), "taxon_source", ["taxon_id"], unique=False)
    op.create_table(
        "gpu_session",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("instance", sa.String(length=200), nullable=False),
        sa.Column(
            "state",
            sa.Enum(
                "STARTING",
                "READY",
                "STOPPING",
                "STOPPED",
                "FAILED",
                name="gpu_state",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.Column("requested_by", sa.UUID(), nullable=True),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stop_reason", sa.String(length=200), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_job_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("price_eur_hour", sa.Float(), nullable=False),
        sa.Column("cost_eur", sa.Float(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(["requested_by"], ["account.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "gpu_session_one_active",
        "gpu_session",
        ["provider"],
        unique=True,
        postgresql_where=sa.text("state IN ('STARTING', 'READY', 'STOPPING')"),
    )
    op.create_index(
        op.f("ix_gpu_session_requested_by"), "gpu_session", ["requested_by"], unique=False
    )
    op.create_table(
        "instance_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("values", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.CheckConstraint("id = 1", name="instance_settings_single"),
        sa.ForeignKeyConstraint(["updated_by"], ["account.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_instance_settings_updated_by"), "instance_settings", ["updated_by"], unique=False
    )
    op.create_table(
        "project",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("default_license", sa.String(length=32), nullable=False),
        sa.Column("default_creator", sa.String(length=200), nullable=True),
        sa.Column("prior_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("candidate_list_id", sa.UUID(), nullable=True),
        sa.Column(
            "settings", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.ForeignKeyConstraint(["candidate_list_id"], ["candidate_list.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["account.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_project_candidate_list_id"), "project", ["candidate_list_id"], unique=False
    )
    op.create_index(op.f("ix_project_created_by"), "project", ["created_by"], unique=False)
    op.create_table(
        "session",
        sa.Column("id_hash", sa.String(length=64), nullable=False),
        sa.Column("account_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id_hash"),
    )
    op.create_index(op.f("ix_session_account_id"), "session", ["account_id"], unique=False)
    op.create_table(
        "summary",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "scope",
            sa.Enum(
                "PHOTO",
                "PLOT",
                "SURVEY",
                name="summary_scope",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("scope_id", sa.UUID(), nullable=False),
        sa.Column("language", sa.String(length=2), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "sentences",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column(
            "evidence_package",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column(
            "check_report",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("prompt_version", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("generated", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("edited", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "DRAFT",
                "RELEASED",
                name="summary_status",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            server_default="DRAFT",
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("released_by", sa.UUID(), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["account.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["released_by"], ["account.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope", "scope_id", "language", "version", name="summary_version"),
    )
    op.create_index(op.f("ix_summary_created_by"), "summary", ["created_by"], unique=False)
    op.create_index(op.f("ix_summary_released_by"), "summary", ["released_by"], unique=False)
    op.create_index(op.f("ix_summary_scope_id"), "summary", ["scope_id"], unique=False)
    op.create_table(
        "dataset",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "SPECIES",
                "CROWNS",
                "CAPTURE_KIND",
                "FLOWERS",
                "EVIDENCE",
                "REVIEW",
                name="dataset_kind",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=True),
        sa.Column("manifest_path", sa.String(length=300), nullable=True),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=True),
        sa.Column("datasheet_path", sa.String(length=300), nullable=True),
        sa.Column("item_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "licenses", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", "version", name="dataset_slug_version"),
    )
    op.create_index(op.f("ix_dataset_project_id"), "dataset", ["project_id"], unique=False)
    op.create_table(
        "project_member",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("account_id", sa.UUID(), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("project_id", "account_id"),
    )
    op.create_geospatial_table(
        "survey",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column(
            "area",
            Geometry(
                geometry_type="MULTIPOLYGON",
                srid=4326,
                dimension=2,
                spatial_index=False,
                from_text="ST_GeomFromEWKT",
                name="geometry",
            ),
            nullable=True,
        ),
        sa.Column(
            "method",
            sa.Enum(
                "FREE",
                "QUADRAT",
                "TRANSECT",
                "AERIAL",
                name="survey_method",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column(
            "sampling_design",
            sa.Enum(
                "RANDOM",
                "SYSTEMATIC",
                "OPPORTUNISTIC",
                name="sampling_design",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("plot_size_m2", sa.Float(), nullable=True),
        sa.Column("total_area_m2", sa.Float(), nullable=True),
        sa.Column(
            "observers",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column(
            "protocol", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "sampling_plan",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "PLANNED",
                "RUNNING",
                "CLOSED",
                name="survey_status",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            server_default="PLANNED",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date", name="survey_period"
        ),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_geospatial_index(
        "idx_survey_area",
        "survey",
        ["area"],
        unique=False,
        postgresql_using="gist",
        postgresql_ops={},
    )
    op.create_index(op.f("ix_survey_project_id"), "survey", ["project_id"], unique=False)
    op.create_geospatial_table(
        "plot",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("survey_id", sa.UUID(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column(
            "geom",
            Geometry(
                geometry_type="POLYGON",
                srid=4326,
                dimension=2,
                spatial_index=False,
                from_text="ST_GeomFromEWKT",
                name="geometry",
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column("area_m2", sa.Float(), nullable=False),
        sa.Column(
            "origin",
            sa.Enum(
                "MANUAL",
                "IMPORT",
                "GRID",
                "RANDOM",
                name="plot_origin",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["survey_id"], ["survey.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("survey_id", "code", name="plot_code_unique"),
    )
    op.create_geospatial_index(
        "idx_plot_geom", "plot", ["geom"], unique=False, postgresql_using="gist", postgresql_ops={}
    )
    op.create_index(op.f("ix_plot_survey_id"), "plot", ["survey_id"], unique=False)
    op.create_geospatial_table(
        "photo",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("survey_id", sa.UUID(), nullable=True),
        sa.Column("plot_id", sa.UUID(), nullable=True),
        sa.Column(
            "plot_source",
            sa.Enum(
                "MODEL",
                "METADATA",
                "REVIEW",
                "EXIF",
                "MAP",
                "DEVICE",
                "GEOTIFF",
                "IMPORT",
                name="photo_plot_source",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=True,
        ),
        sa.Column("plot_note", sa.String(length=300), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=200), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("media_type", sa.String(length=64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column(
            "exif", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "location",
            Geometry(
                geometry_type="POINT",
                srid=4326,
                dimension=2,
                spatial_index=False,
                from_text="ST_GeomFromEWKT",
                name="geometry",
            ),
            nullable=True,
        ),
        sa.Column(
            "location_source",
            sa.Enum(
                "MODEL",
                "METADATA",
                "REVIEW",
                "EXIF",
                "MAP",
                "DEVICE",
                "GEOTIFF",
                "IMPORT",
                name="photo_location_source",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=True,
        ),
        sa.Column("location_accuracy_m", sa.Float(), nullable=True),
        sa.Column("altitude_m", sa.Float(), nullable=True),
        sa.Column(
            "capture_kind",
            sa.Enum(
                "CLOSEUP",
                "TOPDOWN",
                "OBLIQUE",
                "LANDSCAPE",
                "AERIAL",
                name="capture_kind",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=True,
        ),
        sa.Column("capture_kind_confidence", sa.Float(), nullable=True),
        sa.Column(
            "capture_kind_source",
            sa.Enum(
                "MODEL",
                "METADATA",
                "REVIEW",
                "EXIF",
                "MAP",
                "DEVICE",
                "GEOTIFF",
                "IMPORT",
                name="photo_capture_source",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=True,
        ),
        sa.Column(
            "capture_kind_scores",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column(
            "quality_findings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("license", sa.String(length=32), nullable=False),
        sa.Column("creator", sa.String(length=200), nullable=True),
        sa.Column("source_url", sa.String(length=500), nullable=True),
        sa.Column("phash", sa.String(length=16), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "UPLOADED",
                "PROCESSING",
                "ANALYSED",
                "FAILED",
                name="photo_status",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            server_default="UPLOADED",
            nullable=False,
        ),
        sa.Column(
            "geo", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "footprint",
            Geometry(
                geometry_type="POLYGON",
                srid=4326,
                dimension=2,
                spatial_index=False,
                from_text="ST_GeomFromEWKT",
                name="geometry",
            ),
            nullable=True,
        ),
        sa.Column("has_tiles", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("uploaded_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["plot_id"], ["plot.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["survey_id"], ["survey.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["account.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "sha256", name="photo_project_sha256"),
    )
    op.create_geospatial_index(
        "idx_photo_footprint",
        "photo",
        ["footprint"],
        unique=False,
        postgresql_using="gist",
        postgresql_ops={},
    )
    op.create_geospatial_index(
        "idx_photo_location",
        "photo",
        ["location"],
        unique=False,
        postgresql_using="gist",
        postgresql_ops={},
    )
    op.create_index(op.f("ix_photo_phash"), "photo", ["phash"], unique=False)
    op.create_index(op.f("ix_photo_plot_id"), "photo", ["plot_id"], unique=False)
    op.create_index(op.f("ix_photo_project_id"), "photo", ["project_id"], unique=False)
    op.create_index(op.f("ix_photo_sha256"), "photo", ["sha256"], unique=False)
    op.create_index(op.f("ix_photo_survey_id"), "photo", ["survey_id"], unique=False)
    op.create_index(op.f("ix_photo_uploaded_by"), "photo", ["uploaded_by"], unique=False)
    op.create_table(
        "dataset_item",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("dataset_id", sa.UUID(), nullable=False),
        sa.Column("external_id", sa.String(length=200), nullable=False),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("media_url", sa.String(length=1000), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("license", sa.String(length=60), nullable=False),
        sa.Column("creator", sa.String(length=300), nullable=True),
        sa.Column("source_dataset", sa.String(length=300), nullable=True),
        sa.Column(
            "labels", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "split",
            sa.Enum(
                "CALIBRATION",
                "TEST",
                name="split",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("duplicate_group", sa.String(length=80), nullable=True),
        sa.Column("photo_id", sa.UUID(), nullable=True),
        sa.ForeignKeyConstraint(["dataset_id"], ["dataset.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["photo_id"], ["photo.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dataset_id", "external_id", name="dataset_item_unique"),
    )
    op.create_index(
        op.f("ix_dataset_item_dataset_id"), "dataset_item", ["dataset_id"], unique=False
    )
    op.create_index(op.f("ix_dataset_item_photo_id"), "dataset_item", ["photo_id"], unique=False)
    op.create_table(
        "evidence",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "ANALYSIS",
                "GBIF_OCCURRENCES",
                "GBIF_SPECIES",
                "GLOBI",
                "EOL",
                "LANDCOVER",
                "PROTECTED_AREA",
                "ELEVATION",
                "IMAGE_DESCRIPTION",
                "REPORT",
                "REVIEW",
                name="evidence_kind",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("citation", sa.Text(), nullable=False),
        sa.Column("license", sa.String(length=120), nullable=True),
        sa.Column("url", sa.String(length=1000), nullable=True),
        sa.Column(
            "retrieved_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "content", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=True),
        sa.Column("photo_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["photo_id"], ["photo.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_evidence_photo_id"), "evidence", ["photo_id"], unique=False)
    op.create_index(op.f("ix_evidence_project_id"), "evidence", ["project_id"], unique=False)
    op.create_index(op.f("ix_evidence_sha256"), "evidence", ["sha256"], unique=False)
    op.create_table(
        "habitat_context",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("photo_id", sa.UUID(), nullable=True),
        sa.Column("plot_id", sa.UUID(), nullable=True),
        sa.Column("landcover_class", sa.String(length=60), nullable=True),
        sa.Column(
            "landcover_composition",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column(
            "protected_areas",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("nearest_protected_area", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("elevation_m", sa.Float(), nullable=True),
        sa.Column("habitat_suggestion", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("conflict", sa.String(length=300), nullable=True),
        sa.Column(
            "evidence_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("current", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["photo_id"], ["photo.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plot_id"], ["plot.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_habitat_context_photo_id"), "habitat_context", ["photo_id"], unique=False
    )
    op.create_index(
        op.f("ix_habitat_context_plot_id"), "habitat_context", ["plot_id"], unique=False
    )
    op.create_table(
        "job",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "queue",
            sa.Enum(
                "APP",
                "CPU",
                "GPU",
                name="queue",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column(
            "params", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("priority", sa.Integer(), server_default="100", nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "QUEUED",
                "RUNNING",
                "SUCCEEDED",
                "FAILED",
                "CANCELLED",
                name="job_status",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            server_default="QUEUED",
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
        sa.Column(
            "run_after", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("worker_id", sa.String(length=120), nullable=True),
        sa.Column("progress", sa.Float(), nullable=True),
        sa.Column("seed", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "model_versions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("code_version", sa.String(length=80), nullable=True),
        sa.Column("photo_id", sa.UUID(), nullable=True),
        sa.Column("project_id", sa.UUID(), nullable=True),
        sa.Column("parent_id", sa.UUID(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=200), nullable=True),
        sa.Column("result_digest", sa.String(length=64), nullable=True),
        sa.Column(
            "result", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("error_class", sa.String(length=40), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("gpu_seconds", sa.Float(), server_default="0", nullable=False),
        sa.Column("cost_eur", sa.Float(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["account.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["parent_id"], ["job.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["photo_id"], ["photo.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index(op.f("ix_job_created_by"), "job", ["created_by"], unique=False)
    op.create_index(op.f("ix_job_parent_id"), "job", ["parent_id"], unique=False)
    op.create_index(op.f("ix_job_photo_id"), "job", ["photo_id"], unique=False)
    op.create_index(op.f("ix_job_project_id"), "job", ["project_id"], unique=False)
    op.create_index("job_lease", "job", ["status", "lease_until"], unique=False)
    op.create_index(
        "job_pending", "job", ["queue", "status", "priority", "run_after"], unique=False
    )
    op.create_table(
        "review",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("photo_id", sa.UUID(), nullable=False),
        sa.Column(
            "target",
            sa.Enum(
                "SPECIES",
                "DETECTION",
                "CLUSTER",
                "CAPTURE_KIND",
                name="review_target",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("target_id", sa.UUID(), nullable=False),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column(
            "before", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "after", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("comment", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "model_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("random_sample", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("reviewer_id", sa.UUID(), nullable=True),
        sa.Column("second_reviewer_id", sa.UUID(), nullable=True),
        sa.Column("second_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "PENDING_SECOND",
                "FINAL",
                name="review_status",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            server_default="FINAL",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["photo_id"], ["photo.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewer_id"], ["account.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["second_reviewer_id"], ["account.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_review_photo_id"), "review", ["photo_id"], unique=False)
    op.create_index(op.f("ix_review_project_id"), "review", ["project_id"], unique=False)
    op.create_index(op.f("ix_review_reviewer_id"), "review", ["reviewer_id"], unique=False)
    op.create_index(
        op.f("ix_review_second_reviewer_id"), "review", ["second_reviewer_id"], unique=False
    )
    op.create_index(op.f("ix_review_target_id"), "review", ["target_id"], unique=False)
    op.create_table(
        "count_result",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("photo_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=True),
        sa.Column("object_set", sa.String(length=40), nullable=False),
        sa.Column("group_name", sa.String(length=40), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "FLOWER",
                "CROWN",
                "OBJECT",
                name="count_kind",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("model_revision", sa.String(length=80), nullable=False),
        sa.Column(
            "params", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("seed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("code_version", sa.String(length=80), nullable=False),
        sa.Column("detections", sa.Integer(), nullable=False),
        sa.Column("expected", sa.Float(), nullable=False),
        sa.Column("lower", sa.Integer(), nullable=False),
        sa.Column("upper", sa.Integer(), nullable=False),
        sa.Column("level", sa.Float(), nullable=False),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.Column("display_threshold", sa.Float(), nullable=False),
        sa.Column("above_threshold", sa.Integer(), nullable=False),
        sa.Column("calibrated", sa.Boolean(), nullable=False),
        sa.Column("current", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["photo_id"], ["photo.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_count_result_job_id"), "count_result", ["job_id"], unique=False)
    op.create_index(op.f("ix_count_result_photo_id"), "count_result", ["photo_id"], unique=False)
    op.create_table(
        "structure_projection",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("survey_id", sa.UUID(), nullable=True),
        sa.Column("encoder", sa.String(length=200), nullable=False),
        sa.Column(
            "params", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("file_key", sa.String(length=200), nullable=False),
        sa.Column("source_photo_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["source_photo_id"], ["photo.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["survey_id"], ["survey.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_structure_projection_source_photo_id"),
        "structure_projection",
        ["source_photo_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_structure_projection_survey_id"),
        "structure_projection",
        ["survey_id"],
        unique=False,
    )
    op.create_geospatial_table(
        "detection",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("photo_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "FLOWER",
                "CROWN",
                "OBJECT",
                name="detection_kind",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("object_set", sa.String(length=40), nullable=True),
        sa.Column("group_name", sa.String(length=40), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("probability", sa.Float(), nullable=True),
        sa.Column("bbox", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("polygon", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "geom",
            Geometry(
                geometry_type="POLYGON",
                srid=4326,
                dimension=2,
                spatial_index=False,
                from_text="ST_GeomFromEWKT",
                name="geometry",
            ),
            nullable=True,
        ),
        sa.Column("area_m2", sa.Float(), nullable=True),
        sa.Column(
            "origin",
            sa.Enum(
                "MODEL",
                "METADATA",
                "REVIEW",
                "EXIF",
                "MAP",
                "DEVICE",
                "GEOTIFF",
                "IMPORT",
                name="provenance",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "PROPOSED",
                "CONFIRMED",
                "CORRECTED",
                "REJECTED",
                name="result_status",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            server_default="PROPOSED",
            nullable=False,
        ),
        sa.Column("model", sa.String(length=200), nullable=True),
        sa.Column("model_revision", sa.String(length=80), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["account.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["photo_id"], ["photo.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_geospatial_index(
        "idx_detection_geom",
        "detection",
        ["geom"],
        unique=False,
        postgresql_using="gist",
        postgresql_ops={},
    )
    op.create_index(op.f("ix_detection_created_by"), "detection", ["created_by"], unique=False)
    op.create_index(op.f("ix_detection_job_id"), "detection", ["job_id"], unique=False)
    op.create_index(op.f("ix_detection_photo_id"), "detection", ["photo_id"], unique=False)
    op.create_table(
        "species_prediction",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("photo_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=True),
        sa.Column("region", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("candidate_list_id", sa.UUID(), nullable=True),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("model_revision", sa.String(length=80), nullable=False),
        sa.Column(
            "params", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("seed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("code_version", sa.String(length=80), nullable=False),
        sa.Column(
            "candidates",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column(
            "candidates_without_prior",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column(
            "prediction_set",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("set_level", sa.Float(), nullable=False),
        sa.Column("temperature", sa.Float(), nullable=False),
        sa.Column("prior_used", sa.Boolean(), nullable=False),
        sa.Column("prior_weight", sa.Float(), server_default="0", nullable=False),
        sa.Column("top_taxon_id", sa.BigInteger(), nullable=True),
        sa.Column("top_probability", sa.Float(), nullable=True),
        sa.Column("higher_rank", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "hints", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column("needs_review", sa.Boolean(), nullable=False),
        sa.Column(
            "review_reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("review_priority", sa.Float(), server_default="0", nullable=False),
        sa.Column("random_sample", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "PROPOSED",
                "CONFIRMED",
                "CORRECTED",
                "REJECTED",
                name="result_status",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            server_default="PROPOSED",
            nullable=False,
        ),
        sa.Column("final_taxon_id", sa.BigInteger(), nullable=True),
        sa.Column("final_rank", sa.String(length=20), nullable=True),
        sa.Column("current", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["candidate_list_id"], ["candidate_list.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["final_taxon_id"], ["taxon.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["photo_id"], ["photo.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["top_taxon_id"], ["taxon.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_species_prediction_candidate_list_id"),
        "species_prediction",
        ["candidate_list_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_species_prediction_job_id"), "species_prediction", ["job_id"], unique=False
    )
    op.create_index(
        op.f("ix_species_prediction_photo_id"), "species_prediction", ["photo_id"], unique=False
    )
    op.create_index(
        op.f("ix_species_prediction_top_taxon_id"),
        "species_prediction",
        ["top_taxon_id"],
        unique=False,
    )
    op.create_table(
        "structure_result",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("photo_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=True),
        sa.Column("projection_id", sa.UUID(), nullable=True),
        sa.Column("encoder", sa.String(length=200), nullable=False),
        sa.Column("encoder_revision", sa.String(length=80), nullable=False),
        sa.Column(
            "params", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("seed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("code_version", sa.String(length=80), nullable=False),
        sa.Column("quality", sa.String(length=10), nullable=False),
        sa.Column("device", sa.String(length=80), nullable=False),
        sa.Column("runtime_seconds", sa.Float(), nullable=False),
        sa.Column(
            "files", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("diversity_index", sa.Float(), nullable=True),
        sa.Column("current", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["photo_id"], ["photo.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["projection_id"], ["structure_projection.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_structure_result_job_id"), "structure_result", ["job_id"], unique=False
    )
    op.create_index(
        op.f("ix_structure_result_photo_id"), "structure_result", ["photo_id"], unique=False
    )
    op.create_index(
        op.f("ix_structure_result_projection_id"),
        "structure_result",
        ["projection_id"],
        unique=False,
    )
    op.create_table(
        "validation_run",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("dataset_id", sa.UUID(), nullable=True),
        sa.Column("workflow", sa.String(length=40), nullable=False),
        sa.Column(
            "config", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("config_version", sa.String(length=40), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "QUEUED",
                "RUNNING",
                "SUCCEEDED",
                "FAILED",
                name="run_status",
                native_enum=False,
                create_constraint=True,
                length=24,
            ),
            server_default="QUEUED",
            nullable=False,
        ),
        sa.Column("simulator", sa.Boolean(), nullable=False),
        sa.Column(
            "hardware", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("code_version", sa.String(length=80), nullable=True),
        sa.Column(
            "metrics", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("report_path", sa.String(length=300), nullable=True),
        sa.Column("progress", sa.Float(), server_default="0", nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["account.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["dataset_id"], ["dataset.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_validation_run_created_by"), "validation_run", ["created_by"], unique=False
    )
    op.create_index(
        op.f("ix_validation_run_dataset_id"), "validation_run", ["dataset_id"], unique=False
    )
    op.create_index(op.f("ix_validation_run_job_id"), "validation_run", ["job_id"], unique=False)
    op.create_table(
        "structure_cluster",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("result_id", sa.UUID(), nullable=False),
        sa.Column("index", sa.Integer(), nullable=False),
        sa.Column("color", sa.String(length=7), nullable=False),
        sa.Column("area_fraction", sa.Float(), nullable=False),
        sa.Column(
            "suggestions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column("label_taxon_id", sa.BigInteger(), nullable=True),
        sa.Column("named_by", sa.UUID(), nullable=True),
        sa.Column("named_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["label_taxon_id"], ["taxon.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["named_by"], ["account.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["result_id"], ["structure_result.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("result_id", "index", name="structure_cluster_index"),
    )
    op.create_index(
        op.f("ix_structure_cluster_named_by"), "structure_cluster", ["named_by"], unique=False
    )
    op.create_index(
        op.f("ix_structure_cluster_result_id"), "structure_cluster", ["result_id"], unique=False
    )
    op.create_table(
        "validation_result",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("item_id", sa.UUID(), nullable=True),
        sa.Column("external_id", sa.String(length=200), nullable=False),
        sa.Column(
            "expected", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "predicted",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("correct", sa.Boolean(), nullable=True),
        sa.Column("runtime_ms", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["item_id"], ["dataset_item.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["validation_run.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_validation_result_item_id"), "validation_result", ["item_id"], unique=False
    )
    op.create_index(
        op.f("ix_validation_result_run_id"), "validation_result", ["run_id"], unique=False
    )
    op.create_table(
        "idempotency_record",
        sa.Column("owner_hash", sa.String(length=64), nullable=False),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("state", sa.String(length=12), nullable=False),
        sa.Column("body_sha256", sa.String(length=64), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column(
            "headers", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("body", sa.LargeBinary(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("owner_hash", "key"),
    )
    op.create_index(
        "idempotency_record_created", "idempotency_record", ["created_at"], unique=False
    )
    op.create_table(
        "webhook",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("account_id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("url", sa.String(length=500), nullable=False),
        sa.Column(
            "events", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_webhook_account_id"), "webhook", ["account_id"], unique=False)
    op.create_index(op.f("ix_webhook_project_id"), "webhook", ["project_id"], unique=False)
    op.create_table(
        "webhook_delivery",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("webhook_id", sa.UUID(), nullable=False),
        sa.Column("event", sa.String(length=40), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("error", sa.String(length=200), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["webhook_id"], ["webhook.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_webhook_delivery_webhook_id"), "webhook_delivery", ["webhook_id"], unique=False
    )
    op.create_index(
        "webhook_delivery_hook_time", "webhook_delivery", ["webhook_id", "created_at"], unique=False
    )
    op.execute(AUDIT_FUNCTION)
    op.execute(
        "CREATE TRIGGER audit_event_no_update BEFORE UPDATE OR DELETE ON audit_event "
        "FOR EACH ROW EXECUTE FUNCTION audit_event_immutable()"
    )
    op.execute(
        "CREATE TRIGGER audit_event_no_truncate BEFORE TRUNCATE ON audit_event "
        "FOR EACH STATEMENT EXECUTE FUNCTION audit_event_immutable()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_event_no_truncate ON audit_event")
    op.execute("DROP TRIGGER IF EXISTS audit_event_no_update ON audit_event")
    op.execute("DROP FUNCTION IF EXISTS audit_event_immutable()")
    op.drop_index("webhook_delivery_hook_time", table_name="webhook_delivery")
    op.drop_index(op.f("ix_webhook_delivery_webhook_id"), table_name="webhook_delivery")
    op.drop_table("webhook_delivery")
    op.drop_index(op.f("ix_webhook_project_id"), table_name="webhook")
    op.drop_index(op.f("ix_webhook_account_id"), table_name="webhook")
    op.drop_table("webhook")
    op.drop_index("idempotency_record_created", table_name="idempotency_record")
    op.drop_table("idempotency_record")
    op.drop_index(op.f("ix_validation_result_run_id"), table_name="validation_result")
    op.drop_index(op.f("ix_validation_result_item_id"), table_name="validation_result")
    op.drop_table("validation_result")
    op.drop_index(op.f("ix_structure_cluster_result_id"), table_name="structure_cluster")
    op.drop_index(op.f("ix_structure_cluster_named_by"), table_name="structure_cluster")
    op.drop_table("structure_cluster")
    op.drop_index(op.f("ix_validation_run_job_id"), table_name="validation_run")
    op.drop_index(op.f("ix_validation_run_dataset_id"), table_name="validation_run")
    op.drop_index(op.f("ix_validation_run_created_by"), table_name="validation_run")
    op.drop_table("validation_run")
    op.drop_index(op.f("ix_structure_result_projection_id"), table_name="structure_result")
    op.drop_index(op.f("ix_structure_result_photo_id"), table_name="structure_result")
    op.drop_index(op.f("ix_structure_result_job_id"), table_name="structure_result")
    op.drop_table("structure_result")
    op.drop_index(op.f("ix_species_prediction_top_taxon_id"), table_name="species_prediction")
    op.drop_index(op.f("ix_species_prediction_photo_id"), table_name="species_prediction")
    op.drop_index(op.f("ix_species_prediction_job_id"), table_name="species_prediction")
    op.drop_index(op.f("ix_species_prediction_candidate_list_id"), table_name="species_prediction")
    op.drop_table("species_prediction")
    op.drop_index(op.f("ix_detection_photo_id"), table_name="detection")
    op.drop_index(op.f("ix_detection_job_id"), table_name="detection")
    op.drop_index(op.f("ix_detection_created_by"), table_name="detection")
    op.drop_geospatial_index(
        "idx_detection_geom", table_name="detection", postgresql_using="gist", column_name="geom"
    )
    op.drop_geospatial_table("detection")
    op.drop_index(op.f("ix_structure_projection_survey_id"), table_name="structure_projection")
    op.drop_index(
        op.f("ix_structure_projection_source_photo_id"), table_name="structure_projection"
    )
    op.drop_table("structure_projection")
    op.drop_index(op.f("ix_count_result_photo_id"), table_name="count_result")
    op.drop_index(op.f("ix_count_result_job_id"), table_name="count_result")
    op.drop_table("count_result")
    op.drop_index(op.f("ix_review_target_id"), table_name="review")
    op.drop_index(op.f("ix_review_second_reviewer_id"), table_name="review")
    op.drop_index(op.f("ix_review_reviewer_id"), table_name="review")
    op.drop_index(op.f("ix_review_project_id"), table_name="review")
    op.drop_index(op.f("ix_review_photo_id"), table_name="review")
    op.drop_table("review")
    op.drop_index("job_pending", table_name="job")
    op.drop_index("job_lease", table_name="job")
    op.drop_index(op.f("ix_job_project_id"), table_name="job")
    op.drop_index(op.f("ix_job_photo_id"), table_name="job")
    op.drop_index(op.f("ix_job_parent_id"), table_name="job")
    op.drop_index(op.f("ix_job_created_by"), table_name="job")
    op.drop_table("job")
    op.drop_index(op.f("ix_habitat_context_plot_id"), table_name="habitat_context")
    op.drop_index(op.f("ix_habitat_context_photo_id"), table_name="habitat_context")
    op.drop_table("habitat_context")
    op.drop_index(op.f("ix_evidence_sha256"), table_name="evidence")
    op.drop_index(op.f("ix_evidence_project_id"), table_name="evidence")
    op.drop_index(op.f("ix_evidence_photo_id"), table_name="evidence")
    op.drop_table("evidence")
    op.drop_index(op.f("ix_dataset_item_photo_id"), table_name="dataset_item")
    op.drop_index(op.f("ix_dataset_item_dataset_id"), table_name="dataset_item")
    op.drop_table("dataset_item")
    op.drop_index(op.f("ix_photo_uploaded_by"), table_name="photo")
    op.drop_index(op.f("ix_photo_survey_id"), table_name="photo")
    op.drop_index(op.f("ix_photo_sha256"), table_name="photo")
    op.drop_index(op.f("ix_photo_project_id"), table_name="photo")
    op.drop_index(op.f("ix_photo_plot_id"), table_name="photo")
    op.drop_index(op.f("ix_photo_phash"), table_name="photo")
    op.drop_geospatial_index(
        "idx_photo_location", table_name="photo", postgresql_using="gist", column_name="location"
    )
    op.drop_geospatial_index(
        "idx_photo_footprint", table_name="photo", postgresql_using="gist", column_name="footprint"
    )
    op.drop_geospatial_table("photo")
    op.drop_index(op.f("ix_plot_survey_id"), table_name="plot")
    op.drop_geospatial_index(
        "idx_plot_geom", table_name="plot", postgresql_using="gist", column_name="geom"
    )
    op.drop_geospatial_table("plot")
    op.drop_index(op.f("ix_survey_project_id"), table_name="survey")
    op.drop_geospatial_index(
        "idx_survey_area", table_name="survey", postgresql_using="gist", column_name="area"
    )
    op.drop_geospatial_table("survey")
    op.drop_table("project_member")
    op.drop_index(op.f("ix_dataset_project_id"), table_name="dataset")
    op.drop_table("dataset")
    op.drop_index(op.f("ix_summary_scope_id"), table_name="summary")
    op.drop_index(op.f("ix_summary_released_by"), table_name="summary")
    op.drop_index(op.f("ix_summary_created_by"), table_name="summary")
    op.drop_table("summary")
    op.drop_index(op.f("ix_session_account_id"), table_name="session")
    op.drop_table("session")
    op.drop_index(op.f("ix_project_created_by"), table_name="project")
    op.drop_index(op.f("ix_project_candidate_list_id"), table_name="project")
    op.drop_table("project")
    op.drop_index(op.f("ix_instance_settings_updated_by"), table_name="instance_settings")
    op.drop_table("instance_settings")
    op.drop_index(op.f("ix_gpu_session_requested_by"), table_name="gpu_session")
    op.drop_index(
        "gpu_session_one_active",
        table_name="gpu_session",
        postgresql_where=sa.text("state IN ('STARTING', 'READY', 'STOPPING')"),
    )
    op.drop_table("gpu_session")
    op.drop_index(op.f("ix_taxon_source_taxon_id"), table_name="taxon_source")
    op.drop_table("taxon_source")
    op.drop_table("candidate_list_taxon")
    op.drop_index(op.f("ix_api_key_account_id"), table_name="api_key")
    op.drop_table("api_key")
    op.drop_table("account_role")
    op.drop_table("worker")
    op.drop_table("trl_assessment")
    op.drop_index(op.f("ix_taxon_genus"), table_name="taxon")
    op.drop_index(op.f("ix_taxon_family"), table_name="taxon")
    op.drop_index(op.f("ix_taxon_canonical_name"), table_name="taxon")
    op.drop_table("taxon")
    op.drop_index(
        "model_registry_one_active", table_name="model_registry", postgresql_where=sa.text("active")
    )
    op.drop_table("model_registry")
    op.drop_geospatial_index(
        "idx_protected_area_geom",
        table_name="protected_area",
        postgresql_using="gist",
        column_name="geom",
    )
    op.drop_geospatial_table("protected_area")
    op.drop_index(op.f("ix_external_cache_service"), table_name="external_cache")
    op.drop_table("external_cache")
    op.drop_table("candidate_list")
    op.drop_index(op.f("ix_audit_event_actor_id"), table_name="audit_event")
    op.drop_index(op.f("ix_audit_event_action"), table_name="audit_event")
    op.drop_table("audit_event")
    op.drop_index("login_attempt_key_time", table_name="login_attempt")
    op.drop_table("login_attempt")
    op.drop_table("account")
