# apps/api/services/media/catalogue.py

"""The image and video model catalogue and which of its models this deployment can call.

The models are data in ``models.toml``, validated once per process. A route is a
provider Praxis has code for; a model is available when one of its routes is
configured, and the cheapest configured route serves it.
"""

import tomllib
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

from core.settings import settings
from services.agents.models.domain import PROVIDER_GOOGLE, PROVIDER_META, ModelConfigurationError
from services.agents.models.utils import has_provider_api_key, is_provider_configured
from services.agents.models.vertex_clients import google_vertex_location

MediaTask = Literal[
    "text_to_image",
    "edit_image",
    "vector_image",
    "upscale_image",
    "split_image_layers",
    "cut_out_objects",
    "map_image",
    "video_to_image",
    "text_to_video",
    "image_to_video",
    "reference_to_video",
    "edit_video",
    "extend_video",
]
MediaRoute = Literal["google", "openai", "meta", "runway", "replicate"]

IMAGE_TASKS: frozenset[MediaTask] = frozenset(
    {
        "text_to_image",
        "edit_image",
        "vector_image",
        "upscale_image",
        "split_image_layers",
        "cut_out_objects",
        "map_image",
        "video_to_image",
    }
)
_DEFAULT_SETTINGS = {
    "text_to_image": "DEFAULT_IMAGE_GENERATION_MODEL",
    "text_to_video": "DEFAULT_VIDEO_GENERATION_MODEL",
}
# Equal prices go to the earlier route.
MEDIA_ROUTE_PREFERENCE: tuple[MediaRoute, ...] = get_args(MediaRoute)
CATALOGUE_PATH = Path(__file__).with_name("models.toml")
PROCESSED_IN = {
    "eu": "Processed in the EU",
    "global": "Processed globally",
    "us": "Processed in the US",
}


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class MediaLimits(_Record):
    """What a model accepts and produces; an empty tuple or None means not stated."""

    aspect_ratios: tuple[str, ...] = ()
    # Below the tools' own prompt limit, for models that take shorter prompts.
    max_prompt_chars: int | None = Field(default=None, ge=1)
    max_input_images: int | None = Field(default=None, ge=1)
    # Output sizes an image model offers, smallest first; the first is its default.
    image_sizes: tuple[str, ...] = ()
    transparent_background: bool = False
    # Edits bounded by a black and white mask image.
    mask_edits: bool = False
    durations_seconds: tuple[int, ...] = ()
    resolutions: tuple[str, ...] = ()
    # Uploaded clips an edit takes, and the bounds a generation's reference clips share: each
    # one's shortest length and fastest frame rate, and their longest length together.
    min_input_seconds: int | None = Field(default=None, ge=1)
    max_input_seconds: int | None = Field(default=None, ge=1)
    max_input_fps: int | None = Field(default=None, ge=1)
    # The only pixel sizes an input clip can have, such as 1280x720.
    input_sizes: tuple[str, ...] = ()
    # Images that show how the edited clip looks at a moment, such as a frame with a product swapped.
    max_guide_images: int | None = Field(default=None, ge=1)
    # Reference clips a generation takes, by the longest output length each count allows.
    reference_clips_by_length: dict[int, int] = Field(default_factory=dict)
    max_reference_seconds: int | None = Field(default=None, ge=1)
    native_audio: bool = False


