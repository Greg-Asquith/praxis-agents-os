# apps/api/workers/job_runner.py

"""Generic background job runner process."""

import argparse
import asyncio
import logging
import os
import signal
from collections.abc import Sequence
from contextlib import suppress

from core.database import (
    close_db_connections,
    get_maintenance_async_db_session_factory,
)
from core.logging import setup_logging
from core.settings import settings
from services.agents.models import close_vertex_clients
from services.integrations.discovery.recover_orphaned import recover_orphaned_discoveries
from services.integrations.discovery.rediscover_stale import (
    ensure_integrations_rediscover_job,
)
from services.integrations.discovery.sweep_stale import ensure_integrations_sweep_job
from services.integrations.events import ensure_refresh_webhooks_job
from services.jobs.claim_next_job import claim_next_job
from services.jobs.execute_claimed_job import execute_claimed_job
from services.jobs.log_concurrency_warnings import log_job_concurrency_warnings
from services.jobs.reclaim_stale_jobs import reclaim_stale_jobs
from services.kb.ensure_reconcile_job import ensure_kb_reconcile_job
from services.memories.dream import ensure_dream_schedule_job
from services.memories.ensure_sweep_job import ensure_memory_sweep_job
from services.runtime_catalogs import assemble_runtime_catalogs
from services.security import ensure_application_encryption_keys_loaded
from workers.concurrency import run_worker_batch

setup_logging()
logger = logging.getLogger(__name__)


async def run_once(
    *,
    owner_instance_id: str | None = None,
    batch_size: int | None = None,
    shutdown_event: asyncio.Event | None = None,
) -> int:
    """Reclaim stale work, claim due jobs, and execute one claimed batch."""
    # These modules register handlers, so process entry points assemble before importing them.
    from services.jobs.handlers.sweep_abandoned_agent_runs import (
        ensure_abandoned_agent_run_sweep_job,
    )
    from services.jobs.handlers.sweep_deleted_files import ensure_files_sweep_job
    from services.jobs.handlers.sweep_expired_agent_run_approvals import (
        ensure_agent_run_approval_sweep_job,
    )
    from services.jobs.handlers.sweep_expired_artifact_shares import (
        ensure_artifact_shares_sweep_job,
    )
    from services.jobs.handlers.sweep_expired_audit_events import ensure_audit_event_sweep_job
    from services.jobs.handlers.sweep_expired_datasets import ensure_datasets_sweep_job
    from services.jobs.handlers.sweep_expired_security_events import (
        ensure_security_event_sweep_job,
    )
    from services.jobs.handlers.sweep_finished_artifact_runs import (
        ensure_artifact_runs_sweep_job,
    )
    from services.jobs.handlers.sweep_open_media_generations import (
        ensure_open_media_generations_sweep_job,
    )
    from services.jobs.handlers.sweep_orphaned_live_data import ensure_live_data_sweep_job
    from services.jobs.handlers.sweep_platform_artifacts import ensure_platform_artifacts_sweep_job
    from services.jobs.handlers.sweep_platform_files import ensure_platform_files_sweep_jobs
    from services.jobs.handlers.sweep_rate_limit_attempts import ensure_rate_limit_sweep_job
    from services.jobs.handlers.sweep_terminal_jobs import ensure_sweep_job

    owner_id = owner_instance_id or _owner_instance_id()
    session_factory = get_maintenance_async_db_session_factory()

    async with session_factory() as db:
        reclaimed_count = await reclaim_stale_jobs(db)
        if reclaimed_count:
            logger.info("Reclaimed stale generic jobs", extra={"count": reclaimed_count})
        recovered_count = await recover_orphaned_discoveries(db)
        if recovered_count:
            logger.warning(
                "Recovered integration discoveries without in-flight jobs",
                extra={"count": recovered_count},
            )
        await ensure_sweep_job(db)
        await ensure_files_sweep_job(db)
        await ensure_platform_files_sweep_jobs(db)
        await ensure_platform_artifacts_sweep_job(db)
        await ensure_artifact_shares_sweep_job(db)
        await ensure_live_data_sweep_job(db)
        await ensure_artifact_runs_sweep_job(db)
        await ensure_agent_run_approval_sweep_job(db)
        await ensure_abandoned_agent_run_sweep_job(db)
        await ensure_open_media_generations_sweep_job(db)
        await ensure_audit_event_sweep_job(db)
        await ensure_datasets_sweep_job(db)
        await ensure_security_event_sweep_job(db)
        await ensure_rate_limit_sweep_job(db)
        await ensure_integrations_sweep_job(db)
        await ensure_memory_sweep_job(db)
        await ensure_dream_schedule_job(db)
        await ensure_integrations_rediscover_job(db)
        await ensure_refresh_webhooks_job(db)
        await ensure_kb_reconcile_job(db)
        await log_job_concurrency_warnings(db)
        await db.commit()

    async def claim_and_execute_one() -> bool:
        claimed = await claim_next_job(owner_instance_id=owner_id)
        if claimed is None:
            return False
        await execute_claimed_job(claimed.job_id, lease_token=claimed.lease_token)
        return True

    return await run_worker_batch(
        max_items=batch_size or settings.JOBS_WORKER_BATCH_SIZE,
        run_one=claim_and_execute_one,
        shutdown_event=shutdown_event,
    )


