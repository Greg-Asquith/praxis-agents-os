# apps/api/alembic/versions/core/0089_add_media_generation_request.py

"""Keeps what each paid media call asked for, so a sweep can settle a call whose worker
stopped by saving the File the call would have made.

Revision ID: core_0089
Revises: core_0088
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0089"
down_revision = "core_0088"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "media_generations",
        sa.Column("request", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_index(
        "ix_media_generations_open_updated",
        "media_generations",
        ["updated_at"],
        postgresql_where=sa.text("status IN ('requested', 'running')"),
    )


def downgrade() -> None:
    op.drop_index("ix_media_generations_open_updated", table_name="media_generations")
    op.drop_column("media_generations", "request")
