# apps/api/services/jobs/execute_claimed_job.py

"""Run one claimed background job under its lease and tenant context."""

import asyncio
import logging
from contextlib import suppress
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select

from core.database import (
    get_async_db_session_factory,
    get_maintenance_async_db_session_factory,
    set_session_tenant_context,
)
from core.settings import settings
from models.jobs import Job
from services.jobs.domain import JOB_STATUS_RUNNING, JobDeferredError, JobFailedError
from services.jobs.finalize_job import defer_job, finalize_job_failure, finalize_job_success
from services.jobs.heartbeat_job_lease import heartbeat_job_lease
from services.jobs.registry import get_job_handler

logger = logging.getLogger(__name__)


async def execute_claimed_job(job_id: UUID, *, lease_token: UUID) -> None:
    """Executes one claimed job after the caller reserves capacity for it.

    A caller that cancels this keeps the job leased; `defer_claimed_job` returns it to the queue.
    """
    maintenance_session_factory = get_maintenance_async_db_session_factory()
    async with maintenance_session_factory() as maintenance_db:
        claimed_job = await maintenance_db.scalar(
            select(Job).where(
                Job.id == job_id,
                Job.status == JOB_STATUS_RUNNING,
                Job.lease_token == lease_token,
                Job.lock_expires_at.is_not(None),
                Job.lock_expires_at > datetime.now(UTC),
            )
        )
        if claimed_job is None:
            logger.warning(
                "Claimed job is no longer executable by this process",
                extra={"job_id": str(job_id), "lease_token": str(lease_token)},
            )
            return
        workspace_id = claimed_job.workspace_id
        user_id = claimed_job.concurrency_user_id
        lease_expires_at = claimed_job.lock_expires_at
        # Finishing a job clears its lock, so the log keeps who ran it and how long it waited.
        claim_log = {
            "claimed_by": claimed_job.locked_by,
            "queued_seconds": round(
                (claimed_job.locked_at - claimed_job.run_after).total_seconds(), 3
            ),
        }

    heartbeat_stop = asyncio.Event()
    lease_lost = asyncio.Event()
    heartbeat_task: asyncio.Task | None = None
    handler_task: asyncio.Task | None = None
    try:
        is_system_job = workspace_id is None and user_id is None
        session_factory = (
            get_maintenance_async_db_session_factory()
            if is_system_job
            else get_async_db_session_factory()
        )
        async with session_factory() as db:
            if not is_system_job:
                await set_session_tenant_context(
                    db,
                    workspace_id=workspace_id,
                    user_id=user_id,
                )
            now_utc = datetime.now(UTC)
            job = await db.scalar(
                select(Job).where(
                    Job.id == job_id,
                    Job.status == JOB_STATUS_RUNNING,
                    Job.lease_token == lease_token,
                    Job.lock_expires_at.is_not(None),
                    Job.lock_expires_at > now_utc,
                )
            )
            if job is None:
                await db.rollback()
                logger.warning(
                    "Claimed job is no longer executable by this process",
                    extra={"job_id": str(job_id), "lease_token": str(lease_token)},
                )
                return

            definition = get_job_handler(job.kind)
            if definition is None:
                heartbeat_stop.set()
                finalized = await finalize_job_failure(
                    db,
                    job,
                    lease_token=lease_token,
                    code="unknown_kind",
                    message=f"No handler is registered for job kind '{job.kind}'",
                    force_terminal=True,
                )
                if finalized is None:
                    await db.rollback()
                    _log_stale_job_result(job_id, lease_token=lease_token)
                    return
                await db.commit()
                logger.error(
                    "Generic job failed because its handler is not registered",
                    extra={"job_id": str(job.id), "kind": job.kind},
                )
                return

            try:
                timeout_seconds = definition.timeout or settings.JOBS_HANDLER_TIMEOUT_SECONDS
                handler_task = asyncio.create_task(
                    definition.function(db, job),
                    name=f"generic-job-handler:{job_id}",
                )
                heartbeat_task = asyncio.create_task(
                    heartbeat_job_lease(
                        job_id=job_id,
                        lease_token=lease_token,
                        lease_expires_at=lease_expires_at,
                        stop=heartbeat_stop,
                        lease_lost=lease_lost,
                        cancel_target=handler_task,
                    ),
                    name=f"generic-job-heartbeat:{job_id}",
                )
                await asyncio.wait_for(handler_task, timeout=timeout_seconds)
                heartbeat_stop.set()
                finalized = await finalize_job_success(
                    db,
                    job,
                    lease_token=lease_token,
                )
                if not finalized:
                    await db.rollback()
                    _log_stale_job_result(job_id, lease_token=lease_token)
                    return
                await db.commit()
                logger.info(
                    "Generic job completed",
                    extra={"job_id": str(job.id), "kind": job.kind, **claim_log},
                )
            except asyncio.CancelledError:
                heartbeat_stop.set()
                await db.rollback()
                current_task = asyncio.current_task()
                if not lease_lost.is_set() or (
                    current_task is not None and current_task.cancelling() > 0
                ):
                    raise
                _log_stale_job_result(job_id, lease_token=lease_token)
                return
            except TimeoutError:
                heartbeat_stop.set()
                await db.rollback()
                await _record_job_failure(
                    job_id,
                    lease_token=lease_token,
                    code="handler_timeout",
                    message=f"Job handler exceeded timeout for kind '{definition.kind}'",
                )
            except JobDeferredError as exc:
                heartbeat_stop.set()
                await db.rollback()
                await defer_claimed_job(job_id, lease_token=lease_token, deferral=exc)
            except JobFailedError as exc:
                heartbeat_stop.set()
                await db.rollback()
                logger.warning(
                    "Generic job failed without retry",
                    extra={"job_id": str(job_id), "kind": definition.kind, "reason": str(exc)},
                )
                await _record_job_failure(
                    job_id,
                    lease_token=lease_token,
                    code=exc.__class__.__name__,
                    message=str(exc) or exc.__class__.__name__,
                    terminal=True,
                )
            except Exception as exc:
                heartbeat_stop.set()
                await db.rollback()
                logger.exception(
                    "Generic job handler failed",
                    extra={"job_id": str(job_id), "kind": definition.kind},
                )
                await _record_job_failure(
                    job_id,
                    lease_token=lease_token,
                    code=exc.__class__.__name__,
                    message=str(exc) or exc.__class__.__name__,
                )
    finally:
        heartbeat_stop.set()
        if heartbeat_task is not None:
            heartbeat_task.cancel()
            with suppress(asyncio.CancelledError):
                await heartbeat_task
        if handler_task is not None and not handler_task.done():
            handler_task.cancel()
            with suppress(asyncio.CancelledError):
                await handler_task


