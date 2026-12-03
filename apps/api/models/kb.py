# apps/api/models/kb.py

"""Knowledge-base documents and retrieval chunks."""

from uuid import uuid4

from pgvector.sqlalchemy import HALFVEC
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID

from models.base import Base, BaseModel, CreatedAtMixin, TimestampMixin, UUIDMixin


class KBDocument(BaseModel):
    """Canonical knowledge-base document with explicit ownership."""

    __tablename__ = "kb_documents"

    scope = Column(String(16), nullable=False, server_default=text("'workspace'"))
    is_published = Column(Boolean, nullable=False, server_default=text("false"))
    workspace_id = Column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    title = Column(String(500), nullable=False)
    concept_id = Column(String(512), nullable=True, index=True)
    source_type = Column(String(32), nullable=False)
    source_updated_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(16), nullable=False, server_default=text("'pending'"))
    processing_error = Column(Text, nullable=True)
    processing_attempts = Column(Integer, nullable=False, server_default=text("0"))
    content_hash = Column(String(64), nullable=False, server_default=text("''"))
    # Changed with every queued ingestion, so ingestion never labels newer content.
    source_version = Column(
        UUID(as_uuid=True),
        nullable=False,
        default=uuid4,
        server_default=text("gen_random_uuid()"),
    )
    content_md = Column(Text, nullable=True)
    summary = Column(Text, nullable=True)
    file_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey("file_revisions.id", ondelete="SET NULL"),
        nullable=True,
    )
    integration_resource_id = Column(
        UUID(as_uuid=True),
        ForeignKey("integration_resources.id", ondelete="SET NULL"),
        nullable=True,
    )
    external_id = Column(String(255), nullable=True)
    external_url = Column(Text, nullable=True)
    source_sync_status = Column(String(24), nullable=True)
    source_synced_at = Column(DateTime(timezone=True), nullable=True)
    is_private = Column(Boolean, nullable=False, server_default=text("false"))
    created_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    annotation_enabled = Column(Boolean, nullable=False)
    chunk_count = Column(Integer, nullable=False, server_default=text("0"))
    meta = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    tsv = Column(
        TSVECTOR,
        Computed(
            "to_tsvector('english', coalesce(title, '') || ' ' || coalesce(summary, ''))",
            persisted=True,
        ),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "(scope = 'workspace' AND workspace_id IS NOT NULL) OR "
            "(scope = 'platform' AND workspace_id IS NULL)",
            name="kb_documents_scope_owner_check",
        ),
        CheckConstraint(
            "scope = 'workspace' OR (source_type IN ('manual', 'upload') "
            "AND is_private = false AND integration_resource_id IS NULL "
            "AND external_id IS NULL AND external_url IS NULL "
            "AND NOT (meta ?| ARRAY['conversation_id', 'source_conversation_id', 'workspace_id']))",
            name="kb_documents_platform_content_check",
        ),
        CheckConstraint(
            "scope = 'platform' OR is_published = false",
            name="kb_documents_workspace_publication_check",
        ),
        Index(
            "ix_kb_documents_platform_created",
            "created_at",
            postgresql_where=text("scope = 'platform' AND is_published = true AND deleted = false"),
        ),
        CheckConstraint(
            "source_type IN ('upload','url','manual','conversation','integration')",
            name="ck_kb_documents_source_type",
        ),
        CheckConstraint(
            "status IN ('pending','processing','ready','error')",
            name="ck_kb_documents_status",
        ),
        CheckConstraint(
            "source_sync_status IN ('pending','ready','unavailable','disconnected','error')",
            name="ck_kb_documents_source_sync_status",
        ),
        CheckConstraint(
            "(source_type IN ('url', 'integration') "
            "AND source_sync_status IS NOT NULL) OR "
            "(source_type NOT IN ('url', 'integration') "
            "AND source_sync_status IS NULL AND source_synced_at IS NULL)",
            name="ck_kb_documents_refreshable_source",
        ),
        CheckConstraint(
            "(source_type = 'integration' AND external_id IS NOT NULL) OR "
            "(source_type <> 'integration' AND integration_resource_id IS NULL)",
            name="ck_kb_documents_integration_binding",
        ),
        CheckConstraint(
            "processing_attempts >= 0",
            name="ck_kb_documents_processing_attempts_nonnegative",
        ),
        CheckConstraint("chunk_count >= 0", name="ck_kb_documents_chunk_count_nonnegative"),
        Index("ix_kb_documents_workspace_status", "workspace_id", "status"),
        Index("ix_kb_documents_integration_resource", "integration_resource_id"),
        Index(
            "ix_kb_documents_integration_source",
            "integration_resource_id",
            "external_id",
            postgresql_where=text("source_type = 'integration' AND deleted = false"),
        ),
        Index(
            "ix_kb_documents_source_scan",
            "source_synced_at",
            postgresql_where=text(
                "source_type IN ('url', 'integration') AND deleted = false "
                "AND source_sync_status IN ('ready', 'error', 'unavailable')"
            ),
        ),
        Index("ix_kb_documents_tsv", "tsv", postgresql_using="gin"),
    )


