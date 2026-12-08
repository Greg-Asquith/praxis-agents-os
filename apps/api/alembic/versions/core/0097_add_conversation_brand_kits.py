# apps/api/alembic/versions/core/0097_add_conversation_brand_kits.py

"""Lets conversations and schedules choose a Brand Kit, and tracks master logo copies.

Revision ID: core_0097
Revises: core_0096
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0097"
down_revision = "core_0096"
branch_labels = None
depends_on = None

_COPIES = "brand_kit_logo_copies"


def upgrade() -> None:
    op.add_column(
        "conversations", sa.Column("brand_kit_id", postgresql.UUID(as_uuid=True), nullable=True)
    )
    op.add_column(
        "conversations",
        sa.Column("no_brand", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_foreign_key(
        "conversations_brand_kit_id_fkey",
        "conversations",
        "brand_kits",
        ["brand_kit_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "conversations_brand_choice_check",
        "conversations",
        "NOT (no_brand AND brand_kit_id IS NOT NULL)",
    )
    op.create_index("ix_conversations_brand_kit_id", "conversations", ["brand_kit_id"])

    op.add_column(
        "agent_schedules", sa.Column("brand_kit_id", postgresql.UUID(as_uuid=True), nullable=True)
    )
    op.create_foreign_key(
        "agent_schedules_brand_kit_id_fkey",
        "agent_schedules",
        "brand_kits",
        ["brand_kit_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_agent_schedules_brand_kit_id", "agent_schedules", ["brand_kit_id"])

    op.create_table(
        _COPIES,
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_revision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("file_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["source_revision_id"], ["file_revisions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["file_id"], ["files.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id", "source_revision_id", name="uq_brand_kit_logo_copies_source"
        ),
    )
    op.create_index(
        "ix_brand_kit_logo_copies_source_revision_id", _COPIES, ["source_revision_id"]
    )
    op.create_index("ix_brand_kit_logo_copies_file_id", _COPIES, ["file_id"])

    predicate = "workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid"
    op.execute(sa.text(f'ALTER TABLE "{_COPIES}" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(f'ALTER TABLE "{_COPIES}" FORCE ROW LEVEL SECURITY'))
    op.execute(
        sa.text(
            f'CREATE POLICY "{_COPIES}_tenant_isolation" ON "{_COPIES}" '
            f"USING ({predicate}) WITH CHECK ({predicate})"
        )
    )
    op.execute(
        sa.text(
            f'CREATE POLICY "maintenance_access" ON "{_COPIES}" '
            "FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true)"
        )
    )


def downgrade() -> None:
    op.drop_table(_COPIES)
    op.drop_index("ix_agent_schedules_brand_kit_id", table_name="agent_schedules")
    op.drop_constraint("agent_schedules_brand_kit_id_fkey", "agent_schedules", type_="foreignkey")
    op.drop_column("agent_schedules", "brand_kit_id")
    op.drop_index("ix_conversations_brand_kit_id", table_name="conversations")
    op.drop_constraint("conversations_brand_choice_check", "conversations", type_="check")
    op.drop_constraint("conversations_brand_kit_id_fkey", "conversations", type_="foreignkey")
    op.drop_column("conversations", "no_brand")
    op.drop_column("conversations", "brand_kit_id")
