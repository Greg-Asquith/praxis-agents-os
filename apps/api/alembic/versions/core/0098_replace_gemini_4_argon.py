# apps/api/alembic/versions/core/0098_replace_gemini_4_argon.py

"""Moves Google Gemini 4 Argon selections to Neon.

Revision ID: core_0098
Revises: core_0097
"""

import os

import sqlalchemy as sa

from alembic import op

revision = "core_0098"
down_revision = "core_0097"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # An agent can pin a model while inheriting its provider from workspace or deployment.
    op.execute(
        sa.text("""
            UPDATE agents AS a
            SET model = 'gemini-4-neon'
            FROM workspaces AS w
            WHERE a.workspace_id = w.id
              AND a.model = 'gemini-4-argon'
              AND coalesce(a.model_provider, w.default_model_provider, :provider) = 'google'
        """).bindparams(provider=os.environ.get("DEFAULT_MODEL_PROVIDER", "openai"))
    )
    op.execute("""
        UPDATE workspaces
        SET default_model = 'gemini-4-neon'
        WHERE default_model_provider = 'google' AND default_model = 'gemini-4-argon'
    """)
    op.execute("""
        UPDATE classifiers
        SET model = 'gemini-4-neon'
        WHERE model_provider = 'google' AND model = 'gemini-4-argon'
    """)


def downgrade() -> None:
    # Original Argon selections can no longer be distinguished from explicit Neon selections.
    pass
