# apps/api/services/media/meta_video.py

"""Video generation and editing through Meta's Muse Video 2 API (`muse-video-2.0`).

Meta's ``/v1/videos`` takes JSON, not the OpenAI SDK's multipart form, so this client
uses ``httpx2`` directly. Meta keeps a finished video for 30 days, so the sweep can save
one whose wait was abandoned. It reports no charge, so a finished job returns its length
for the caller to price.
"""

import asyncio
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from types import TracebackType
from typing import Any, Self

import httpx2

from services.agents.models.domain import PROVIDER_META, MissingModelCredentialError
from services.agents.models.utils import provider_api_key
from services.media.generation import (
    ChainExpiredError,
    GeneratedVideo,
    VideoEditRequest,
    VideoGenerationError,
    VideoGenerationRequest,
)

META_API_URL = "https://api.meta.ai/v1"
# Meta recommends polling every 10 to 20 seconds; tests patch this to 0.
POLL_SECONDS = 15.0
_MAX_POLL_FAILURES = 5
_REQUEST_TIMEOUT = httpx2.Timeout(30.0, connect=10.0)
_UPLOAD_TIMEOUT = httpx2.Timeout(300.0, connect=10.0)
_DOWNLOAD_TIMEOUT = httpx2.Timeout(120.0, connect=10.0)
_DONE = frozenset({"completed", "failed"})
_POLICY_CODE = "content_policy_violation"
# Job failures that a different prompt or input can fix.
_FIXABLE_CODES = frozenset({_POLICY_CODE, "invalid_request"})
_ERROR_DETAIL_CHARS = 300
_UPLOAD_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "video/mp4": "mp4",
    "video/quicktime": "mov",
}

MAY_HAVE_BEEN_SENT = (
    "Meta didn't answer, so the request may have been accepted and may be charged. Tell "
    "the person, and don't send it again until an admin has checked the Meta account."
)
_NOT_DOWNLOADED = "Meta finished the clip, but it couldn't be downloaded. Don't send it again."
_LOST_CONTACT = (
    "Meta stopped answering while the video was rendering, so it may still finish and be "
    "charged. Don't send it again."
)


class MetaRequestError(VideoGenerationError):
    """A request Meta didn't answer usefully, which says nothing about the video job itself."""


@dataclass(frozen=True)
class MetaVideoJob:
    id: str
    status: str
    seconds: Decimal | None = None
    error_code: str | None = None
    error_message: str | None = None

    @property
    def done(self) -> bool:
        return self.status in _DONE


