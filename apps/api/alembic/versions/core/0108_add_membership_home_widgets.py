# apps/api/alembic/versions/core/0108_add_membership_home_widgets.py

"""Adds each member's own Home widget layout.

Revision ID: core_0108
Revises: core_0107
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0108"
down_revision = "core_0107"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "workspace_memberships",
        sa.Column("home_widgets", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("workspace_memberships", "home_widgets")