class MediaModelRoute(_Record):
    """One provider that serves a model, with its own model ID and price."""

    route: MediaRoute
    model: str = Field(min_length=1)
    # Provider model IDs that differ by task, such as OpenAI's separate edit model.
    task_models: dict[MediaTask, str] = Field(default_factory=dict)
    usd_per_image: Decimal | None = Field(default=None, gt=0)
    # Image models priced by output size; usd_per_image is the default size's.
    usd_per_image_by_size: dict[str, Decimal] = Field(default_factory=dict)
    # Google's Interactions API, which carries the size, background, and task settings.
    interactions: bool = False
    usd_per_second: Decimal | None = Field(default=None, gt=0)
    # Video models priced by output resolution; usd_per_second is the default resolution's.
    usd_per_second_by_resolution: dict[str, Decimal] = Field(default_factory=dict)
    # Input video a video edit sends or chains from, which some providers bill.
    usd_per_input_second: Decimal | None = Field(default=None, gt=0)
    # Input video billed by the output's resolution; usd_per_input_second is the default's.
    usd_per_input_second_by_resolution: dict[str, Decimal] = Field(default_factory=dict)
    # An edit's whole price a second of the clip by output resolution, input included, for
    # routes that price edits apart from generation.
    usd_per_edit_second_by_resolution: dict[str, Decimal] = Field(default_factory=dict)
    # The provider's own value for each catalogue aspect ratio, for routes that take pixel sizes.
    ratios: dict[str, str] = Field(default_factory=dict)
    # The same for video, by output resolution, since Runway's pixel size sets the resolution.
    ratios_by_resolution: dict[str, dict[str, str]] = Field(default_factory=dict)
    # Fixed request settings the price assumes, such as a quality level.
    parameters: dict[str, str] = Field(default_factory=dict)

    def provider_model(self, task: MediaTask) -> str:
        """Return the provider's model ID for one task."""
        return self.task_models.get(task, self.model)

    def price(self, task: MediaTask) -> Decimal:
        """Return the per-image or per-second price for one task."""
        price = self.usd_per_image if task in IMAGE_TASKS else self.usd_per_second
        if price is None:
            raise ValueError(f"The {self.route} route has no price for {task}.")
        return price

    def price_per_image(self, task: MediaTask, size: str | None) -> Decimal:
        """Return the per-image price at one output size."""
        return self.usd_per_image_by_size.get(size or "") or self.price(task)

    def price_per_second(self, resolution: str) -> Decimal:
        """Return the per-second price at one output resolution."""
        return self.usd_per_second_by_resolution.get(resolution) or self.price("text_to_video")

    def price_per_input_second(self, resolution: str) -> Decimal:
        """Return the price of a second of input video at one output resolution."""
        by_resolution = self.usd_per_input_second_by_resolution
        return by_resolution.get(resolution) or self.usd_per_input_second or Decimal(0)

    def clip_estimate(
        self, resolution: str, seconds: Decimal, *, input_seconds: Decimal = Decimal(0)
    ) -> Decimal:
        """Return a clip's estimated price: its output, plus any input video it's billed for."""
        return seconds * self.price_per_second(
            resolution
        ) + input_seconds * self.price_per_input_second(resolution)

    def edit_estimate(self, resolution: str, seconds: Decimal) -> Decimal:
        """Return an edit's estimated price, for a clip that keeps its length."""
        by_resolution = self.usd_per_edit_second_by_resolution
        if not by_resolution:
            return self.clip_estimate(resolution, seconds, input_seconds=seconds)
        # A source above the route's top resolution comes back at that resolution.
        return seconds * by_resolution.get(resolution, max(by_resolution.values()))

    def edit_price_range(self) -> tuple[Decimal, Decimal]:
        """Return the lowest and highest price a second of an edit, input included."""
        prices = list(self.usd_per_edit_second_by_resolution.values()) or [
            price + (self.usd_per_input_second or Decimal(0))
            for price in (self.usd_per_second_by_resolution.values() or [self.price("edit_video")])
        ]
        return min(prices), max(prices)