class MetaVideoClient:
    """One Meta Model API video session; use as an async context manager."""

    def __init__(self, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        try:
            key = provider_api_key(PROVIDER_META)
        except MissingModelCredentialError as exc:
            raise VideoGenerationError("Meta isn't set up on this deployment.") from exc
        self._http = httpx2.AsyncClient(
            transport=transport,
            timeout=_REQUEST_TIMEOUT,
            trust_env=False,
            follow_redirects=False,
        )
        self._headers = {"Authorization": f"Bearer {key}"}

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._http.aclose()

    async def upload_file(self, content: bytes, media_type: str) -> str:
        """Uploads one image or video to Meta's Files API and returns its ``file_id``."""
        extension = _UPLOAD_EXTENSIONS.get(media_type)
        if extension is None:
            raise VideoGenerationError(
                "Meta takes PNG, JPEG, and WebP images, and MP4 and MOV clips.", refused=True
            )
        payload = await self._request(
            "POST",
            "/files",
            timeout=_UPLOAD_TIMEOUT,
            data={"purpose": "user_data"},
            files={"file": (f"input.{extension}", content, media_type)},
        )
        file_id = payload.get("id")
        if not isinstance(file_id, str) or not file_id:
            raise MetaRequestError("Meta accepted the upload but returned no file ID.")
        return file_id

    async def create_video(self, body: dict[str, Any], *, chaining: bool = False) -> str:
        """Submits one paid video job and returns its ``video_id``. Never retried."""
        payload = await self._request("POST", "/videos", paid=True, chaining=chaining, json=body)
        video_id = payload.get("id")
        if not isinstance(video_id, str) or not video_id:
            raise MetaRequestError(MAY_HAVE_BEEN_SENT)
        return video_id

    async def get_video(self, video_id: str) -> MetaVideoJob:
        """Reads one video job's current status and metadata."""
        return _job(await self._request("GET", f"/videos/{video_id}"))

    async def download_content(self, video_id: str, *, max_bytes: int) -> bytes | None:
        """Streams a completed MP4 from Meta, or returns None when it's over ``max_bytes``."""
        url = f"{META_API_URL}/videos/{video_id}/content"
        chunks = bytearray()
        try:
            async with self._http.stream(
                "GET", url, headers=self._headers, timeout=_DOWNLOAD_TIMEOUT
            ) as response:
                if response.status_code >= 400:
                    raise MetaRequestError(_NOT_DOWNLOADED)
                async for chunk in response.aiter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > max_bytes:
                        return None
        except httpx2.TransportError as exc:
            raise MetaRequestError(_NOT_DOWNLOADED) from exc
        return bytes(chunks)

    async def wait(self, video_id: str, *, timeout_seconds: float) -> MetaVideoJob:
        """Polls until the video job finishes, riding out transient read failures."""
        deadline = time.monotonic() + timeout_seconds
        failures = 0
        while True:
            try:
                job = await self.get_video(video_id)
            except MetaRequestError as exc:
                failures += 1
                if failures >= _MAX_POLL_FAILURES:
                    raise VideoGenerationError(_LOST_CONTACT, still_running=True) from exc
            else:
                failures = 0
                if job.done:
                    return job
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise VideoGenerationError(
                    "Meta took too long to finish the clip.", still_running=True
                )
            await asyncio.sleep(min(POLL_SECONDS, remaining))

    async def _request(
        self,
        method: str,
        path: str,
        *,
        paid: bool = False,
        chaining: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        try:
            response = await self._http.request(
                method, f"{META_API_URL}{path}", headers=self._headers, **kwargs
            )
        except (httpx2.ConnectError, httpx2.ConnectTimeout) as exc:
            raise MetaRequestError("Meta couldn't be reached. Try again.") from exc
        except httpx2.TransportError as exc:
            raise MetaRequestError(
                MAY_HAVE_BEEN_SENT if paid else "Meta couldn't be reached. Try again."
            ) from exc
        if response.status_code >= 400:
            raise _http_error(response, chaining=chaining)
        payload = _json_object(response)
        if payload is None:
            raise MetaRequestError(
                MAY_HAVE_BEEN_SENT if paid else "Meta returned an unreadable response."
            )
        return payload


class MetaVideoBackend:
    """Generates and edits clips with Meta's Muse Video 2 (`muse-video-2.0`)."""

    def __init__(self, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def start(self, request: VideoGenerationRequest) -> str:
        async with MetaVideoClient(transport=self._transport) as client:
            references: dict[str, list[dict[str, str]]] = {}
            for item in request.references:
                file_id = await client.upload_file(item.content, item.media_type)
                references.setdefault(f"reference_{item.kind}s", []).append({"file_id": file_id})
            return await client.create_video(
                {
                    "model": request.provider_model,
                    "prompt": request.prompt,
                    "duration": request.duration_seconds,
                    "ratio": request.aspect_ratio,
                    "resolution": request.resolution,
                    "safety_identifier": request.safety_identifier,
                    **references,
                }
            )

    async def start_edit(self, request: VideoEditRequest) -> str:
        if request.aspect_ratio is None or request.duration_seconds is None:
            # Meta takes the edit's shape and length from the request, not from the clip.
            raise VideoGenerationError("The video is still being prepared. Try again in a minute.")
        async with MetaVideoClient(transport=self._transport) as client:
            if request.previous_id is not None:
                source = {"video_id": request.previous_id}
            elif request.video is not None:
                source = {"file_id": await client.upload_file(request.video, "video/mp4")}
            else:
                raise ValueError("A Meta edit needs the previous video ID or the clip.")
            return await client.create_video(
                {
                    "model": request.provider_model,
                    "prompt": request.instruction,
                    "duration": request.duration_seconds,
                    "ratio": request.aspect_ratio,
                    "safety_identifier": request.safety_identifier,
                    "reference_videos": [source],
                },
                chaining=request.previous_id is not None,
            )

    async def wait(
        self,
        provider_model: str,
        external_id: str,
        *,
        timeout_seconds: float,
        max_bytes: int,
    ) -> GeneratedVideo:
        async with MetaVideoClient(transport=self._transport) as client:
            job = await client.wait(external_id, timeout_seconds=timeout_seconds)
            try:
                return await _clip(client, job, max_bytes=max_bytes)
            except MetaRequestError as exc:
                # The clip is paid for and still on Meta, so the sweep can save it.
                raise VideoGenerationError(exc.message, still_running=True) from exc

    async def fetch(
        self, provider_model: str, external_id: str, *, max_bytes: int
    ) -> GeneratedVideo | None:
        try:
            async with MetaVideoClient(transport=self._transport) as client:
                job = await client.get_video(external_id)
                if not job.done:
                    return None
                return await _clip(client, job, max_bytes=max_bytes)
        except MetaRequestError:
            # Reads are free and Meta keeps the video, so a later sweep asks again.
            return None


async def _clip(client: MetaVideoClient, job: MetaVideoJob, *, max_bytes: int) -> GeneratedVideo:
    if job.status != "completed":
        raise _job_failure(job)
    content = await client.download_content(job.id, max_bytes=max_bytes)
    if content is None:
        raise VideoGenerationError(
            "The clip is too large to save. Try a shorter clip.", billed_seconds=job.seconds
        )
    # An MP4 starts with an ftyp box; QuickTime's has the "qt  " brand.
    if content[4:8] != b"ftyp" or content[8:12] == b"qt  ":
        raise VideoGenerationError(
            "Meta returned a clip that isn't an MP4. Try again.",
            billed_seconds=job.seconds,
        )
    return GeneratedVideo(
        content=content,
        media_type="video/mp4",
        input_tokens=0,
        output_tokens=0,
        thought_summary=None,
        billed_seconds=job.seconds,
    )


def _job(payload: dict[str, Any]) -> MetaVideoJob:
    job_id = payload.get("id")
    status = payload.get("status")
    if not isinstance(job_id, str) or not isinstance(status, str):
        raise MetaRequestError("Meta returned an unreadable response.")
    try:
        seconds = Decimal(str(payload.get("seconds")))
    except InvalidOperation:
        seconds = None
    code, message = _error_fields(payload)
    return MetaVideoJob(
        id=job_id, status=status, seconds=seconds, error_code=code, error_message=message
    )


def _http_error(response: httpx2.Response, *, chaining: bool) -> VideoGenerationError:
    if chaining and response.status_code == 404:
        return ChainExpiredError("Meta no longer holds the previous video.")
    if response.status_code == 429:
        return MetaRequestError("Meta rate-limited the video request. Try again shortly.")
    if response.status_code == 400:
        code, message = _error_fields(_json_object(response) or {})
        return MetaRequestError(_refusal(code, message), refused=True)
    if response.status_code in (401, 403):
        return MetaRequestError("Meta rejected this deployment's API key.")
    return MetaRequestError(f"Meta's video request failed (HTTP {response.status_code}).")


def _job_failure(job: MetaVideoJob) -> VideoGenerationError:
    if job.error_code == "service_overloaded":
        return VideoGenerationError("Meta's video service is busy. Try again shortly.")
    return VideoGenerationError(
        _refusal(job.error_code, job.error_message),
        refused=job.error_code in _FIXABLE_CODES,
    )


def _refusal(code: str | None, message: str | None) -> str:
    if code == _POLICY_CODE:
        return (
            "Meta declined this video under its content policy. Revise the prompt or "
            "reference media and try again."
        )
    return (
        f"Meta couldn't make the video: {message}" if message else "Meta couldn't make the video."
    )


def _json_object(response: httpx2.Response) -> dict[str, Any] | None:
    try:
        payload = response.json()
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def _error_fields(payload: dict[str, Any]) -> tuple[str | None, str | None]:
    """Returns the error's code and its message on one line, cut to a safe length."""
    error = payload.get("error")
    if not isinstance(error, dict):
        return None, None
    code, message = error.get("code"), error.get("message")
    return (
        code if isinstance(code, str) else None,
        " ".join(message.split())[:_ERROR_DETAIL_CHARS] or None
        if isinstance(message, str)
        else None,
    )