async def _record_job_failure(
    job_id: UUID,
    *,
    lease_token: UUID,
    code: str,
    message: str,
    terminal: bool = False,
) -> None:
    session_factory = get_maintenance_async_db_session_factory()
    async with session_factory() as db:
        try:
            job = await db.scalar(
                select(Job)
                .where(
                    Job.id == job_id,
                    Job.status == JOB_STATUS_RUNNING,
                    Job.lease_token == lease_token,
                )
                .with_for_update()
            )
            if job is None:
                await db.rollback()
                logger.warning(
                    "Skipped recording failure for job no longer owned by this process",
                    extra={"job_id": str(job_id), "lease_token": str(lease_token)},
                )
                return
            finalized = await finalize_job_failure(
                db,
                job,
                lease_token=lease_token,
                code=code,
                message=message,
                force_terminal=terminal,
            )
            if finalized is None:
                await db.rollback()
                _log_stale_job_result(job_id, lease_token=lease_token)
                return
            await db.commit()
            logger.warning(
                "Generic job attempt failed",
                extra={
                    "job_id": str(job.id),
                    "kind": job.kind,
                    "status": job.status,
                    "terminal": finalized,
                },
            )
        except Exception:
            await db.rollback()
            logger.exception("Failed to record generic job failure", extra={"job_id": str(job_id)})


async def defer_claimed_job(job_id: UUID, *, lease_token: UUID, deferral: JobDeferredError) -> None:
    """Returns a claimed job to the queue with its attempt given back, if the lease still holds."""
    session_factory = get_maintenance_async_db_session_factory()
    async with session_factory() as db:
        job = await db.scalar(
            select(Job)
            .where(
                Job.id == job_id,
                Job.status == JOB_STATUS_RUNNING,
                Job.lease_token == lease_token,
            )
            .with_for_update()
        )
        deferred = job is not None and await defer_job(
            db,
            job,
            lease_token=lease_token,
            delay_seconds=deferral.delay_seconds,
            message=str(deferral),
        )
        if not deferred:
            await db.rollback()
            _log_stale_job_result(job_id, lease_token=lease_token)
            return
        await db.commit()
        logger.info(
            "Generic job deferred",
            extra={"job_id": str(job_id), "delay_seconds": deferral.delay_seconds},
        )


def _log_stale_job_result(job_id: UUID, *, lease_token: UUID) -> None:
    logger.warning(
        "Dropped generic job result because this process no longer owns the lease",
        extra={"job_id": str(job_id), "lease_token": str(lease_token)},
    )
