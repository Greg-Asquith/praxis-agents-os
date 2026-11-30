# apps/api/services/ai_usage/run_metered_helper.py

"""Shared durable lifecycle for one helper-model invocation."""

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.capabilities import Hooks
from pydantic_ai.messages import ModelResponse
from pydantic_ai.usage import RequestUsage, RunUsage
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.auth import AuthorizationError
from services.ai_usage.admit_platform_ingestion import admit_platform_ingestion
from services.ai_usage.domain import AIUsageEventData
from services.ai_usage.pricing import CONTEXT_TIER_STANDARD
from services.ai_usage.record_durable import record_ai_usage_durable
from services.ai_usage.utils import LongContextTally, usage_values
from utils.content import ContentScope

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class HelperUsage:
    """A helper's summed usage, with each model response classified by its prompt size."""

    long_context: LongContextTally
    usage: RunUsage = field(default_factory=RunUsage)
    # Pass to each agent run as `capabilities=[...]`, so its responses are classified.
    capability: Hooks[Any] = field(init=False)

    def __post_init__(self) -> None:
        self.capability = Hooks(after_model_request=self._after_model_request)

    def add(self, response: RequestUsage) -> None:
        """Adds one response the helper received outside an agent run."""
        self.usage.incr(response)
        self.long_context.add(response)

    def _after_model_request(
        self, ctx: RunContext[Any], *, request_context: Any, response: ModelResponse
    ) -> ModelResponse:
        self.long_context.add(response.usage)
        return response

    def events(self, event: AIUsageEventData, region: str | None) -> list[AIUsageEventData]:
        """Returns one row per context tier, the standard row first and always present."""
        details = {**(event.details or {}), **({"region": region} if region else {})}
        return [
            replace(event, details={**details, "context_tier": tier}, **totals)
            for tier, totals in self.long_context.split(usage_values(self.usage)).items()
            if tier == CONTEXT_TIER_STANDARD or any(totals.values())
        ]


async def run_metered_helper[T](
    event: AIUsageEventData,
    call: Callable[[RunUsage], Awaitable[T]],
    *,
    db: AsyncSession | None = None,
) -> T:
    """Runs a helper that isn't priced by prompt size, such as image or audio, as one row."""
    usage = RunUsage()
    return await _run_and_record(
        event, lambda: call(usage), lambda: [replace(event, **usage_values(usage))], db=db
    )


async def run_tiered_helper[T](
    event: AIUsageEventData,
    call: Callable[[HelperUsage], Awaitable[T]],
    *,
    region: str | None = None,
    db: AsyncSession | None = None,
) -> T:
    """Runs a text model helper and records one row per context tier, with its region."""
    metered = HelperUsage(LongContextTally(event.provider, event.model))
    return await _run_and_record(
        event, lambda: call(metered), lambda: metered.events(event, region), db=db
    )


async def _run_and_record[T](
    event: AIUsageEventData,
    call: Callable[[], Awaitable[T]],
    events: Callable[[], Sequence[AIUsageEventData]],
    *,
    db: AsyncSession | None,
) -> T:
    """Runs the call with owned usage and durably records known usage in finally."""
    if event.scope == ContentScope.PLATFORM:
        if db is None:
            raise AuthorizationError("Platform ingestion requires a maintenance session")
        await admit_platform_ingestion(db)
    try:
        return await call()
    finally:
        try:
            for row in events():
                await record_ai_usage_durable(row)
        except Exception:
            logger.warning("Failed to finalize helper AI usage", exc_info=True)
