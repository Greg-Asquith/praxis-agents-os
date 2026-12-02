# apps/api/alembic/versions/core/0091_add_membership_default_active_context.py

"""Adds each member's own default active context, which replaces the workspace default for them.

Revision ID: core_0091
Revises: core_0090
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0091"
down_revision = "core_0090"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "workspace_memberships",
        sa.Column(
            "default_active_context",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("workspace_memberships", "default_active_context")