async def run_forever(
    *,
    shutdown_event: asyncio.Event,
    owner_instance_id: str | None = None,
) -> None:
    """Poll for generic jobs until shutdown is requested."""
    owner_id = owner_instance_id or _owner_instance_id()
    while not shutdown_event.is_set():
        try:
            claimed_count = await _run_once_until_shutdown(
                shutdown_event=shutdown_event,
                owner_instance_id=owner_id,
            )
            if claimed_count:
                logger.info("Executed generic job batch", extra={"count": claimed_count})
        except Exception:
            logger.exception("Generic job runner polling pass failed")

        if shutdown_event.is_set():
            break

        with suppress(TimeoutError):
            await asyncio.wait_for(
                shutdown_event.wait(),
                timeout=settings.JOBS_WORKER_POLL_SECONDS,
            )


async def run_drain(
    *,
    shutdown_event: asyncio.Event,
    owner_instance_id: str | None = None,
) -> int:
    """Run generic-job passes without polling delays until no work remains."""
    owner_id = owner_instance_id or _owner_instance_id()
    total_claimed = 0
    while not shutdown_event.is_set():
        claimed_count = await run_once(
            owner_instance_id=owner_id,
            batch_size=settings.WORKER_MAX_CONCURRENT_RUNS,
            shutdown_event=shutdown_event,
        )
        total_claimed += claimed_count
        if shutdown_event.is_set():
            return total_claimed
        if claimed_count == 0:
            return total_claimed
        logger.info("Executed generic job batch", extra={"count": claimed_count})

    return total_claimed


async def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for the generic job runner."""
    assemble_runtime_catalogs()
    parser = argparse.ArgumentParser(description="Run generic Praxis background jobs.")
    parser.add_argument("--once", action="store_true", help="Run one polling pass and exit.")
    args = parser.parse_args(argv)

    shutdown_event = asyncio.Event()
    _install_signal_handlers(shutdown_event)

    try:
        session_factory = get_maintenance_async_db_session_factory()
        async with session_factory() as db:
            await ensure_application_encryption_keys_loaded(db)
        if args.once:
            await run_once()
            return 0

        await run_forever(shutdown_event=shutdown_event)
        return 0
    finally:
        try:
            await close_vertex_clients()
        finally:
            await close_db_connections()


async def _run_once_until_shutdown(
    *,
    shutdown_event: asyncio.Event,
    owner_instance_id: str,
    batch_size: int | None = None,
) -> int | None:
    pass_coro = (
        run_once(
            owner_instance_id=owner_instance_id,
            shutdown_event=shutdown_event,
        )
        if batch_size is None
        else run_once(
            owner_instance_id=owner_instance_id,
            batch_size=batch_size,
            shutdown_event=shutdown_event,
        )
    )
    polling_task = asyncio.create_task(
        pass_coro,
        name="generic-job-runner-pass",
    )
    shutdown_task = asyncio.create_task(
        shutdown_event.wait(),
        name="generic-job-runner-shutdown-wait",
    )
    try:
        done, _pending = await asyncio.wait(
            {polling_task, shutdown_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        if polling_task in done:
            return polling_task.result()

        timeout_seconds = settings.JOBS_WORKER_SHUTDOWN_SECONDS
        logger.info(
            "Shutdown requested; waiting for generic job runner pass",
            extra={"timeout_seconds": timeout_seconds},
        )
        try:
            return await asyncio.wait_for(polling_task, timeout=timeout_seconds)
        except TimeoutError:
            logger.warning(
                "Generic job runner pass exceeded shutdown timeout; cancelling",
                extra={"timeout_seconds": timeout_seconds},
            )
            polling_task.cancel()
            with suppress(asyncio.CancelledError):
                await polling_task
            return None
    finally:
        shutdown_task.cancel()
        with suppress(asyncio.CancelledError):
            await shutdown_task


def _install_signal_handlers(shutdown_event: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(signum, shutdown_event.set)


def _owner_instance_id() -> str:
    return f"{os.uname().nodename}:{os.getpid()}"


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