class MediaModel(_Record):
    """One image or video model, stable across the routes that serve it."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]*$")
    label: str = Field(min_length=1)
    tasks: tuple[MediaTask, ...] = Field(min_length=1)
    limits: MediaLimits = MediaLimits()
    routes: tuple[MediaModelRoute, ...] = Field(min_length=1)
    lab: str = Field(min_length=1)
    processing: Literal["eu", "global", "us"]
    # One reviewed line that agents and routing read; no semicolons, which separate models.
    strengths: str = Field(min_length=1, pattern=r"^[^;]+$")
    indemnified: bool

    @model_validator(mode="after")
    def _check_routes(self) -> "MediaModel":
        names = [route.route for route in self.routes]
        if len(set(names)) != len(names):
            raise ValueError(f"{self.id} lists a route more than once.")
        for route in self.routes:
            for task in self.tasks:
                route.price(task)
            if unknown := set(route.task_models) - set(self.tasks):
                raise ValueError(f"{self.id} names a model for tasks it lacks: {sorted(unknown)}.")
            for by_resolution in (
                route.usd_per_second_by_resolution,
                route.usd_per_input_second_by_resolution,
            ):
                if by_resolution and (
                    unpriced := set(self.limits.resolutions) - set(by_resolution)
                ):
                    raise ValueError(f"{self.id} has no price at {sorted(unpriced)}.")
            by_size = route.usd_per_image_by_size
            if by_size and (unpriced := set(self.limits.image_sizes) - set(by_size)):
                raise ValueError(f"{self.id} has no price at {sorted(unpriced)}.")
            if route.route == "runway" and not self._runway_sizes_complete(route):
                raise ValueError(f"{self.id} needs a Runway ratio for each of its aspect ratios.")
        return self

    def _runway_sizes_complete(self, route: MediaModelRoute) -> bool:
        """Whether a Runway route sizes every shape, and for video every resolution too."""
        shapes = set(self.limits.aspect_ratios)
        if IMAGE_TASKS & set(self.tasks) and set(route.ratios) != shapes:
            return False
        if not set(self.tasks) - IMAGE_TASKS:
            return True
        sizes = route.ratios_by_resolution
        return set(sizes) == set(self.limits.resolutions) and all(
            set(by_shape) == shapes for by_shape in sizes.values()
        )


class MediaCatalogue(_Record):
    models: tuple[MediaModel, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_ids(self) -> "MediaCatalogue":
        ids = [model.id for model in self.models]
        if len(set(ids)) != len(ids):
            raise ValueError("Media model IDs must be unique.")
        return self

    def get(self, model_id: str) -> MediaModel | None:
        """Return the model with this ID, if the catalogue has it."""
        return next((model for model in self.models if model.id == model_id), None)


@cache
def media_catalogue() -> MediaCatalogue:
    """Load and validate the catalogue once per process; a bad file fails startup."""
    with CATALOGUE_PATH.open("rb") as file:
        catalogue = MediaCatalogue.model_validate(tomllib.load(file))
    for task, name in _DEFAULT_SETTINGS.items():
        default = catalogue.get(getattr(settings, name))
        if default is None or task not in default.tasks:
            raise ValueError(
                f"{name} '{getattr(settings, name)}' can't do {task} in {CATALOGUE_PATH.name}."
            )
    return catalogue


def default_media_model(task: MediaTask) -> MediaModel | None:
    """Return the deployment default when it can do the task, else the first available model."""
    available = available_media_models(task)
    default_id = getattr(
        settings, _DEFAULT_SETTINGS["text_to_image" if task in IMAGE_TASKS else "text_to_video"]
    )
    return next((model for model in available if model.id == default_id), None) or next(
        iter(available), None
    )


def media_route_configured(route: MediaRoute, provider_model: str) -> bool:
    """Return whether this deployment can call one provider model on its route."""
    if route == "runway":
        return settings.RUNWAY_API_KEY is not None
    if route == PROVIDER_META:
        # Muse Image 2 and Muse Video 2 live on api.meta.ai only, not Vertex Model Garden.
        return has_provider_api_key(PROVIDER_META)
    # Replicate has no backend yet.
    if route not in ("google", "openai") or not is_provider_configured(route):
        return False
    if route == PROVIDER_GOOGLE and settings.GOOGLE_VERTEX_AI:
        try:
            google_vertex_location(provider_model)
        except ModelConfigurationError:
            return False
    return True


def available_route(model: MediaModel, task: MediaTask) -> MediaModelRoute | None:
    """Return the cheapest configured route serving the model for one task."""
    if task not in model.tasks:
        return None
    configured = [
        route
        for route in model.routes
        if media_route_configured(route.route, route.provider_model(task))
    ]
    return min(
        configured,
        key=lambda route: (route.price(task), MEDIA_ROUTE_PREFERENCE.index(route.route)),
        default=None,
    )


def available_media_models(task: MediaTask) -> tuple[MediaModel, ...]:
    """Return the catalogue's models this deployment can call for one task, in catalogue order."""
    return tuple(
        model for model in media_catalogue().models if available_route(model, task) is not None
    )
