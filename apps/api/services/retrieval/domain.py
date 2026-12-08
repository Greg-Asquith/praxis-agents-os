# apps/api/services/retrieval/domain.py

"""Shared retrieval value objects."""

from dataclasses import dataclass
from uuid import UUID

RRF_K = 60


@dataclass(frozen=True)
class RerankItem:
    """Minimal result data exposed to a future reranker."""

    id: UUID
    content: str
    score: float
