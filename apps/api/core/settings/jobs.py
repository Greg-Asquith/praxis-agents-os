# apps/api/core/settings/jobs.py

"""Generic background job worker settings."""

import logging

from pydantic import Field, model_validator

logger = logging.getLogger(__name__)


class JobsSettingsMixin:
    JOBS_API_CONCURRENCY: int = Field(
        default=2,
        ge=0,
        description=(
            "Maximum jobs a person waits for that one API process runs at once; "
            "0 leaves them all to the worker"
        ),
    )
    JOBS_WORKER_POLL_SECONDS: float = Field(
        default=5.0,
        gt=0,
        description="Seconds between generic job worker polling passes.",
    )
    JOBS_WORKER_BATCH_SIZE: int = Field(
        default=10,
        gt=0,
        description="Maximum jobs claimed by one worker polling pass.",
    )
    JOBS_WORKER_SHUTDOWN_SECONDS: float = Field(
        default=30.0,
        gt=0,
        description="Seconds to wait for generic job worker shutdown.",
    )
    JOBS_LOCK_TTL_SECONDS: int = Field(
        default=300,
        gt=0,
        description="Seconds before a running job lease can be reclaimed.",
    )
    JOBS_HANDLER_TIMEOUT_SECONDS: float = Field(
        default=600.0,
        gt=0,
        description="Default maximum seconds a job handler may run.",
    )
    JOBS_DEFAULT_MAX_ATTEMPTS: int = Field(
        default=5,
        gt=0,
        description="Default maximum execution attempts before a job fails terminally.",
    )
    JOBS_RETRY_BACKOFF_BASE_SECONDS: int = Field(
        default=30,
        gt=0,
        description="Base seconds for exponential retry backoff.",
    )
    JOBS_RETRY_BACKOFF_CAP_SECONDS: int = Field(
        default=3600,
        gt=0,
        description="Maximum seconds for retry backoff.",
    )
    JOBS_TERMINAL_RETENTION_DAYS: int = Field(
        default=30,
        gt=0,
        description="Days to retain terminal job rows before hard deletion.",
    )
    JOBS_SWEEP_INTERVAL_SECONDS: int = Field(
        default=3600,
        gt=0,
        description="Seconds between terminal job retention sweeps.",
    )
    JOBS_WORKSPACE_CONCURRENCY_LIMIT: int = Field(
        default=4,
        gt=0,
        description="Maximum running jobs per workspace or user-owned concurrency bucket.",
    )

    @model_validator(mode="after")
    def validate_api_job_limit_preserves_pool_headroom(self):
        """Rejects API job concurrency that can block lease heartbeats behind handlers."""
        maintenance_capacity = self.DB_MAINTENANCE_POOL_SIZE + self.DB_MAINTENANCE_POOL_MAX_OVERFLOW
        if maintenance_capacity - 1 < self.JOBS_API_CONCURRENCY:
            raise ValueError(
                "JOBS_API_CONCURRENCY must not exceed the maintenance database pool capacity "
                "minus one; this preserves a connection for lease heartbeats"
            )
        return self

    @model_validator(mode="after")
    def warn_when_api_job_limit_exceeds_pool_headroom(self):
        """Warns when API jobs and agent turns together leave requests too few connections."""
        runtime_limit = (
            self.DB_POOL_SIZE + self.DB_POOL_MAX_OVERFLOW - self.AGENT_RUN_MAX_CONCURRENT_TURNS - 2
        )
        if max(runtime_limit, 0) < self.JOBS_API_CONCURRENCY:
            logger.warning(
                "JOBS_API_CONCURRENCY exceeds DB_POOL_SIZE + DB_POOL_MAX_OVERFLOW - "
                "AGENT_RUN_MAX_CONCURRENT_TURNS - 2; API jobs may exhaust runtime database headroom",
                extra={
                    "jobs_api_concurrency": self.JOBS_API_CONCURRENCY,
                    "runtime_pool_headroom_limit": runtime_limit,
                },
            )
        return self
