# apps/api/services/media/runway.py

"""A small REST client for Runway's task API: submit, poll, cancel, upload, and download.

Every generation is a task. ``submit`` sends the one paid request and returns the task
ID; ``wait`` polls it, cancelling a task that outlives the caller's deadline. Outputs are
signed links that expire within two days, so callers copy them at once with ``download``,
which reads only from Runway's documented output host and stops at a byte cap.
"""

import asyncio
import base64
import contextlib
import math
import time
from dataclasses import dataclass
from decimal import Decimal
from types import TracebackType
from typing import Any, Self
from urllib.parse import urlsplit

import httpx2

from core.settings import settings

RUNWAY_API_URL = "https://api.dev.runwayml.com"
# Pinned because response shapes follow it; Runway refused every other value on 2026-11-30.
RUNWAY_API_VERSION = "2024-11-06"
# The output host Runway's docs name (https://docs.dev.runwayml.com/assets/outputs/).
RUNWAY_OUTPUT_HOSTS = frozenset({"dnznrvs05pmza.cloudfront.net"})
RUNWAY_USD_PER_CREDIT = Decimal("0.01")
# Runway's cap on an encoded data URI; larger inputs go through an ephemeral upload.
DATA_URI_MAX_CHARS = 5 * 1024 * 1024
UPLOAD_MAX_BYTES = 200 * 1024 * 1024
# Runway asks clients to poll no more than every 5 seconds.
POLL_SECONDS = 5.0
# Reads are free, so a wait rides out this many failed polls in a row before giving up.
_MAX_POLL_FAILURES = 5
_REQUEST_TIMEOUT = httpx2.Timeout(30.0, connect=10.0)
_UPLOAD_TIMEOUT = httpx2.Timeout(300.0, connect=10.0)
_DONE = frozenset({"SUCCEEDED", "FAILED", "CANCELLED"})
_ERROR_DETAIL_CHARS = 300
_UPLOAD_EXTENSIONS = {"image/jpeg": "jpg", "video/quicktime": "mov"}


_UNREACHABLE = "Runway couldn't be reached. Try again."
MAY_HAVE_BEEN_SENT = (
    "Runway didn't answer, so the request may have been accepted and may be charged. Tell "
    "the person, and don't send it again until an admin has checked the Runway account."
)
INSUFFICIENT_CREDITS = (
    "Runway refused this request because this deployment's Runway account doesn't have "
    "enough credits, so nothing was made or charged. Runway sets aside credits for the "
    "largest result a request could make before it starts, often more than the estimate, so "
    "this can happen with credit left. Tell the person an admin needs to add credits to the "
    "Runway account, then try again. Don't retry before that, and choose another model "
    "only if the person agrees."
)


