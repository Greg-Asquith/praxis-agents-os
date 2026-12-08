# apps/api/alembic/versions/core/0096_add_brand_kit_extraction.py

"""Lets a Brand Kit be read from a brand guide into a draft.

Revision ID: core_0096
Revises: core_0095
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "core_0096"
down_revision = "core_0095"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("brand_kits", sa.Column("extraction_status", sa.String(16), nullable=True))
    op.add_column("brand_kits", sa.Column("extraction_error", sa.Text(), nullable=True))
    op.add_column(
        "brand_kits",
        sa.Column(
            "guide_logos",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_brand_kits_extraction_status",
        "brand_kits",
        "extraction_status IS NULL OR extraction_status IN ('reading', 'failed')",
    )
    op.execute(
        "INSERT INTO ai_usage_purposes (key, label) VALUES ('brand_kit_extraction', 'Brand Kits') "
        "ON CONFLICT (key) DO NOTHING"
    )


def downgrade() -> None:
    op.execute("DELETE FROM ai_usage_events WHERE purpose = 'brand_kit_extraction'")
    op.execute("DELETE FROM ai_usage_purposes WHERE key = 'brand_kit_extraction'")
    op.drop_constraint("ck_brand_kits_extraction_status", "brand_kits", type_="check")
    op.drop_column("brand_kits", "guide_logos")
    op.drop_column("brand_kits", "extraction_error")
    op.drop_column("brand_kits", "extraction_status")
