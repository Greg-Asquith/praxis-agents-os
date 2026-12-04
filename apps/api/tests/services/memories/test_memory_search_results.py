# apps/api/tests/services/memories/test_memory_search_results.py

"""Memory search limits and model-visible output bounds."""

import json
from uuid import uuid4

from core.settings import settings
from services.agents.runtime.entity_references.domain import MemoryReference
from services.agents.runtime.tools.memory_results import (
    SearchMemoryOutput,
    build_bounded_search_output,
)


def _hit(index: int) -> dict[str, object]:
    return {
        "id": f"memory-{index}",
        "reference": MemoryReference(entity_id=uuid4(), label=f"Memory {index}").model_dump(
            mode="json"
        ),
        "scope": "workspace",
        "memory_type": "fact",
        "title": f"Memory {index}",
        "content": "\\quoted\n" * settings.MEMORY_MAX_CHARS,
        "source": "interactive",
        "created_by": "agent",
        "created_by_user_id": None,
        "effective_confidence": 0.8,
        "score": 0.1,
    }


def test_structured_search_output_stays_within_its_exact_budget() -> None:
    output = build_bounded_search_output(
        query="durable client context",
        hits=[_hit(index) for index in range(settings.MEMORY_SEARCH_MAX_LIMIT)],
        used_lexical_fallback=False,
        max_chars=settings.MEMORY_SEARCH_RESULT_MAX_CHARS,
    )

    serialized = json.dumps(
        output,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    assert len(serialized) <= settings.MEMORY_SEARCH_RESULT_MAX_CHARS
    assert output["results_truncated"] is True
    assert output["total"] < output["matches_found"]
    assert output["next_step"]
    SearchMemoryOutput.model_validate(output)
