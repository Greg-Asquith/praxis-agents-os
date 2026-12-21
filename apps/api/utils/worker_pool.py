# apps/api/utils/worker_pool.py

"""Process-local pool of isolated worker processes.

Each worker is a separate Python process started with a minimal environment,
so it holds no database URL, storage credentials, or application secrets. A
call that times out, is cancelled, or kills its worker discards that process,
so the next call gets a fresh one.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, ClassVar

from core.exceptions.general import AppValidationError
from utils.worker_frames import FRAME_PREFIX, MEMORY_EXIT_CODE

_API_ROOT = Path(__file__).resolve().parents[1]
# Plugins such as Logfire's look up the home directory, which a container user may not have.
_WORKER_ENV = {
    "LC_ALL": "C.UTF-8",
    "OPENPYXL_DEFUSEDXML": "True",
    "PYDANTIC_DISABLE_PLUGINS": "__all__",
}
_MAX_RESULT_HEADER_BYTES = 16 * 1024 * 1024
_EXIT_STATUS_WAIT_SECONDS = 1.0
_SEND_CHUNK_BYTES = 1024 * 1024


class WorkerPool:
    """Own the worker processes of one kind for one application process.

    A subclass names the module its workers run, the word its messages use for
    the work, and the errors callers catch.
    """

    module: ClassVar[str]
    subject: ClassVar[str]
    limit_message: ClassVar[str]
    error: ClassVar[type[AppValidationError]]
    limit_error: ClassVar[type[AppValidationError]]
    timeout_error: ClassVar[type[AppValidationError]]
    busy_error: ClassVar[type[AppValidationError]]

    def __init__(
        self,
        *,
        workers: int,
        timeout_seconds: float,
        max_result_bytes: int,
        config: dict[str, Any],
    ) -> None:
        self._timeout_seconds = timeout_seconds
        self._max_result_bytes = max_result_bytes
        self._config = json.dumps(config)
        self._slots = asyncio.Semaphore(workers)
        self._idle: list[asyncio.subprocess.Process] = []
        self._live: set[asyncio.subprocess.Process] = set()
        self._closed = False

    async def call(self, header: dict[str, Any], *payload: bytes) -> tuple[dict[str, Any], bytes]:
        """Runs one request in a worker and returns its response header and bytes.

        The worker receives the `payload` parts as one run of bytes. Pass them
        separately, because joining a large payload first would copy it.
        """
        await self._admit()
        try:
            return await self._call(header, payload)
        finally:
            self._slots.release()

    async def _admit(self) -> None:
        # Waiting for a free worker has its own timeout, so processing still gets the full limit.
        try:
            async with asyncio.timeout(self._timeout_seconds):
                await self._slots.acquire()
        except TimeoutError:
            raise self.busy_error(
                f"{self.subject.capitalize()} processing is busy. Try again shortly."
            ) from None

    async def _call(
        self, header: dict[str, Any], payload: tuple[bytes, ...]
    ) -> tuple[dict[str, Any], bytes]:
        worker: asyncio.subprocess.Process | None = None
        try:
            async with asyncio.timeout(self._timeout_seconds):
                worker = await self._checkout()
                response = await self._exchange(worker, header, payload)
        except TimeoutError:
            if worker is not None:
                self._discard(worker)
            raise self.timeout_error(self.limit_message) from None
        except (asyncio.IncompleteReadError, ConnectionError):
            if worker is None:
                raise
            raise await self._stopped_error(worker) from None
        except BaseException:
            if worker is not None:
                self._discard(worker)
            raise
        if self._closed:
            self._discard(worker)
        else:
            self._idle.append(worker)
        return response

    async def _exchange(
        self,
        worker: asyncio.subprocess.Process,
        header: dict[str, Any],
        payload: tuple[bytes, ...],
    ) -> tuple[dict[str, Any], bytes]:
        stdin, stdout = worker.stdin, worker.stdout
        if stdin is None or stdout is None:
            raise self.error(f"The {self.subject} worker has no open pipes.")
        encoded = json.dumps(header).encode()
        stdin.write(FRAME_PREFIX.pack(len(encoded), sum(map(len, payload))) + encoded)
        await stdin.drain()
        for part in payload:
            # The pipe copies what it can't send at once, so a large part goes in pieces.
            view = memoryview(part)
            for start in range(0, len(view), _SEND_CHUNK_BYTES):
                stdin.write(view[start : start + _SEND_CHUNK_BYTES])
                await stdin.drain()
        header_size, payload_size = FRAME_PREFIX.unpack(await stdout.readexactly(FRAME_PREFIX.size))
        if header_size > _MAX_RESULT_HEADER_BYTES or payload_size > self._max_result_bytes:
            raise self.error(f"The {self.subject} result was larger than allowed.")
        response = json.loads(await stdout.readexactly(header_size))
        return response, await stdout.readexactly(payload_size)

    async def _checkout(self) -> asyncio.subprocess.Process:
        if self._closed:
            raise self._shutting_down()
        if self._idle:
            return self._idle.pop()
        worker = await asyncio.create_subprocess_exec(
            sys.executable,
            "-E",
            "-s",
            "-B",
            "-m",
            self.module,
            self._config,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            cwd=_API_ROOT,
            env=_WORKER_ENV,
        )
        if self._closed:
            # close() ran while this process was starting, so it never saw it.
            await _stop(worker)
            raise self._shutting_down()
        self._live.add(worker)
        return worker

    async def _stopped_error(self, worker: asyncio.subprocess.Process) -> AppValidationError:
        # The pipe closes just before the exit status arrives, so wait briefly for it.
        try:
            async with asyncio.timeout(_EXIT_STATUS_WAIT_SECONDS):
                returncode = await worker.wait()
        except TimeoutError:
            returncode = None
        finally:
            self._discard(worker)
        # A signal is the CPU limit or a kill; MEMORY_EXIT_CODE is a failed allocation.
        if returncode is None or returncode < 0 or returncode == MEMORY_EXIT_CODE:
            return self.limit_error(self.limit_message)
        return self.error(f"The {self.subject} worker stopped unexpectedly.")

    def _shutting_down(self) -> AppValidationError:
        return self.error(f"{self.subject.capitalize()} processing is shutting down.")

    def _discard(self, worker: asyncio.subprocess.Process) -> None:
        if worker.returncode is None:
            worker.kill()
        self._live.discard(worker)

    async def close(self) -> None:
        """Stops every worker process, including any mid-call."""
        self._closed = True
        workers = list(self._live)
        self._idle.clear()
        self._live.clear()
        for worker in workers:
            await _stop(worker)


async def _stop(worker: asyncio.subprocess.Process) -> None:
    if worker.returncode is None:
        worker.kill()
    await worker.wait()
