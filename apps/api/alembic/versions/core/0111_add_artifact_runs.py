# apps/api/alembic/versions/core/0111_add_artifact_runs.py

"""Lets a run and its conversation record one tool call that an Artifact or widget asked for.

Revision ID: core_0111
Revises: core_0110
"""

from alembic import op

revision = "core_0111"
down_revision = "core_0110"
branch_labels = None
depends_on = None

_TRIGGERS = "'interactive', 'scheduled', 'delegated', 'event'"
_SOURCES = "'direct', 'scheduled', 'delegated', 'event'"


def _replace(name: str, table: str, condition: str) -> None:
    op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, condition)


def upgrade() -> None:
    _replace("agent_runs_trigger_check", "agent_runs", f"trigger IN ({_TRIGGERS}, 'artifact')")
    _replace("conversations_source_check", "conversations", f"source IN ({_SOURCES}, 'artifact')")
    _replace(
        "conversations_child_private_check",
        "conversations",
        "source NOT IN ('delegated', 'artifact') OR visibility = 'private'",
    )


def downgrade() -> None:
    # Messages first: their foreign key doesn't cascade. A run goes with its conversation.
    op.execute(
        "DELETE FROM conversation_messages WHERE conversation_id IN "
        "(SELECT id FROM conversations WHERE source = 'artifact')"
    )
    op.execute("DELETE FROM conversations WHERE source = 'artifact'")
    _replace(
        "conversations_child_private_check",
        "conversations",
        "source != 'delegated' OR visibility = 'private'",
    )
    _replace("conversations_source_check", "conversations", f"source IN ({_SOURCES})")
    _replace("agent_runs_trigger_check", "agent_runs", f"trigger IN ({_TRIGGERS})")
