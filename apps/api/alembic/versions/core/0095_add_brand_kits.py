# apps/api/alembic/versions/core/0095_add_brand_kits.py

"""Adds Brand Kits and their logos, with one optional master kit for the deployment.

Revision ID: core_0095
Revises: core_0094
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0095"
down_revision = "core_0094"
branch_labels = None
depends_on = None

_ACTIVE_WORKSPACE_ID = "NULLIF(current_setting('app.current_workspace_id', true), '')::uuid"
_WORKSPACE_ROW = f"scope = 'workspace' AND workspace_id = {_ACTIVE_WORKSPACE_ID}"
# Every workspace reads the master kit once it's confirmed; no tenant writes it.
_VISIBLE_KIT = (
    f"{_ACTIVE_WORKSPACE_ID} IS NOT NULL AND ({_WORKSPACE_ROW} "
    "OR (scope = 'platform' AND status = 'confirmed'))"
)
_VISIBLE_LOGO = (
    f"{_ACTIVE_WORKSPACE_ID} IS NOT NULL AND ({_WORKSPACE_ROW} OR (scope = 'platform' "  # noqa: S608
    "AND EXISTS (SELECT 1 FROM brand_kits kit WHERE kit.id = brand_kit_logos.kit_id "
    "AND kit.scope = 'platform' AND kit.status = 'confirmed')))"
)
_SCOPE_OWNER = (
    "(scope = 'workspace' AND workspace_id IS NOT NULL) "
    "OR (scope = 'platform' AND workspace_id IS NULL)"
)


def _protect(table: str, visible: str) -> None:
    op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY'))
    op.execute(
        sa.text(f'CREATE POLICY "{table}_tenant_select" ON "{table}" FOR SELECT USING ({visible})')
    )
    op.execute(
        sa.text(
            f'CREATE POLICY "{table}_tenant_insert" ON "{table}" '
            f"FOR INSERT WITH CHECK ({_WORKSPACE_ROW})"
        )
    )
    op.execute(
        sa.text(
            f'CREATE POLICY "{table}_tenant_update" ON "{table}" '
            f"FOR UPDATE USING ({_WORKSPACE_ROW}) WITH CHECK ({_WORKSPACE_ROW})"
        )
    )
    op.execute(
        sa.text(
            f'CREATE POLICY "{table}_tenant_delete" ON "{table}" FOR DELETE USING ({_WORKSPACE_ROW})'
        )
    )
    op.execute(
        sa.text(
            f'CREATE POLICY "maintenance_access" ON "{table}" '
            "FOR ALL TO CURRENT_USER USING (true) WITH CHECK (true)"
        )
    )


def upgrade() -> None:
    op.create_table(
        "brand_kits",
        sa.Column(
            "scope", sa.String(length=16), server_default=sa.text("'workspace'"), nullable=False
        ),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'draft'"), nullable=False
        ),
        sa.Column(
            "colours",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "fonts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "voice",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "rules",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("imagery", sa.Text(), nullable=True),
        sa.Column("source_file_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(_SCOPE_OWNER, name="ck_brand_kits_scope_owner"),
        sa.CheckConstraint("status IN ('draft', 'confirmed')", name="ck_brand_kits_status"),
        sa.CheckConstraint("length(btrim(name)) >= 1", name="ck_brand_kits_name"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_file_id"], ["files.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "name", name="uq_brand_kits_workspace_name"),
    )
    op.create_index(
        "uq_brand_kits_platform",
        "brand_kits",
        ["scope"],
        unique=True,
        postgresql_where=sa.text("scope = 'platform'"),
    )
    op.create_index("ix_brand_kits_source_file_id", "brand_kits", ["source_file_id"])

    op.create_table(
        "brand_kit_logos",
        sa.Column("kit_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "scope", sa.String(length=16), server_default=sa.text("'workspace'"), nullable=False
        ),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("file_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("file_revision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("variant", sa.String(length=16), nullable=False),
        sa.Column("shape", sa.String(length=16), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(_SCOPE_OWNER, name="ck_brand_kit_logos_scope_owner"),
        sa.CheckConstraint(
            "variant IN ('primary', 'mark', 'on_dark', 'on_light')",
            name="ck_brand_kit_logos_variant",
        ),
        sa.CheckConstraint("shape IN ('square', 'landscape')", name="ck_brand_kit_logos_shape"),
        sa.ForeignKeyConstraint(["kit_id"], ["brand_kits.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["file_id"], ["files.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["file_revision_id"], ["file_revisions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("kit_id", "position", name="uq_brand_kit_logos_kit_position"),
    )
    op.create_index("ix_brand_kit_logos_file_id", "brand_kit_logos", ["file_id"])
    op.create_index("ix_brand_kit_logos_file_revision_id", "brand_kit_logos", ["file_revision_id"])
    op.create_index("ix_brand_kit_logos_workspace_id", "brand_kit_logos", ["workspace_id"])

    _protect("brand_kits", _VISIBLE_KIT)
    _protect("brand_kit_logos", _VISIBLE_LOGO)


def downgrade() -> None:
    op.drop_table("brand_kit_logos")
    op.drop_table("brand_kits")
