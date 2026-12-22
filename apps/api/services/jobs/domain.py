# apps/api/services/jobs/domain.py

"""Domain constants for generic background jobs."""

import re

JOB_STATUS_PENDING = "pending"
JOB_STATUS_RUNNING = "running"
JOB_STATUS_SUCCEEDED = "succeeded"
JOB_STATUS_FAILED = "failed"

IN_FLIGHT_JOB_STATUSES = frozenset({JOB_STATUS_PENDING, JOB_STATUS_RUNNING})
TERMINAL_JOB_STATUSES = frozenset({JOB_STATUS_SUCCEEDED, JOB_STATUS_FAILED})

# For work no one asked for just now, such as a refresh; it runs after jobs a person waits for.
BACKGROUND_JOB_PRIORITY = 200

# Tells a listening API that a prompt job is due; the `jobs` row stays the only record.
JOB_READY_CHANNEL = "job_ready"

JOB_KIND_PATTERN = re.compile(r"^[a-z][a-z0-9_.]*$")


def is_valid_job_kind(kind: str) -> bool:
    """Return whether a job kind follows the dotted namespace rule."""
    return bool(JOB_KIND_PATTERN.fullmatch(kind))


class JobFailedError(Exception):
    """Fails the job now; retrying can't help, so its remaining attempts aren't used."""


class JobDeferredError(Exception):
    """Returns the job to the queue after a delay without spending an attempt."""

    def __init__(self, message: str, *, delay_seconds: float) -> None:
        super().__init__(message)
        self.delay_seconds = delay_seconds
