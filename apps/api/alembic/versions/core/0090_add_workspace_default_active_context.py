# apps/api/alembic/versions/core/0090_add_workspace_default_active_context.py

"""Adds the workspace default active context that new conversations start with.

Revision ID: core_0090
Revises: core_0089
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0090"
down_revision = "core_0089"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column(
            "default_active_context",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("workspaces", "default_active_context")
