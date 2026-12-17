# apps/api/services/media/generation.py

"""The interface every paid video generation backend implements, keyed by catalogue route.

A generation or edit runs in two steps so the caller can record the provider's ID
between them: ``start`` or ``start_edit`` sends the one paid request and returns that
ID, and ``wait`` polls until the clip is ready. Neither step retries the paid request.
``fetch`` reads a call once, for the sweep that settles a call whose worker stopped.
"""

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Protocol
from uuid import UUID

from services.media.catalogue import MediaRoute


def safety_identifier(user_id: UUID) -> str:
    """Returns a stable, opaque ID for the person, which a provider can use to trace abuse."""
    return hashlib.sha256(f"praxis:{user_id}".encode()).hexdigest()[:32]


@dataclass(frozen=True)
class VideoReference:
    """An image or short clip a generation draws on, sent with the prompt."""

    kind: Literal["image", "video"]
    content: bytes
    media_type: str


@dataclass(frozen=True)
class VideoGuide:
    """An image of how an edited clip looks ``seconds`` from its start."""

    image: VideoReference
    seconds: float


@dataclass(frozen=True)
class VideoGenerationRequest:
    provider_model: str
    prompt: str
    aspect_ratio: str
    resolution: str
    duration_seconds: int
    safety_identifier: str
    references: tuple[VideoReference, ...] = ()


@dataclass(frozen=True)
class VideoEditRequest:
    """An edit by instruction that chains from ``previous_id`` or uploads ``video``, an MP4."""

    provider_model: str
    instruction: str
    safety_identifier: str
    previous_id: str | None = None
    video: bytes | None = None
    # The source clip's resolution, so the edit keeps it; None leaves it to the provider.
    resolution: str | None = None
    # The source clip's shape and length, for providers that don't take them from the clip.
    aspect_ratio: str | None = None
    duration_seconds: int | None = None
    guides: tuple[VideoGuide, ...] = ()


@dataclass(frozen=True)
class GeneratedVideo:
    content: bytes
    media_type: str
    input_tokens: int
    output_tokens: int
    # The provider's own summary of how it read the prompt; untrusted model text.
    thought_summary: str | None
    # What the provider reports it charged, for providers that bill in their own units.
    billed_usd: Decimal | None = None
    # Output seconds to price from the catalogue, for providers that report no charge.
    billed_seconds: Decimal | None = None


class VideoGenerationError(Exception):
    """A generation failure with a message safe to show an agent.

    ``refused`` marks a content policy refusal, which a revised prompt can fix.
    ``billed_usd`` is what the provider reports it charged for the failed call, and
    ``billed_seconds`` the output it charged for when it reports no amount.
    ``still_running`` marks a wait that lost a call the provider may still finish or hold.
    """

    def __init__(
        self,
        message: str,
        *,
        refused: bool = False,
        billed_usd: Decimal | None = None,
        billed_seconds: Decimal | None = None,
        still_running: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.refused = refused
        self.billed_usd = billed_usd
        self.billed_seconds = billed_seconds
        self.still_running = still_running


class ChainExpiredError(VideoGenerationError):
    """The provider no longer holds the clip an edit chained from; nothing was billed."""


class VideoBackend(Protocol):
    async def start(self, request: VideoGenerationRequest) -> str:
        """Sends the paid request and returns the provider's ID for it."""
        ...

    async def start_edit(self, request: VideoEditRequest) -> str:
        """Sends the paid edit and returns the provider's ID for it."""
        ...

    async def wait(
        self,
        provider_model: str,
        external_id: str,
        *,
        timeout_seconds: float,
        max_bytes: int,
    ) -> GeneratedVideo:
        """Polls until the clip is ready and returns it, at most ``max_bytes`` long."""
        ...

    async def fetch(
        self, provider_model: str, external_id: str, *, max_bytes: int
    ) -> GeneratedVideo | None:
        """Reads the call once: its clip, or None while it runs or can't be read.

        Raises ``VideoGenerationError`` when the call failed.
        """
        ...


def video_backend(route: MediaRoute) -> VideoBackend:
    """Returns the backend that serves one catalogue route."""
    if route == "google":
        from services.media.omni import OmniBackend

        return OmniBackend()
    if route == "runway":
        from services.media.runway_video import RunwayVideoBackend

        return RunwayVideoBackend()
    if route == "meta":
        from services.media.meta_video import MetaVideoBackend

        return MetaVideoBackend()
    raise VideoGenerationError(f"Video generation through {route} isn't available.")
