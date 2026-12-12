# apps/api/alembic/versions/core/0100_add_conversation_pins.py

"""Adds personal conversation pins within each workspace."""

import sqlalchemy as sa

from alembic import op

revision = "core_0100"
down_revision = "core_0099"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversation_pins",
        sa.Column(
            "workspace_id",
            sa.UUID(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "conversation_id",
            sa.UUID(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("workspace_id", "user_id", "conversation_id"),
    )
    op.execute("ALTER TABLE conversation_pins ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_pins FORCE ROW LEVEL SECURITY")
    owner = (
        "workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
        "AND user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid"
    )
    op.execute(
        f"CREATE POLICY conversation_pins_owner_isolation ON conversation_pins "
        f"USING ({owner}) WITH CHECK ({owner})"
    )
    op.execute(
        "CREATE POLICY maintenance_access ON conversation_pins "
        "FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true)"
    )


def downgrade() -> None:
    op.drop_table("conversation_pins")
