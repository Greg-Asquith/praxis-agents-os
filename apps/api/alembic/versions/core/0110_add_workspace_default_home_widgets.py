# apps/api/alembic/versions/core/0110_add_workspace_default_home_widgets.py

"""Adds the Home widgets that members of a workspace start with.

Revision ID: core_0110
Revises: core_0109
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0110"
down_revision = "core_0109"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column("default_home_widgets", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("workspaces", "default_home_widgets")
