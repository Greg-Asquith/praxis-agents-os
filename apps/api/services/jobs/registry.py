# apps/api/services/jobs/registry.py

"""Job handler registry."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from inspect import iscoroutinefunction
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from services.jobs.domain import is_valid_job_kind

if TYPE_CHECKING:
    from models.jobs import Job


JobHandler = Callable[[AsyncSession, "Job"], Awaitable[None]]
# Runs in the transaction that fails the job for good, including after a timeout or lost lease.
FinalFailureHook = Callable[[AsyncSession, "Job"], Awaitable[None]]


@dataclass(frozen=True)
class JobHandlerDefinition:
    kind: str
    function: JobHandler
    timeout: float | None = None
    max_attempts: int | None = None
    on_final_failure: FinalFailureHook | None = None
    prompt: bool = False
    long_running: bool = False


JOB_HANDLERS: dict[str, JobHandlerDefinition] = {}


def job_handler(
    *,
    kind: str,
    timeout: float | None = None,
    max_attempts: int | None = None,
    on_final_failure: FinalFailureHook | None = None,
    prompt: bool = False,
    long_running: bool = False,
) -> Callable[[JobHandler], JobHandler]:
    """Registers an async handler for a job kind.

    If `prompt` is true, the API also runs the kind, as soon as it is due. Set it only when a
    person waits for the result. If false, the job waits for the worker's next pass.

    Set `long_running` on a prompt kind that can run for minutes. The API then keeps one slot
    free of that kind, so it can't hold up shorter work.
    """
    if not is_valid_job_kind(kind):
        raise RuntimeError(f"Invalid job kind: {kind}")
    if kind in JOB_HANDLERS:
        raise RuntimeError(f"Duplicate job handler kind: {kind}")
    if timeout is not None and timeout <= 0:
        raise RuntimeError("Job handler timeout must be greater than zero")
    if max_attempts is not None and max_attempts <= 0:
        raise RuntimeError("Job handler max_attempts must be greater than zero")

    def decorator(function: JobHandler) -> JobHandler:
        if not iscoroutinefunction(function):
            raise RuntimeError(f"Job handler for kind '{kind}' must be async")
        JOB_HANDLERS[kind] = JobHandlerDefinition(
            kind=kind,
            function=function,
            timeout=timeout,
            max_attempts=max_attempts,
            on_final_failure=on_final_failure,
            prompt=prompt,
            long_running=long_running,
        )
        return function

    return decorator


def get_job_handler(kind: str) -> JobHandlerDefinition | None:
    """Return the registered handler definition for a kind, if any."""
    return JOB_HANDLERS.get(kind)


def prompt_job_kinds() -> frozenset[str]:
    """Returns the kinds the API runs as soon as they are due."""
    return frozenset(kind for kind, handler in JOB_HANDLERS.items() if handler.prompt)
