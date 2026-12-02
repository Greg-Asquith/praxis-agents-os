# apps/api/tests/services/agents/runtime/code_mode/test_executor.py

import asyncio
import os
from contextlib import suppress

import pytest

from services.agents.runtime.code_mode.executor import MontyExecutor, ScriptFailedError


def _executor(
    *,
    timeout_seconds: float = 30,
    output_max_chars: int = 20,
) -> MontyExecutor:
    return MontyExecutor(
        pool_size=1,
        timeout_seconds=timeout_seconds,
        checkout_timeout_seconds=30,
        request_timeout_seconds=max(timeout_seconds + 0.5, 1),
        output_max_chars=output_max_chars,
        memory_max_bytes=64 * 1024 * 1024,
        max_recursion_depth=100,
        gc_interval=1_000,
    )


async def test_executor_is_one_shot_and_bounds_print_output() -> None:
    executor = _executor(output_max_chars=5)
    try:
        first = await executor.execute("value = 40\nprint('abcdef')\nvalue + 2", external_lookup={})
        second = await executor.execute(
            "try:\n    value\nexcept NameError:\n    result = False\nresult",
            external_lookup={},
        )
    finally:
        await executor.close()

    assert first.result == 42
    assert first.output == "abcde"
    assert first.output_truncated is True
    assert second.result is False


async def test_failed_script_keeps_its_bounded_prints() -> None:
    executor = _executor(output_max_chars=5)
    try:
        with pytest.raises(ScriptFailedError) as failure:
            await executor.execute("print('abcdef')\n{}['missing']", external_lookup={})
    finally:
        await executor.close()

    assert "KeyError" in str(failure.value)
    assert failure.value.output == "abcde"
    assert failure.value.output_truncated is True


async def test_cancellation_replaces_worker_and_close_stops_pool() -> None:
    executor = _executor()
    script_started = asyncio.Event()

    async def started() -> None:
        script_started.set()

    task = asyncio.create_task(
        executor.execute(
            "await started()\nwhile True:\n    pass", external_lookup={"started": started}
        )
    )
    try:
        await asyncio.wait_for(script_started.wait(), timeout=30)
        [original_pid] = executor._active_worker_pids
        pool = executor._pool
        assert pool is not None
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.2), pool.checkout() as queued_session:
                pytest.fail(f"unexpected checkout while script active: {queued_session.worker_pid}")
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    pool = executor._pool
    assert pool is not None
    async with pool.checkout() as replacement:
        replacement_pid = replacement.worker_pid
        assert await replacement.feed_run("42") == 42

    await executor.close()
    assert replacement_pid is not None
    assert replacement_pid != original_pid
    assert executor._active_worker_pids == set()
    with pytest.raises(ProcessLookupError):
        os.kill(replacement_pid, 0)


async def test_time_limit_drops_the_session_and_the_next_script_runs() -> None:
    executor = _executor(timeout_seconds=0.03)

    async def blocked() -> int:
        await asyncio.Event().wait()
        return 42

    try:
        kept = await executor.execute("value = 1", external_lookup={}, timeout_seconds=30)
        with pytest.raises(ScriptFailedError) as failure:
            await executor.execute(
                "await blocked()", external_lookup={"blocked": blocked}, session=kept.session
            )
        recovered = await executor.execute("42", external_lookup={}, timeout_seconds=30)
    finally:
        await executor.close()

    assert failure.value.session is None
    assert failure.value.session_dropped == "time_limit"
    assert recovered.result == 42


async def test_awaiting_an_earlier_scripts_call_fails_and_drops_the_session() -> None:
    executor = _executor()

    async def tool() -> int:
        return 42

    try:
        unawaited = await executor.execute("pending = tool()\n1", external_lookup={"tool": tool})
        with pytest.raises(ScriptFailedError) as failure:
            await executor.execute(
                "await pending", external_lookup={"tool": tool}, session=unawaited.session
            )
        recovered = await executor.execute("await tool()", external_lookup={"tool": tool})
    finally:
        await executor.close()

    assert "call the tool again" in str(failure.value)
    assert failure.value.session_dropped == "earlier_call"
    assert recovered.result == 42
