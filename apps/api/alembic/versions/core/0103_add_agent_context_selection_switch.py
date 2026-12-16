# apps/api/alembic/versions/core/0103_add_agent_context_selection_switch.py

"""Adds the workspace switch that lets agents select active context."""

import sqlalchemy as sa

from alembic import op

revision = "core_0103"
down_revision = "core_0100"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column(
            "agent_context_selection_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("workspaces", "agent_context_selection_enabled")
