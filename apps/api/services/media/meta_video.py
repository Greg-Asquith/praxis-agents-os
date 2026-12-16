# apps/api/services/media/meta_video.py

"""Video generation and editing through Meta's Muse Video 2 API (`muse-video-2.0`).

Meta's ``/v1/videos`` endpoint requires JSON (not the OpenAI SDK's multipart form),
so this client uses ``httpx2`` directly. ``start`` and ``start_edit`` send one paid
request and return the video ID; ``wait`` polls until ``completed`` or ``failed``
and streams the MP4 from ``/v1/videos/{id}/content``. Finished videos stay on Meta
for 30 days, so an abandoned wait can be recovered by the open-record sweep.
"""

import asyncio
import hashlib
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
META_VIDEO_USD_PER_SECOND = Decimal("0.08")


def meta_safety_identifier(user_id: object) -> str:
    """Returns a stable, opaque end-user identifier for Meta's safety_identifier field."""
    return hashlib.sha256(f"praxis:{user_id}".encode()).hexdigest()[:32]


# Meta recommends polling every 10 to 20 seconds; tests patch this to 0.
POLL_SECONDS = 15.0
_MAX_POLL_FAILURES = 5
_REQUEST_TIMEOUT = httpx2.Timeout(30.0, connect=10.0)
_UPLOAD_TIMEOUT = httpx2.Timeout(300.0, connect=10.0)
_DOWNLOAD_TIMEOUT = httpx2.Timeout(120.0, connect=10.0)
_DONE = frozenset({"completed", "failed"})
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
_LOST_CONTACT = (
    "Meta stopped answering while the video was rendering, so it may still finish and be "
    "charged. Don't send it again."
)


@dataclass(frozen=True)
class MetaVideoJob:
    id: str
    status: str
    seconds: Decimal | None = None
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool | None = None

    @property
    def done(self) -> bool:
        return self.status in _DONE

    @property
    def output_cost_usd(self) -> Decimal | None:
        return None if self.seconds is None else self.seconds * META_VIDEO_USD_PER_SECOND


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
        extension = _UPLOAD_EXTENSIONS.get(media_type, media_type.split("/")[-1] or "bin")
        payload = await self._request(
            "POST",
            "/files",
            timeout=_UPLOAD_TIMEOUT,
            data={"purpose": "user_data"},
            files={"file": (f"input.{extension}", content, media_type)},
        )
        file_id = payload.get("id")
        if not isinstance(file_id, str) or not file_id:
            raise VideoGenerationError("Meta accepted the upload but returned no file ID.")
        return file_id

    async def create_video(self, body: dict[str, Any], *, chaining: bool = False) -> str:
        """Submits one paid video job and returns its ``video_id``. Never retried."""
        payload = await self._request("POST", "/videos", paid=True, chaining=chaining, json=body)
        video_id = payload.get("id")
        if not isinstance(video_id, str) or not video_id:
            raise VideoGenerationError("Meta accepted the request but returned no video ID.")
        return video_id

    async def get_video(self, video_id: str) -> MetaVideoJob:
        """Reads one video job's current status and metadata."""
        return _job(await self._request("GET", f"/videos/{video_id}"))

    async def download_content(self, video_id: str, *, max_bytes: int) -> bytes:
        """Streams a completed MP4 from Meta, stopping at ``max_bytes``."""
        url = f"{META_API_URL}/videos/{video_id}/content"
        chunks = bytearray()
        try:
            async with self._http.stream(
                "GET", url, headers=self._headers, timeout=_DOWNLOAD_TIMEOUT
            ) as response:
                if response.status_code >= 400:
                    raise VideoGenerationError(
                        f"Meta couldn't deliver the finished video (HTTP {response.status_code})."
                    )
                async for chunk in response.aiter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > max_bytes:
                        raise VideoGenerationError(
                            "The clip is too large to save. Try a shorter clip."
                        )
        except httpx2.TransportError as exc:
            raise VideoGenerationError("Meta couldn't be reached to download the video.") from exc
        return bytes(chunks)

    async def wait(self, video_id: str, *, timeout_seconds: float) -> MetaVideoJob:
        """Polls until the video job finishes, riding out transient read failures."""
        deadline = time.monotonic() + timeout_seconds
        failures = 0
        while True:
            try:
                job = await self.get_video(video_id)
            except VideoGenerationError as exc:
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
            raise VideoGenerationError("Meta couldn't be reached. Try again.") from exc
        except httpx2.TransportError as exc:
            raise VideoGenerationError(
                MAY_HAVE_BEEN_SENT if paid else "Meta couldn't be reached. Try again."
            ) from exc

        if response.status_code >= 400:
            raise _http_error(response, chaining=chaining)
        try:
            payload = response.json()
        except ValueError as exc:
            raise VideoGenerationError(
                MAY_HAVE_BEEN_SENT if paid else "Meta returned an unreadable response."
            ) from exc
        if not isinstance(payload, dict):
            raise VideoGenerationError("Meta returned an unexpected response shape.")
        return payload


