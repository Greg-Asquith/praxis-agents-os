# apps/api/alembic/versions/core/0094_drop_scratch_entries_table.py

"""Drops the scratch entries table and its sweep jobs, which no agent tool writes or reads.

Revision ID: core_0094
Revises: core_0093
"""

import sqlalchemy as sa

from alembic import op

revision = "core_0094"
down_revision = "core_0093"
branch_labels = None
depends_on = None

_TABLE = "scratch_entries"
_TENANT_PREDICATE = "workspace_id = current_setting('app.current_workspace_id', true)::uuid"


def upgrade() -> None:
    op.execute(sa.text("DELETE FROM jobs WHERE kind = 'scratch.sweep_expired'"))
    op.drop_table(_TABLE)


def downgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=True),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_bytes", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_run_id", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("content_bytes >= 0", name="scratch_entries_content_bytes_check"),
        sa.CheckConstraint(
            "num_nonnulls(conversation_id, run_id) = 1",
            name="scratch_entries_scope_xor_check",
        ),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_run_id"], ["agent_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scratch_entries_workspace_id", _TABLE, ["workspace_id"])
    op.create_index("ix_scratch_entries_expires_at", _TABLE, ["expires_at"])
    op.create_index(
        "uq_scratch_conversation_name",
        _TABLE,
        ["conversation_id", "name"],
        unique=True,
        postgresql_where=sa.text("conversation_id IS NOT NULL"),
    )
    op.create_index(
        "uq_scratch_run_name",
        _TABLE,
        ["run_id", "name"],
        unique=True,
        postgresql_where=sa.text("run_id IS NOT NULL"),
    )
    op.execute(sa.text(f'ALTER TABLE "{_TABLE}" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(f'ALTER TABLE "{_TABLE}" FORCE ROW LEVEL SECURITY'))
    op.execute(
        sa.text(
            f'CREATE POLICY "{_TABLE}_tenant_isolation" ON "{_TABLE}" '
            f"USING ({_TENANT_PREDICATE}) WITH CHECK ({_TENANT_PREDICATE})"
        )
    )
    op.execute(
        sa.text(
            f'CREATE POLICY "maintenance_access" ON "{_TABLE}" '
            "FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true)"
        )
    )