class KBChunk(Base, UUIDMixin, TimestampMixin):
    """Exact document substring with lexical and semantic retrieval fields."""

    __tablename__ = "kb_chunks"

    document_id = Column(
        UUID(as_uuid=True),
        ForeignKey("kb_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    scope = Column(String(16), nullable=False, server_default=text("'workspace'"))
    is_published = Column(Boolean, nullable=False, server_default=text("false"))
    workspace_id = Column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    context_line = Column(Text, nullable=True)
    char_start = Column(Integer, nullable=False)
    char_end = Column(Integer, nullable=False)
    token_estimate = Column(Integer, nullable=False)
    embedding = Column(HALFVEC(1024), nullable=True)
    embedding_provider = Column(String(32), nullable=True)
    embedding_model = Column(String(128), nullable=True)
    embedding_dims = Column(Integer, nullable=True)
    tsv = Column(
        TSVECTOR,
        Computed(
            "to_tsvector('english', coalesce(context_line, '') || ' ' || content)",
            persisted=True,
        ),
        nullable=True,
    )
    meta = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))

    __table_args__ = (
        CheckConstraint(
            "(scope = 'workspace' AND workspace_id IS NOT NULL) OR "
            "(scope = 'platform' AND workspace_id IS NULL)",
            name="kb_chunks_scope_owner_check",
        ),
        CheckConstraint(
            "scope = 'platform' OR is_published = false",
            name="kb_chunks_workspace_publication_check",
        ),
        CheckConstraint("char_end > char_start", name="ck_kb_chunks_char_range"),
        CheckConstraint("token_estimate >= 0", name="ck_kb_chunks_token_estimate_nonnegative"),
        CheckConstraint(
            "("
            "embedding IS NULL AND embedding_provider IS NULL "
            "AND embedding_model IS NULL AND embedding_dims IS NULL"
            ") OR ("
            "embedding IS NOT NULL AND embedding_provider IS NOT NULL "
            "AND embedding_model IS NOT NULL AND embedding_dims IS NOT NULL"
            ")",
            name="ck_kb_chunks_embedding_metadata_all_or_none",
        ),
        UniqueConstraint("document_id", "chunk_index", name="uq_kb_chunks_document_index"),
        Index(
            "ix_kb_chunks_document_pending_embedding",
            "document_id",
            postgresql_where=text("embedding IS NULL"),
        ),
        Index("ix_kb_chunks_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_kb_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "halfvec_cosine_ops"},
            postgresql_with={"m": 16, "ef_construction": 64},
        ),
    )


class KBSyncedContainer(BaseModel):
    """One provider container whose new sources a person imports automatically."""

    __tablename__ = "kb_synced_containers"

    workspace_id = Column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    integration_resource_id = Column(
        UUID(as_uuid=True),
        ForeignKey("integration_resources.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    # The provider's browse reference, and its SHA-256 as sorted JSON for the unique index.
    container = Column(JSONB, nullable=False)
    container_key = Column(String(64), nullable=False)
    title = Column(String(500), nullable=True)
    recursive = Column(Boolean, nullable=False, server_default=text("false"))
    is_private = Column(Boolean, nullable=False, server_default=text("true"))
    last_checked_at = Column(DateTime(timezone=True), nullable=True)
    last_status = Column(String(16), nullable=False, server_default=text("'ready'"))

    __table_args__ = (
        CheckConstraint(
            "last_status IN ('ready','access_lost','disconnected','write_access','failed')",
            name="ck_kb_synced_containers_last_status",
        ),
        Index(
            "uq_kb_synced_containers_live",
            "workspace_id",
            "integration_resource_id",
            "container_key",
            unique=True,
            postgresql_where=text("deleted = false"),
        ),
        Index(
            "ix_kb_synced_containers_scan",
            "last_checked_at",
            postgresql_where=text("deleted = false"),
        ),
    )


class KBIntegrationSourceExclusion(Base, UUIDMixin, CreatedAtMixin):
    """A provider source whose document its creator deleted, so a synced check skips it."""

    __tablename__ = "kb_integration_source_exclusions"

    workspace_id = Column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    integration_resource_id = Column(
        UUID(as_uuid=True),
        ForeignKey("integration_resources.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    external_id = Column(String(255), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "integration_resource_id",
            "external_id",
            name="uq_kb_integration_source_exclusions_source",
        ),
    )