class MetaVideoBackend:
    """Generates and edits clips with Meta's Muse Video 2 (`muse-video-2.0`)."""

    def __init__(self, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def start(self, request: VideoGenerationRequest) -> str:
        body: dict[str, Any] = {
            "model": request.provider_model,
            "prompt": request.prompt,
            "duration": request.duration_seconds,
            "ratio": request.aspect_ratio,
            "resolution": request.resolution,
        }
        if request.safety_identifier:
            body["safety_identifier"] = request.safety_identifier
        async with MetaVideoClient(transport=self._transport) as client:
            images = [item for item in request.references if item.kind == "image"]
            clips = [item for item in request.references if item.kind == "video"]
            if images:
                body["reference_images"] = [
                    {"file_id": await client.upload_file(item.content, item.media_type)}
                    for item in images
                ]
            if clips:
                body["reference_videos"] = [
                    {"file_id": await client.upload_file(item.content, item.media_type)}
                    for item in clips
                ]
            return await client.create_video(body)

    async def start_edit(self, request: VideoEditRequest) -> str:
        if request.previous_id is None and request.video is None:
            raise ValueError("A Meta video edit needs a previous video ID or an uploaded clip.")
        body: dict[str, Any] = {
            "model": request.provider_model,
            "prompt": request.instruction,
            "duration": request.duration_seconds or 10,
            "ratio": request.aspect_ratio or "16:9",
            "resolution": "720p",
        }
        if request.safety_identifier:
            body["safety_identifier"] = request.safety_identifier
        async with MetaVideoClient(transport=self._transport) as client:
            if request.previous_id is not None:
                body["reference_videos"] = [{"video_id": request.previous_id}]
                return await client.create_video(body, chaining=True)
            if request.video is None:
                raise ValueError("A Meta video edit needs a previous video ID or an uploaded clip.")
            file_id = await client.upload_file(request.video, "video/mp4")
            body["reference_videos"] = [{"file_id": file_id}]
            return await client.create_video(body)

    async def wait(
        self,
        provider_model: str,
        external_id: str,
        *,
        timeout_seconds: float,
        max_bytes: int,
    ) -> GeneratedVideo:
        del provider_model
        async with MetaVideoClient(transport=self._transport) as client:
            job = await client.wait(external_id, timeout_seconds=timeout_seconds)
            return await _clip(client, job, max_bytes=max_bytes)

    async def fetch(
        self, provider_model: str, external_id: str, *, max_bytes: int
    ) -> GeneratedVideo | None:
        del provider_model
        try:
            async with MetaVideoClient(transport=self._transport) as client:
                job = await client.get_video(external_id)
                if not job.done:
                    return None
                return await _clip(client, job, max_bytes=max_bytes)
        except VideoGenerationError as exc:
            if exc.refused or exc.still_running is False:
                # Re-raise terminal job failures so the sweep marks the record failed.
                if "couldn't be reached" in exc.message:
                    return None
                raise
            return None


async def _clip(client: MetaVideoClient, job: MetaVideoJob, *, max_bytes: int) -> GeneratedVideo:
    if job.status != "completed":
        raise _job_failure(job)
    content = await client.download_content(job.id, max_bytes=max_bytes)
    # An MP4 starts with an ftyp box; QuickTime's has the "qt  " brand.
    if content[4:8] != b"ftyp" or content[8:12] == b"qt  ":
        raise VideoGenerationError(
            "Meta returned a clip that isn't an MP4. Try again.",
            billed_usd=job.output_cost_usd,
        )
    return GeneratedVideo(
        content=content,
        media_type="video/mp4",
        input_tokens=0,
        output_tokens=0,
        thought_summary=None,
        billed_usd=job.output_cost_usd,
    )


def _job(payload: dict[str, Any]) -> MetaVideoJob:
    job_id = payload.get("id")
    status = payload.get("status")
    if not isinstance(job_id, str) or not isinstance(status, str):
        raise VideoGenerationError("Meta returned an unexpected video status payload.")
    seconds = _parse_decimal(payload.get("seconds"))
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    return MetaVideoJob(
        id=job_id,
        status=status,
        seconds=seconds,
        error_code=error.get("code") if isinstance(error.get("code"), str) else None,
        error_message=error.get("message") if isinstance(error.get("message"), str) else None,
        retryable=error.get("retryable") if isinstance(error.get("retryable"), bool) else None,
    )


def _parse_decimal(value: object) -> Decimal | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return Decimal(str(value))
    if isinstance(value, str) and value.strip():
        try:
            return Decimal(value.strip())
        except InvalidOperation:
            return None
    return None


def _http_error(response: httpx2.Response, *, chaining: bool) -> VideoGenerationError:
    code, message = _error_fields(response)
    if chaining and response.status_code == 404:
        return ChainExpiredError("Meta no longer holds the previous video.")
    if response.status_code == 429:
        return VideoGenerationError("Meta rate-limited the video request. Try again shortly.")
    if response.status_code == 400:
        if code == "content_policy_violation":
            return VideoGenerationError(
                "Meta declined this request under its content policy. Revise the prompt or "
                "reference media and try again.",
                refused=True,
            )
        detail = f": {message}" if message else "."
        return VideoGenerationError(f"Meta rejected the video request{detail}", refused=True)
    if response.status_code in (401, 403):
        return VideoGenerationError("Meta rejected this deployment's API key.")
    return VideoGenerationError(f"Meta video request failed (HTTP {response.status_code}).")


def _job_failure(job: MetaVideoJob) -> VideoGenerationError:
    if job.error_code == "content_policy_violation":
        return VideoGenerationError(
            "Meta declined this video under its content policy. Revise the prompt or "
            "reference media and try again.",
            refused=True,
        )
    if job.error_code == "service_overloaded":
        return VideoGenerationError("Meta's video service is busy right now. Try again shortly.")
    detail = _trim(job.error_message)
    if job.retryable is False:
        return VideoGenerationError(
            f"Meta couldn't render the video: {detail}"
            if detail
            else "Meta couldn't render the video. Check the prompt and input video rules.",
            refused=True,
        )
    return VideoGenerationError(
        f"Meta failed to render the video: {detail}"
        if detail
        else "Meta failed to render the video."
    )


def _error_fields(response: httpx2.Response) -> tuple[str | None, str | None]:
    try:
        payload = response.json()
    except ValueError:
        return None, None
    if not isinstance(payload, dict):
        return None, None
    error = payload.get("error") if isinstance(payload.get("error"), dict) else payload
    code = error.get("code") if isinstance(error.get("code"), str) else None
    message = error.get("message") if isinstance(error.get("message"), str) else None
    return code, _trim(message)


def _trim(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = " ".join(text.split())
    return cleaned[:_ERROR_DETAIL_CHARS] if cleaned else None
