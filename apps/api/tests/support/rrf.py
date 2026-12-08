# apps/api/tests/support/rrf.py

"""Reference reciprocal-rank fusion that the SQL search fusion must match."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class RankedId:
    """One identifier and its one-based rank in a source list."""

    id: UUID
    rank: int


@dataclass(frozen=True)
class FusedResult:
    """One fused retrieval result."""

    id: UUID
    score: float
    sources: frozenset[str]


def rrf_merge(
    lists: Mapping[str, Sequence[RankedId]],
    *,
    k: int,
    limit: int,
    weights: Mapping[str, float],
) -> list[FusedResult]:
    """Fuse ranked lists by weighted reciprocal rank, ties broken by id."""
    scores: dict[UUID, float] = defaultdict(float)
    sources: dict[UUID, set[str]] = defaultdict(set)
    for source, ranked_ids in lists.items():
        for ranked_id in ranked_ids:
            scores[ranked_id.id] += weights.get(source, 1.0) / (k + ranked_id.rank)
            sources[ranked_id.id].add(source)
    fused = [
        FusedResult(id=result_id, score=score, sources=frozenset(sources[result_id]))
        for result_id, score in scores.items()
    ]
    fused.sort(key=lambda item: (-item.score, item.id))
    return fused[:limit]
