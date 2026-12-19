"""add_cortex_evidence_layer_tables

Revision ID: e1b4c8d9f012
Revises: 97d60a4a5cad
Create Date: 2026-12-06 16:00:00.000000

"""
from alembic import op

import sqlalchemy as sa

revision = "e1b4c8d9f012"
down_revision = "97d60a4a5cad"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "evidence_artifacts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("trace_id", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("source_uri", sa.String(length=512), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("raw_payload", sa.Text(), nullable=True),
        sa.Column("meta_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("content_sha256"),
    )
    op.create_index(
        "ix_evidence_artifacts_trace_id",
        "evidence_artifacts",
        ["trace_id"],
        unique=False,
    )
    op.create_index(
        "ix_evidence_artifacts_user_id",
        "evidence_artifacts",
        ["user_id"],
        unique=False,
    )
    op.create_table(
        "evidence_bundles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("trace_id", sa.String(length=128), nullable=False),
        sa.Column("agent_name", sa.String(length=64), nullable=False),
        sa.Column("intent_action", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("bundle_sha256", sa.String(length=64), nullable=True),
        sa.Column("sealed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("trace_id"),
    )
    op.create_index(
        "ix_evidence_bundles_agent_name",
        "evidence_bundles",
        ["agent_name"],
        unique=False,
    )
    op.create_index(
        "ix_evidence_bundles_status",
        "evidence_bundles",
        ["status"],
        unique=False,
    )
    op.create_table(
        "evidence_claims",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("bundle_id", sa.String(length=36), nullable=False),
        sa.Column("artifact_id", sa.String(length=36), nullable=False),
        sa.Column("subject", sa.String(length=128), nullable=False),
        sa.Column("predicate", sa.String(length=128), nullable=False),
        sa.Column("value_text", sa.Text(), nullable=False),
        sa.Column(
            "numeric_value", sa.Numeric(precision=18, scale=4), nullable=True
        ),
        sa.Column("locator", sa.String(length=256), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["artifact_id"],
            ["evidence_artifacts.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["bundle_id"],
            ["evidence_bundles.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_evidence_claims_bundle_id",
        "evidence_claims",
        ["bundle_id"],
        unique=False,
    )
    op.create_index(
        "ix_evidence_claims_artifact_id",
        "evidence_claims",
        ["artifact_id"],
        unique=False,
    )


def downgrade():
    op.drop_table("evidence_claims")
    op.drop_table("evidence_bundles")
    op.drop_table("evidence_artifacts")
