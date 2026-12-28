# apps/api/services/ai_usage/agent_run_accounting.py

"""Invocation usage attribution independent of ledger commit order."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from uuid import UUID, uuid4, uuid5

from pydantic_ai.usage import RequestUsage, RunUsage

from models.agent_run import AgentRun
from services.ai_usage.domain import PURPOSE_AGENT_RUN, AIUsageEventData
from services.ai_usage.pricing import CONTEXT_TIER_STANDARD
from services.ai_usage.utils import LongContextTally, usage_values


@dataclass(slots=True)
class AgentRunMeteringContext:
    """Captures each invocation before its awaited finalisation begins."""

    baseline: dict[str, int]
    usage: RunUsage
    provider: str
    model: str
    region: str | None = None
    # False for a run whose model is scripted, which spends nothing with a provider.
    metered: bool = True
    invocation_id: UUID = field(default_factory=uuid4)
    parent: AgentRunMeteringContext | None = None
    _long_context: LongContextTally = field(init=False)
    _children: dict[str, int] = field(default_factory=dict, init=False)
    _own: dict[str, int] | None = field(default=None, init=False)
    _event: AIUsageEventData | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self._long_context = LongContextTally(self.provider, self.model)

    def record_response(self, usage: RequestUsage) -> None:
        """Classifies one of this invocation's own model responses by its prompt size."""
        if self._own is None:
            self._long_context.add(usage)

    def freeze(self) -> dict[str, int]:
        """Freezes usage and attributes the whole child interval to its parent once."""
        if self._own is None:
            delta = {
                name: max(0, value - self.baseline[name]) if self.metered else 0
                for name, value in usage_values(self.usage).items()
            }
            self._own = {
                name: max(0, value - self._children.get(name, 0)) for name, value in delta.items()
            }
            if self.parent is not None:
                for name, value in delta.items():
                    self.parent._children[name] = self.parent._children.get(name, 0) + value
        return dict(self._own)

    def capture_run(self, run: AgentRun) -> None:
        """Captures attribution before cancellation can expire the ORM objects."""
        if self._event is not None:
            return
        self._event = AIUsageEventData(
            workspace_id=run.workspace_id,
            provider=self.provider,
            model=self.model,
            purpose=PURPOSE_AGENT_RUN,
            agent_id=run.agent_id,
            user_id=run.user_id,
            run_id=run.id,
            conversation_id=run.conversation_id,
            details={
                "usage_source": "accumulator_delta",
                "invocation_id": str(self.invocation_id),
                **({"region": self.region} if self.region else {}),
            },
        )

    def events(self, run: AgentRun | None = None) -> tuple[AIUsageEventData, ...]:
        """Returns one row per context tier, the standard row first and always present.

        Each row keeps the same ledger identity and usage on every settlement attempt.
        """
        if run is not None:
            self.capture_run(run)
        if self._event is None or self._event.run_id is None:
            raise RuntimeError("Invocation attribution has not been captured")
        run_id = self._event.run_id
        return tuple(
            replace(
                self._event,
                event_id=uuid5(run_id, f"{self.invocation_id}:{PURPOSE_AGENT_RUN}:{tier}"),
                details={**(self._event.details or {}), "context_tier": tier},
                **totals,
            )
            for tier, totals in self._long_context.split(self.freeze()).items()
            if tier == CONTEXT_TIER_STANDARD or any(totals.values())
        )
