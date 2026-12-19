# apps/api/services/agents/runtime/execute/errors.py

"""Map internal execute-run exceptions to the public failure contract."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic_ai import UsageLimitExceeded
from pydantic_ai.capabilities.hooks import HookTimeoutError
from pydantic_ai.exceptions import (
    ContentFilterError,
    ModelAPIError,
    ModelAuthenticationError,
    ModelContextWindowExceededError,
    ModelNotFoundError,
    ModelQuotaExceededError,
    ModelRateLimitError,
    ModelServerError,
    ModelUnavailableError,
    UnexpectedModelBehavior,
)

from core.exceptions.general import ConflictError
from services.agents.models.domain import ModelConfigurationError
from services.agents.runtime.execution_control import ExecutionInterruptedError, InterruptionReason
from services.agents.runtime.usage_limits import BudgetLimitExceeded

DEFAULT_RUN_ERROR_CODE = "agent_run_failed"
_CHECKPOINT_HOOK = ("after_node_run", "checkpoint_node")


@dataclass(frozen=True)
class PublicRunError:
    """Client-safe fields persisted and emitted for a failed agent run."""

    code: str
    message: str
    completion_json: dict[str, Any] | None = None


_BUDGET_KINDS = {
    "request_limit": "requests",
    "input_tokens_limit": "input_tokens",
    "output_tokens_limit": "output_tokens",
    "total_tokens_limit": "total_tokens",
    "tool_calls_limit": "tool_calls",
    "per_request_input_tokens_limit": "per_request_input_tokens",
    "cost_limit": "cost",
}


def unknown_run_error_message(run_id: UUID) -> str:
    """Returns the message for a failure with no specific reason, naming the run for support."""
    return (
        "The run stopped because of an unexpected problem. Check which actions finished before "
        f"asking the agent to continue. If you contact support, quote reference {run_id}."
    )


def public_run_error(exc: Exception, *, run_id: UUID) -> PublicRunError:
    """Return the explicit public mapping for an execute-run exception."""
    from services.agent_runs.continuation_state import AgentRunResumeRequiresRecoveryError
    from services.agents.runtime.code_mode.state import CodeModeResumeRequiresRecoveryError

    if isinstance(exc, AgentRunResumeRequiresRecoveryError):
        return PublicRunError(
            code="agent_run_resume_requires_recovery",
            message=str(exc),
            completion_json=exc.completion_json,
        )

    if isinstance(exc, ExecutionInterruptedError):
        messages = {
            InterruptionReason.DURATION_EXPIRED: "The agent run reached its time limit.",
            InterruptionReason.LEASE_LOST: "The agent run stopped because execution ownership could not be confirmed.",
            InterruptionReason.PARENT_TERMINATED: "The specialist stopped because its parent run ended.",
            InterruptionReason.PROCESS_SHUTDOWN: "The agent run stopped during service shutdown.",
            InterruptionReason.REQUESTED_CANCELLATION: "The agent run was stopped.",
        }
        return PublicRunError(code=exc.reason.value, message=messages[exc.reason])
    if isinstance(exc, HookTimeoutError) and (exc.hook_name, exc.func_name) == _CHECKPOINT_HOOK:
        return PublicRunError(
            code="agent_checkpoint_timeout",
            message=(
                "The run stopped because saving progress took too long. Check which actions "
                "finished before asking the agent to continue."
            ),
        )
    if isinstance(exc, ModelConfigurationError):
        return PublicRunError(
            code=str(getattr(exc, "error_code", "model_configuration_error")),
            message=str(exc),
        )
    # OpenAI streams `invalid_prompt` when its classifier flags a prompt; Pydantic AI leaves it uncategorised.
    if isinstance(exc, ContentFilterError) or (
        isinstance(exc, ModelAPIError) and exc.provider_error_code == "invalid_prompt"
    ):
        return PublicRunError(
            code="model_content_blocked",
            message=(
                "The model provider's safety filter blocked this request. "
                "Rephrase the request, or try a different model for this agent."
            ),
        )
    if isinstance(exc, ModelAPIError) and (provider_error := _provider_error(exc)) is not None:
        return provider_error
    if isinstance(exc, ConflictError):
        return PublicRunError(
            code="agent_run_conflict",
            message=str(exc),
        )
    if isinstance(exc, UsageLimitExceeded):
        tripped_budget = _tripped_budget(exc)
        completion = {
            "error_code": "usage_limit_exceeded",
            **({"tripped_budget": tripped_budget} if tripped_budget is not None else {}),
        }
        if isinstance(exc, BudgetLimitExceeded) and type(exc.observed_total_tokens) is int:
            completion["observed_total_tokens"] = min(2**53 - 1, max(0, exc.observed_total_tokens))
        if isinstance(exc, BudgetLimitExceeded) and exc.progress_review is not None:
            completion["progress_review"] = exc.progress_review
        return PublicRunError(
            code="usage_limit_exceeded",
            message=_usage_limit_message(completion),
            completion_json=completion,
        )
    if isinstance(exc, CodeModeResumeRequiresRecoveryError):
        return PublicRunError(
            code="code_mode_resume_requires_recovery",
            message=(
                "This script stopped because its saved state could not be restored after "
                "one or more actions completed. Review the completed actions before continuing."
            ),
            completion_json=exc.completion_json,
        )
    if isinstance(exc, UnexpectedModelBehavior) and _TOOL_RETRIES_EXCEEDED in exc.message:
        return PublicRunError(
            code="tool_retries_exhausted",
            message=(
                "The agent stopped after several attempts at a tool call didn't pass its checks. "
                "Try again, or tell the agent what to change."
            ),
        )
    return PublicRunError(
        code=DEFAULT_RUN_ERROR_CODE,
        message=unknown_run_error_message(run_id),
    )


# Pydantic AI raises UnexpectedModelBehavior with this text when a tool's retries run out.
_TOOL_RETRIES_EXCEEDED = "exceeded max retries count"


# Most specific first: a context overflow is also a rejected request, and overload is unavailability.
_PROVIDER_ERRORS: tuple[tuple[type[ModelAPIError], str, str], ...] = (
    (
        ModelRateLimitError,
        "model_rate_limited",
        "The model provider is limiting requests. Try again later. "
        "If this continues, ask your administrator to check model access and quota.",
    ),
    (
        ModelQuotaExceededError,
        "model_quota_exceeded",
        "The model provider account has run out of quota or credits. "
        "Ask your administrator to check billing for this provider.",
    ),
    (
        ModelContextWindowExceededError,
        "model_context_window_exceeded",
        "This conversation is too long for the model. "
        "Start a new conversation or shorten the context to continue.",
    ),
    (
        ModelAuthenticationError,
        "model_access_denied",
        "The model provider rejected this deployment's credentials. "
        "Ask your administrator to check the provider key and model access.",
    ),
    (
        ModelNotFoundError,
        "model_not_found",
        "The model provider couldn't find this model. "
        "Ask your administrator to check the agent's model.",
    ),
    (
        ModelUnavailableError,
        "model_unavailable",
        "The model provider is temporarily unavailable. Try again shortly.",
    ),
    (
        ModelServerError,
        "model_unavailable",
        "The model provider is temporarily unavailable. Try again shortly.",
    ),
)


def _provider_error(exc: ModelAPIError) -> PublicRunError | None:
    for category, code, message in _PROVIDER_ERRORS:
        if isinstance(exc, category):
            return PublicRunError(code=code, message=message)
    return None


def _tripped_budget(exc: UsageLimitExceeded) -> dict[str, str | int] | None:
    """Extract only allowlisted framework limit metadata from the exception."""
    if isinstance(exc, BudgetLimitExceeded):
        kind = _BUDGET_KINDS.get(exc.kind)
        if kind is None:
            return None
        return {
            "kind": kind,
            "limit": exc.limit if isinstance(exc.limit, int) else str(exc.limit),
            "scope": "inherited" if exc.inherited else "local",
        }
    return None


def _usage_limit_message(completion: dict[str, Any]) -> str:
    tripped_budget = completion.get("tripped_budget")
    kind = tripped_budget.get("kind") if tripped_budget is not None else None
    if kind == "total_tokens" and "observed_total_tokens" in completion:
        return (
            f"This run stopped after counting {completion['observed_total_tokens']:,} tokens; "
            f"the limit for this run is {tripped_budget['limit']:,}. "
            "Start a new conversation or shorten the context to continue."
        )
    messages = {
        "requests": "The agent run stopped after reaching its request budget.",
        "input_tokens": "The agent run stopped after reaching its input token budget.",
        "output_tokens": "The agent run stopped after reaching its output token budget.",
        "total_tokens": "The agent run stopped after reaching its total token budget.",
        "tool_calls": "The agent run stopped after reaching its tool-call budget.",
    }
    return messages.get(str(kind), "The agent run exceeded its configured usage limit.")
