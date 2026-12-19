# apps/api/alembic/versions/core/0105_replace_gemini_decision_1.py

"""Moves classifiers from Gemini Decision 1 to Gemini Decision 2.

Revision ID: core_0105
Revises: core_0104
"""

from alembic import op

revision = "core_0105"
down_revision = "core_0104"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Only classifiers can save a Decisions model.
    op.execute("""
        UPDATE classifiers
        SET model = 'gemini-decision-2'
        WHERE model_provider = 'google' AND model = 'gemini-decision-1'
    """)


def downgrade() -> None:
    # Original Decision 1 selections can no longer be distinguished from Decision 2 selections.
    pass