class RunwayError(Exception):
    """A Runway failure with a message safe to show an agent.

    ``refused`` marks a moderation refusal, which a revised prompt can fix.
    """

    def __init__(self, message: str, *, refused: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.refused = refused


class RunwayLostContactError(RunwayError):
    """Polling gave up while the task may still be running, and charged."""

    def __init__(self) -> None:
        super().__init__(
            "Runway stopped answering while the request was running, so it may still finish "
            "and be charged. Don't send it again."
        )


class RunwayOutputTooLargeError(RunwayError):
    """An output larger than the caller's cap; downloading it again won't help."""

    def __init__(self) -> None:
        super().__init__("Runway's output is larger than Files accepts.")


@dataclass(frozen=True)
class RunwayTask:
    id: str
    status: str
    output: tuple[str, ...] = ()
    failure_code: str | None = None
    credits: Decimal | None = None

    @property
    def done(self) -> bool:
        return self.status in _DONE

    @property
    def cost_usd(self) -> Decimal | None:
        """Return what Runway charged, once it reports the task's cost."""
        return None if self.credits is None else self.credits * RUNWAY_USD_PER_CREDIT


@dataclass(frozen=True)
class RunwayDownload:
    content: bytes
    media_type: str | None


class RunwayClient:
    """One Runway session; use as an async context manager."""

    def __init__(self, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        key = settings.RUNWAY_API_KEY
        if key is None:
            raise RunwayError("Runway isn't set up on this deployment.")
        self._http = httpx2.AsyncClient(
            transport=transport,
            timeout=_REQUEST_TIMEOUT,
            trust_env=False,
            follow_redirects=False,
        )
        self._headers = {
            "Authorization": f"Bearer {key.get_secret_value()}",
            "X-Runway-Version": RUNWAY_API_VERSION,
        }

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._http.aclose()

    async def submit(self, path: str, body: dict[str, Any]) -> str:
        """Send one paid task request and return its task ID. Never retried."""
        payload = await self._request("POST", path, paid=True, json=body)
        task_id = payload.get("id")
        if not isinstance(task_id, str) or not task_id:
            raise RunwayError("Runway accepted the request but returned no task.")
        return task_id

    async def get_task(self, task_id: str) -> RunwayTask:
        return _task(await self._request("GET", f"/v1/tasks/{task_id}"))

    async def cancel(self, task_id: str) -> None:
        """Cancel a running task; Runway refunds what it hasn't started."""
        with contextlib.suppress(RunwayError):
            await self._request("DELETE", f"/v1/tasks/{task_id}")

    async def wait(self, task_id: str, *, timeout_seconds: float) -> RunwayTask:
        """Poll until the task finishes; cancel it and raise when the deadline passes.

        Raises ``RunwayLostContactError``, leaving the task running, when polls keep failing.
        """
        deadline = time.monotonic() + timeout_seconds
        failures = 0
        while True:
            try:
                task = await self.get_task(task_id)
            except RunwayError as exc:
                failures += 1
                if failures >= _MAX_POLL_FAILURES:
                    raise RunwayLostContactError() from exc
            else:
                failures = 0
                if task.done:
                    return task
            if time.monotonic() + POLL_SECONDS > deadline:
                await self.cancel(task_id)
                raise RunwayError(
                    "Runway didn't finish in time, so the request was cancelled. Try again."
                )
            await asyncio.sleep(POLL_SECONDS)

    async def input_uri(self, content: bytes, media_type: str) -> str:
        """Return a URI Runway reads an input from: inline when small, else an upload."""
        encoded = f"data:{media_type};base64,{base64.b64encode(content).decode('ascii')}"
        if len(encoded) <= DATA_URI_MAX_CHARS:
            return encoded
        return await self._upload(content, media_type)

    async def download(self, url: str, *, max_bytes: int) -> RunwayDownload:
        """Copy one output from Runway's output host, refusing anything over ``max_bytes``."""
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in RUNWAY_OUTPUT_HOSTS:
            raise RunwayError("Runway returned its output from an unexpected address.")
        try:
            async with self._http.stream("GET", url, timeout=_UPLOAD_TIMEOUT) as response:
                if response.status_code != 200:
                    raise RunwayError("Runway's output couldn't be downloaded. Try again.")
                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > max_bytes:
                    raise RunwayOutputTooLargeError()
                chunks: list[bytes] = []
                received = 0
                async for chunk in response.aiter_bytes():
                    received += len(chunk)
                    if received > max_bytes:
                        raise RunwayOutputTooLargeError()
                    chunks.append(chunk)
                media_type = response.headers.get("content-type")
        except httpx2.TransportError as exc:
            raise RunwayError("Runway's output couldn't be downloaded. Try again.") from exc
        return RunwayDownload(b"".join(chunks), media_type)

    async def _upload(self, content: bytes, media_type: str) -> str:
        if len(content) > UPLOAD_MAX_BYTES:
            raise RunwayError("The file is larger than Runway accepts (200 MB).")
        # A generic name, so nothing about the workspace or File reaches Runway.
        extension = _UPLOAD_EXTENSIONS.get(media_type, media_type.split("/", 1)[-1])
        slot = await self._request(
            "POST", "/v1/uploads", json={"filename": f"input.{extension}", "type": "ephemeral"}
        )
        upload_url, fields, uri = slot.get("uploadUrl"), slot.get("fields"), slot.get("runwayUri")
        if (
            not isinstance(upload_url, str)
            or urlsplit(upload_url).scheme != "https"
            or not isinstance(fields, dict)
            or not uri
        ):
            raise RunwayError("Runway didn't accept the upload. Try again.")
        try:
            response = await self._http.post(
                upload_url,
                data={str(name): str(value) for name, value in fields.items()},
                files={"file": (f"input.{extension}", content, media_type)},
                timeout=_UPLOAD_TIMEOUT,
            )
        except httpx2.TransportError as exc:
            raise RunwayError("The upload to Runway failed. Try again.") from exc
        if not response.is_success:
            raise RunwayError("The upload to Runway failed. Try again.")
        return str(uri)

    async def _request(
        self, method: str, path: str, *, paid: bool = False, **kwargs: Any
    ) -> dict[str, Any]:
        try:
            response = await self._http.request(
                method, f"{RUNWAY_API_URL}{path}", headers=self._headers, **kwargs
            )
        except (httpx2.ConnectError, httpx2.ConnectTimeout) as exc:
            raise RunwayError(_UNREACHABLE) from exc
        except httpx2.TransportError as exc:
            # Past the connection, a paid request may have arrived before the failure.
            raise RunwayError(MAY_HAVE_BEEN_SENT if paid else _UNREACHABLE) from exc
        if response.status_code == 204:
            return {}
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if not response.is_success:
            raise _status_error(response.status_code, payload)
        if not isinstance(payload, dict):
            raise RunwayError("Runway returned an unreadable response.")
        return payload


def _task(payload: dict[str, Any]) -> RunwayTask:
    status = payload.get("status")
    task_id = payload.get("id")
    if not isinstance(status, str) or not isinstance(task_id, str):
        raise RunwayError("Runway returned an unreadable task.")
    output = payload.get("output")
    cost = payload.get("cost")
    credits = cost.get("credits") if isinstance(cost, dict) else None
    failure_code = payload.get("failureCode")
    return RunwayTask(
        id=task_id,
        status=status,
        output=tuple(url for url in output if isinstance(url, str))
        if isinstance(output, list)
        else (),
        failure_code=failure_code if isinstance(failure_code, str) else None,
        # type(), not isinstance, so a bool is never read as credits.
        credits=Decimal(str(credits))
        if type(credits) in (int, float) and math.isfinite(credits) and credits >= 0
        else None,
    )


def task_failure(task: RunwayTask) -> RunwayError:
    """Explain a finished task that produced nothing, from its machine-readable code."""
    code = task.failure_code or ""
    if code.startswith(("SAFETY.", "INPUT_PREPROCESSING.SAFETY")):
        return RunwayError(
            "Runway declined this request under its content policy. Revise the prompt "
            "or inputs and try again.",
            refused=True,
        )
    if code.startswith("INTERNAL.BAD_OUTPUT"):
        return RunwayError(
            "Runway rejected its own result, often for logos, watermarks, or text it was "
            "asked to draw. Revise the prompt and try again.",
            refused=True,
        )
    if code == "ASSET.INVALID":
        return RunwayError("Runway couldn't read an input file. Try a PNG or JPEG.")
    if task.status == "CANCELLED":
        return RunwayError("The Runway request was cancelled.")
    return RunwayError("Runway couldn't complete the request. Try again or choose another model.")


def _status_error(status_code: int, payload: Any) -> RunwayError:
    body = payload if isinstance(payload, dict) else {}
    # Runway refuses a task the balance can't cover as a 400 (2026-11-30).
    if "enough credits" in str(body.get("error") or "").lower():
        return RunwayError(INSUFFICIENT_CREDITS)
    if status_code == 400:
        issues = body.get("issues")
        detail = (
            "; ".join(
                f"{'.'.join(str(part) for part in issue.get('path', []))}: {issue.get('message')}"
                for issue in issues
                if isinstance(issue, dict)
            )
            if isinstance(issues, list)
            else str(body.get("error") or "")
        )
        return RunwayError(f"Runway refused the request: {detail[:_ERROR_DETAIL_CHARS]}")
    if status_code == 401:
        return RunwayError("Runway refused this deployment's API key.")
    if status_code == 429:
        return RunwayError(
            "Runway's daily limit for this model is used up, or too many requests are "
            "running. Try again later or choose another model."
        )
    return RunwayError("Runway couldn't complete the request. Try again.")
