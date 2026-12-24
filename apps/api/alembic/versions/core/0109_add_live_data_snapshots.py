# apps/api/alembic/versions/core/0109_add_live_data_snapshots.py

"""Adds the saved data a widget draws, one row for each key.

Revision ID: core_0109
Revises: core_0108
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0109"
down_revision = "core_0108"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "live_data_snapshots",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("artifact_id", sa.UUID(), nullable=False),
        sa.Column("source_key", sa.String(length=32), nullable=False),
        sa.Column("option", sa.String(length=32), server_default=sa.text("''"), nullable=False),
        sa.Column("connection_id", sa.UUID(), nullable=True),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("source_hash", sa.String(length=64), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("written_by_agent_id", sa.UUID(), nullable=True),
        sa.Column("written_by_run_id", sa.UUID(), nullable=True),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["artifact_id"], ["artifacts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["integration_connections.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["written_by_agent_id"], ["agents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["written_by_run_id"], ["agent_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "artifact_id",
            "source_key",
            "option",
            "connection_id",
            "user_id",
            name="uq_live_data_snapshots_source",
            postgresql_nulls_not_distinct=True,
        ),
    )
    for column in (
        "workspace_id",
        "connection_id",
        "user_id",
        "written_by_agent_id",
        "written_by_run_id",
    ):
        op.create_index(f"ix_live_data_snapshots_{column}", "live_data_snapshots", [column])
    op.execute("ALTER TABLE live_data_snapshots ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE live_data_snapshots FORCE ROW LEVEL SECURITY")
    # A row with a person on it holds what only they may see. The rest is the workspace's.
    owner = (
        "workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
        "AND (user_id IS NULL "
        "OR user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY live_data_snapshots_owner_isolation ON live_data_snapshots "
        f"USING ({owner}) WITH CHECK ({owner})"
    )
    op.execute(
        "CREATE POLICY maintenance_access ON live_data_snapshots "
        "FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true)"
    )


def downgrade() -> None:
    op.drop_table("live_data_snapshots")
