# apps/api/services/agent_runs/run_outcome_log.py

"""Logs one outcome per run without prompts, file contents, or provider text."""

import logging
import traceback
from collections.abc import Mapping
from datetime import UTC, datetime
from uuid import UUID

from core.settings import settings
from models.agent_run import AgentRun
from services.agent_runs.domain import RUN_STATUS_FAILED

logger = logging.getLogger(__name__)

_SETTLED_RUN_ATTRIBUTE = "_settled_run_id"
_MAX_CHAINED_EXCEPTIONS = 5
# Failures a rule or a person caused, which need no investigation.
_EXPECTED_FAILURE_CODES = frozenset(
    {
        "agent_run_cancel_requested",
        "approval_expired",
        "run_parent_terminated",
        "usage_limit_exceeded",
    }
)


def exception_log_fields(exc: BaseException) -> dict[str, object]:
    """Describes an exception and the ones behind it by type and code location, root cause first.

    Exception text is left out because it can quote a prompt, a file, or a signed URL.
    """
    chain: list[BaseException] = []
    current: BaseException | None = exc
    while current is not None and current not in chain and len(chain) < _MAX_CHAINED_EXCEPTIONS:
        chain.append(current)
        current = current.__cause__ or (
            None if current.__suppress_context__ else current.__context__
        )
    cause = exc.__cause__
    return {
        "exception_type": type(exc).__name__,
        "exception_cause_type": type(cause).__name__ if cause is not None else None,
        "exception_frames": "".join(
            f"{type(item).__name__}\n{''.join(traceback.format_tb(item.__traceback__))}"
            for item in reversed(chain)
        ),
    }


def log_run_outcome(run: AgentRun, *, failure: Mapping[str, object] | None = None) -> None:
    """Records the final status one transition gave a run."""
    started = run.started_at or run.created_at
    failed = run.status == RUN_STATUS_FAILED
    level = logging.INFO
    if failed:
        level = logging.WARNING if run.error_code in _EXPECTED_FAILURE_CODES else logging.ERROR
    logger.log(
        level,
        "Agent run outcome",
        extra={
            "agent_run_id": str(run.id),
            "conversation_id": str(run.conversation_id),
            "parent_run_id": str(run.parent_run_id) if run.parent_run_id else None,
            "workspace_id": str(run.workspace_id),
            "run_status": run.status,
            "reason_code": run.error_code or run.outcome,
            "elapsed_seconds": round((datetime.now(UTC) - started).total_seconds(), 3),
            "deadline_seconds": settings.AGENT_RUN_MAX_DURATION_SECONDS,
            # A sweep, a request, or another run settled this one, so no execution describes it.
            **({"failure_stage": "outside_execution"} if failed else {}),
            **(failure or {}),
        },
    )


def mark_run_settled(exc: BaseException, run_id: UUID) -> None:
    """Marks an exception whose run already has a saved outcome."""
    setattr(exc, _SETTLED_RUN_ATTRIBUTE, run_id)


def log_unsettled_failure(
    logger: logging.Logger, message: str, exc: BaseException, *, run_id: UUID, **fields: object
) -> None:
    """Logs a worker failure, unless settlement already logged the run's outcome."""
    if getattr(exc, _SETTLED_RUN_ATTRIBUTE, None) == run_id:
        return
    logger.error(
        message, extra={"agent_run_id": str(run_id), **fields, **exception_log_fields(exc)}
    )
