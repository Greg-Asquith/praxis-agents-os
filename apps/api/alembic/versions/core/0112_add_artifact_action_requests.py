# apps/api/alembic/versions/core/0112_add_artifact_action_requests.py

"""Keeps one run for each request an Artifact makes for a change.

Revision ID: core_0112
Revises: core_0111
"""

from alembic import op

revision = "core_0112"
down_revision = "core_0111"
branch_labels = None
depends_on = None

_REQUEST_ID = "(metadata #>> '{artifact_call,request_id}')"


def upgrade() -> None:
    op.execute(
        "CREATE UNIQUE INDEX uq_agent_runs_artifact_request "
        f"ON agent_runs (workspace_id, user_id, {_REQUEST_ID}) "
        f"WHERE trigger = 'artifact' AND {_REQUEST_ID} IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_index("uq_agent_runs_artifact_request", table_name="agent_runs")
