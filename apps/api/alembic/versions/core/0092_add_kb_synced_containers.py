# apps/api/alembic/versions/core/0092_add_kb_synced_containers.py

"""Adds synced Knowledge Base containers and the sources a synced check leaves out.

Revision ID: core_0092
Revises: core_0091
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0092"
down_revision = "core_0091"
branch_labels = None
depends_on = None

_CONTAINERS = "kb_synced_containers"
_EXCLUSIONS = "kb_integration_source_exclusions"


def upgrade() -> None:
    op.create_table(
        _CONTAINERS,
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("integration_resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("container", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("container_key", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=True),
        sa.Column("recursive", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_private", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_status", sa.String(length=16), server_default=sa.text("'ready'"), nullable=False
        ),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(
            "last_status IN ('ready','access_lost','disconnected','write_access','failed')",
            name="ck_kb_synced_containers_last_status",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["integration_resource_id"], ["integration_resources.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["deleted_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_kb_synced_containers_live",
        _CONTAINERS,
        ["workspace_id", "integration_resource_id", "container_key"],
        unique=True,
        postgresql_where=sa.text("deleted = false"),
    )
    op.create_index(
        "ix_kb_synced_containers_scan",
        _CONTAINERS,
        ["last_checked_at"],
        postgresql_where=sa.text("deleted = false"),
    )
    op.create_index("ix_kb_synced_containers_deleted_at", _CONTAINERS, ["deleted_at"])

    op.create_table(
        _EXCLUSIONS,
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("integration_resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["integration_resource_id"], ["integration_resources.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id",
            "integration_resource_id",
            "external_id",
            name="uq_kb_integration_source_exclusions_source",
        ),
    )

    # Both tables read through a personal resource, so a row belongs to one person in one workspace.
    for table, owner in ((_CONTAINERS, "created_by_user_id"), (_EXCLUSIONS, "user_id")):
        predicate = (
            "workspace_id = current_setting('app.current_workspace_id', true)::uuid "
            f"AND {owner} = current_setting('app.current_user_id', true)::uuid"
        )
        op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
        op.execute(sa.text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
        op.execute(
            sa.text(
                f'CREATE POLICY "{table}_owner_isolation" ON "{table}" '
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )
        op.execute(
            sa.text(
                f'CREATE POLICY "maintenance_access" ON "{table}" '
                "FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true)"
            )
        )


def downgrade() -> None:
    op.drop_table(_EXCLUSIONS)
    op.drop_table(_CONTAINERS)
