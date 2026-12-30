# apps/api/alembic/versions/core/0113_add_artifact_model_call_purpose.py

"""Adds the usage purpose for a model call that an Artifact makes.

Revision ID: core_0113
Revises: core_0112
"""

from alembic import op

revision = "core_0113"
down_revision = "core_0112"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO ai_usage_purposes (key, label) VALUES ('artifact_model_call', 'Artifacts') "
        "ON CONFLICT (key) DO NOTHING"
    )


def downgrade() -> None:
    op.execute("DELETE FROM ai_usage_events WHERE purpose = 'artifact_model_call'")
    op.execute("DELETE FROM ai_usage_purposes WHERE key = 'artifact_model_call'")
