# apps/api/alembic/versions/core/0104_add_agent_default_active_context.py

"""Adds each agent's default active context, which replaces the person's and workspace's."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0104"
down_revision = "core_0103"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column(
            "default_active_context",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("agents", "default_active_context")
