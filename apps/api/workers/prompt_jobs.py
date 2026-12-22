# apps/api/workers/prompt_jobs.py

"""Runs the jobs a person waits for inside the API process."""

import asyncio
import logging
import os
from contextlib import suppress
from uuid import UUID

from core.settings import settings
from services.jobs.claim_next_job import claim_next_job
from services.jobs.domain import JobDeferredError
from services.jobs.execute_claimed_job import defer_claimed_job, execute_claimed_job
from services.jobs.registry import prompt_job_kinds

logger = logging.getLogger(__name__)

# Finds work no notification announced: a lost one, a retry, a deferral, or a later start.
_POLL_SECONDS = 15.0
# Cloud Run stops an instance 10 seconds after it asks, so both waits must fit inside that.
_CLAIM_STOP_SECONDS = 2.0
_JOB_STOP_SECONDS = 5.0


class PromptJobLane:
    """Claims prompt jobs from the shared queue and runs a few at once.

    The scheduled worker claims the same rows, so it takes over when no API instance is up.
    """

    def __init__(self) -> None:
        self._owner_instance_id = f"api:{os.uname().nodename}:{os.getpid()}"
        self._wake = asyncio.Event()
        self._stopping = False
        self._loop_task: asyncio.Task[None] | None = None
        self._running: dict[asyncio.Task[None], tuple[UUID, UUID]] = {}

    def start(self) -> None:
        """Starts looking for work, unless `JOBS_API_CONCURRENCY` is 0."""
        if settings.JOBS_API_CONCURRENCY == 0 or self._loop_task is not None:
            return
        self._loop_task = asyncio.create_task(self._run(), name="prompt-job-lane")

    async def on_job_ready(self, _payload: str) -> None:
        """Called when a transaction that queued a prompt job commits."""
        self._wake.set()

    async def stop(self) -> None:
        """Stops claiming, then cancels running jobs and returns each to the queue."""
        if self._loop_task is None:
            return
        self._stopping = True
        self._wake.set()
        # A claim in progress finishes first, so its job is returned rather than left leased.
        _, unfinished = await asyncio.wait({self._loop_task}, timeout=_CLAIM_STOP_SECONDS)
        for task in unfinished:
            task.cancel()
        await asyncio.gather(
            *(self._return_to_queue(task, *claim) for task, claim in self._running.items())
        )

    async def _run(self) -> None:
        while not self._stopping:
            self._wake.clear()
            try:
                await self._fill()
            except Exception:
                logger.exception("Prompt job claim failed")
            with suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=_POLL_SECONDS)

    async def _fill(self) -> None:
        while not self._stopping and len(self._running) < settings.JOBS_API_CONCURRENCY:
            claim = await claim_next_job(
                owner_instance_id=self._owner_instance_id, kinds=prompt_job_kinds()
            )
            if claim is None:
                return
            job_id, lease_token = claim
            task = asyncio.create_task(
                execute_claimed_job(job_id, lease_token=lease_token), name=f"prompt-job:{job_id}"
            )
            self._running[task] = claim
            task.add_done_callback(self._finish)

    def _finish(self, task: asyncio.Task[None]) -> None:
        job_id, _lease_token = self._running.pop(task)
        self._wake.set()
        if not task.cancelled() and (exc := task.exception()) is not None:
            logger.error("Prompt job execution failed", exc_info=exc, extra={"job_id": str(job_id)})

    async def _return_to_queue(
        self, task: asyncio.Task[None], job_id: UUID, lease_token: UUID
    ) -> None:
        task.cancel()
        _, unfinished = await asyncio.wait({task}, timeout=_JOB_STOP_SECONDS)
        if unfinished:
            # Still running, so another process must not start it before the lease expires.
            logger.error("Prompt job didn't stop in time", extra={"job_id": str(job_id)})
            return
        if not task.cancelled():
            return
        try:
            await defer_claimed_job(
                job_id,
                lease_token=lease_token,
                deferral=JobDeferredError(
                    "The API stopped before the job finished", delay_seconds=0
                ),
            )
        except Exception:
            logger.exception("Failed to return a job to the queue", extra={"job_id": str(job_id)})
