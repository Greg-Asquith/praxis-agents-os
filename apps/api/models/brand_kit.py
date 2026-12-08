# apps/api/models/brand_kit.py

"""Brand Kits: a brand's colours, fonts, logos, voice, and rules for creative work."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from models.base import Base, CreatedAtMixin, TimestampMixin, UUIDMixin

BRAND_KIT_NAME_MAX_CHARS = 100
BRAND_KIT_STATUSES = ("draft", "confirmed")
BRAND_KIT_EXTRACTION_STATUSES = ("reading", "failed")
BRAND_KIT_LOGO_VARIANTS = ("primary", "mark", "on_dark", "on_light")
BRAND_KIT_LOGO_SHAPES = ("square", "landscape")


def _in_sql(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


class BrandKit(Base, UUIDMixin, TimestampMixin):
    """One brand. Workspace kits belong to a workspace; the one platform kit is the master."""

    __tablename__ = "brand_kits"

    scope = Column(String(16), nullable=False, server_default=text("'workspace'"))
    workspace_id = Column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True
    )
    name = Column(String(BRAND_KIT_NAME_MAX_CHARS), nullable=False)
    # Agents use only confirmed kits; a draft waits for a person to check it.
    status = Column(String(16), nullable=False, server_default=text("'draft'"))
    # Shapes are owned by services/brand_kits/schemas.py.
    colours = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    fonts = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    voice = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    rules = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    imagery = Column(Text, nullable=True)
    # Set while a model reads the brand guide into this draft, and if that fails.
    extraction_status = Column(String(16), nullable=True)
    extraction_error = Column(Text, nullable=True)
    # Logo variants the guide describes, as slots for a person to fill.
    guide_logos = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    source_file_id = Column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="SET NULL"), nullable=True
    )
    created_by_user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by_user_id = Column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "(scope = 'workspace' AND workspace_id IS NOT NULL) "
            "OR (scope = 'platform' AND workspace_id IS NULL)",
            name="ck_brand_kits_scope_owner",
        ),
        CheckConstraint(_in_sql("status", BRAND_KIT_STATUSES), name="ck_brand_kits_status"),
        CheckConstraint("length(btrim(name)) >= 1", name="ck_brand_kits_name"),
        CheckConstraint(
            "extraction_status IS NULL OR "
            + _in_sql("extraction_status", BRAND_KIT_EXTRACTION_STATUSES),
            name="ck_brand_kits_extraction_status",
        ),
        UniqueConstraint("workspace_id", "name", name="uq_brand_kits_workspace_name"),
        # The deployment has at most one master kit.
        Index(
            "uq_brand_kits_platform",
            "scope",
            unique=True,
            postgresql_where=text("scope = 'platform'"),
        ),
        Index("ix_brand_kits_source_file_id", "source_file_id"),
    )


class BrandKitLogo(Base, UUIDMixin, CreatedAtMixin):
    """One logo in a kit: an image File pinned to the revision the kit uses."""

    __tablename__ = "brand_kit_logos"

    kit_id = Column(
        UUID(as_uuid=True), ForeignKey("brand_kits.id", ondelete="CASCADE"), nullable=False
    )
    # Copied from the kit so row-level security can check ownership without a join.
    scope = Column(String(16), nullable=False, server_default=text("'workspace'"))
    workspace_id = Column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True
    )
    file_id = Column(UUID(as_uuid=True), ForeignKey("files.id", ondelete="CASCADE"), nullable=False)
    file_revision_id = Column(
        UUID(as_uuid=True), ForeignKey("file_revisions.id", ondelete="CASCADE"), nullable=False
    )
    variant = Column(String(16), nullable=False)
    shape = Column(String(16), nullable=False)
    position = Column(Integer, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "(scope = 'workspace' AND workspace_id IS NOT NULL) "
            "OR (scope = 'platform' AND workspace_id IS NULL)",
            name="ck_brand_kit_logos_scope_owner",
        ),
        CheckConstraint(
            _in_sql("variant", BRAND_KIT_LOGO_VARIANTS), name="ck_brand_kit_logos_variant"
        ),
        CheckConstraint(_in_sql("shape", BRAND_KIT_LOGO_SHAPES), name="ck_brand_kit_logos_shape"),
        UniqueConstraint("kit_id", "position", name="uq_brand_kit_logos_kit_position"),
        Index("ix_brand_kit_logos_file_id", "file_id"),
        Index("ix_brand_kit_logos_file_revision_id", "file_revision_id"),
        Index("ix_brand_kit_logos_workspace_id", "workspace_id"),
    )


class BrandKitLogoCopy(Base, UUIDMixin, CreatedAtMixin):
    """A workspace's copy of one master kit logo revision, made the first time it's used."""

    __tablename__ = "brand_kit_logo_copies"

    workspace_id = Column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    source_revision_id = Column(
        UUID(as_uuid=True), ForeignKey("file_revisions.id", ondelete="CASCADE"), nullable=False
    )
    file_id = Column(UUID(as_uuid=True), ForeignKey("files.id", ondelete="CASCADE"), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "source_revision_id", name="uq_brand_kit_logo_copies_source"
        ),
        Index("ix_brand_kit_logo_copies_source_revision_id", "source_revision_id"),
        Index("ix_brand_kit_logo_copies_file_id", "file_id"),
    )
