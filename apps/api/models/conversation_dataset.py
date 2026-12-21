# apps/api/models/conversation_dataset.py

"""Conversation-scoped Parquet tables that agents query with SQL."""

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from models.base import Base, CreatedAtMixin, UUIDMixin


class ConversationDataset(Base, UUIDMixin, CreatedAtMixin):
    """Represents one ephemeral Parquet dataset scoped to a conversation."""

    __tablename__ = "conversation_datasets"

    workspace_id = Column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("agent_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    tool_call_id = Column(Text, nullable=True)
    tool_name = Column(Text, nullable=False)
    # None once another dataset takes the alias; the dataset is then expired and waits for the sweep.
    alias = Column(Text, nullable=True)
    storage_key = Column(Text, nullable=False)
    row_count = Column(BigInteger, nullable=False)
    size_bytes = Column(BigInteger, nullable=False)
    schema_json = Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    taint_sources = Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    metadata_json = Column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    expires_at = Column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "alias",
            name="uq_conversation_datasets_conversation_alias",
        ),
        Index("ix_conversation_datasets_workspace_id", "workspace_id"),
        Index("ix_conversation_datasets_run_id", "run_id"),
        Index("ix_conversation_datasets_expires_at", "expires_at"),
    )

    @property
    def tainted(self) -> bool:
        """True when any of the rows came from untrusted content."""
        return bool(self.taint_sources)
