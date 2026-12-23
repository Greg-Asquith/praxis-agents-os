# apps/api/alembic/versions/core/0107_add_widget_artifacts.py

"""Adds the widget artifact type and the settings stored with each revision.

Revision ID: core_0107
Revises: core_0106
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0107"
down_revision = "core_0106"
branch_labels = None
depends_on = None

_TYPES = ("html", "markdown", "mermaid", "csv", "image-ref")


def _replace_type_check(types: tuple[str, ...]) -> None:
    op.drop_constraint("artifacts_type_check", "artifacts", type_="check")
    op.create_check_constraint(
        "artifacts_type_check",
        "artifacts",
        f"artifact_type IN ({', '.join(repr(value) for value in types)})",
    )


def upgrade() -> None:
    _replace_type_check((*_TYPES, "widget"))
    op.add_column(
        "artifact_revisions",
        sa.Column("live_settings", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("artifact_revisions", "live_settings")
    op.execute("DELETE FROM artifacts WHERE artifact_type = 'widget'")
    _replace_type_check(_TYPES)
