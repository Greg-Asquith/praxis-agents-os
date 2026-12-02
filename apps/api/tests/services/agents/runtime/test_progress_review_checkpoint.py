# apps/api/tests/services/agents/runtime/test_progress_review_checkpoint.py

"""The review checkpoint keeps the live grant in step with what the run saved."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic_ai.usage import RunUsage

from services.agents.runtime.progress_review.checkpoint import review_if_due
from services.agents.runtime.progress_review.grant import RequestGrant, SavedProgressReviews
from services.agents.runtime.progress_review.verdict import ProgressReview
from services.agents.runtime.usage_limits import EffectiveUsageLimits, RuntimeUsageLimits

REVIEWER = "services.agents.runtime.progress_review.review.review_progress"


def _context(grant: RequestGrant, *, requests: int) -> SimpleNamespace:
    deps = SimpleNamespace(
        run=SimpleNamespace(id=uuid4(), metadata_json={}),
        agent=SimpleNamespace(name="Ads Agent", instructions="Report on spend."),
    )
    return SimpleNamespace(
        deps=deps,
        messages=[],
        usage=RunUsage(requests=requests),
        usage_limits=RuntimeUsageLimits(EffectiveUsageLimits(request_limit=2), grant=grant),
    )


async def test_failed_save_leaves_the_grant_unchanged(monkeypatch):
    async def reviewer(deps, digest) -> ProgressReview:
        return ProgressReview(verdict="continue", reason="On track.")

    async def persist(*args) -> None:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(REVIEWER, reviewer)
    grant = RequestGrant(max_grants=4, persist=persist)

    with pytest.raises(RuntimeError):
        await review_if_due(_context(grant, requests=2))

    # An unsaved grant would let the run past its step limit with no review on record.
    assert (grant.granted, grant.reviews) == (0, [])


async def test_no_second_review_once_a_person_was_asked(monkeypatch):
    calls = []

    async def reviewer(deps, digest) -> ProgressReview:
        calls.append(digest)
        return ProgressReview(verdict="continue", reason="On track.")

    monkeypatch.setattr(REVIEWER, reviewer)
    asked = SavedProgressReviews(
        reviews=[{"verdict": "ask_person", "reason": "Stuck.", "requests": 2}]
    )
    grant = RequestGrant(saved=asked, max_grants=4)

    await review_if_due(_context(grant, requests=2))

    # Parallel specialists at the same ceiling would each add a review past the saved cap.
    assert calls == []
    assert grant.saved is asked
