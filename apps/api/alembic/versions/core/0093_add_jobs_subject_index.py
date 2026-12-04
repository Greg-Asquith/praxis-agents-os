# apps/api/alembic/versions/core/0093_add_jobs_subject_index.py

"""Indexes jobs by subject, so ingestion can find a revision's extraction job.

Revision ID: core_0093
Revises: core_0092
"""

from alembic import op

revision = "core_0093"
down_revision = "core_0092"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_jobs_subject", "jobs", ["subject_id", "kind"])


def downgrade() -> None:
    op.drop_index("ix_jobs_subject", table_name="jobs")
