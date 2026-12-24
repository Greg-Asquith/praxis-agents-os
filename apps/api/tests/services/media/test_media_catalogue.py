# apps/api/tests/services/media/test_media_catalogue.py

"""Media catalogue validation, route choice, and refusals before any provider call."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import SecretStr, ValidationError
from pydantic_ai import ModelRetry

from core.settings import settings
from services.agents.runtime.tools.native import image_generation
from services.ai_usage.pricing import find_price
from services.media import catalogue
from services.media.catalogue import MediaCatalogue, available_route


def _model(**overrides) -> dict:
    return {
        "id": "test-image",
        "label": "Test Image",
        "tasks": ["text_to_image"],
        "lab": "Test Lab",
        "processing": "global",
        "strengths": "a test model",
        "indemnified": False,
        "routes": [{"route": "google", "model": "test-image-google", "usd_per_image": "0.04"}],
        **overrides,
    }


@pytest.fixture
def both_routes_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "GOOGLE_VERTEX_AI", False)
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", SecretStr("google-test"))
    monkeypatch.setattr(settings, "OPENAI_API_KEY", SecretStr("sk-openai-test"))


@pytest.mark.parametrize(
    "bad",
    [
        {"tasks": ["text_to_audio"]},
        {"routes": [{"route": "google", "model": "test-image-google"}]},
        {
            "limits": {"aspect_ratios": ["1:1", "16:9"]},
            "routes": [
                {
                    "route": "runway",
                    "model": "test_runway",
                    "usd_per_image": "0.02",
                    "ratios": {"1:1": "1024:1024"},
                }
            ],
        },
        {
            "tasks": ["text_to_video"],
            "limits": {"aspect_ratios": ["9:16", "16:9"], "resolutions": ["720p", "1080p"]},
            "routes": [
                {
                    "route": "runway",
                    "model": "test_runway_video",
                    "usd_per_second": "0.10",
                    "ratios_by_resolution": {"720p": {"9:16": "720:1280", "16:9": "1280:720"}},
                }
            ],
        },
    ],
    ids=["unknown task", "missing price", "runway ratio missing", "runway resolution missing"],
)
def test_catalogue_refuses_an_unknown_task_a_missing_price_or_an_unmapped_ratio(
    bad: dict,
) -> None:
    with pytest.raises(ValidationError):
        MediaCatalogue.model_validate({"models": [_model(**bad)]})


def test_the_cheaper_configured_route_serves_a_model(both_routes_configured: None) -> None:
    [model] = MediaCatalogue.model_validate(
        {
            "models": [
                _model(
                    routes=[
                        {"route": "google", "model": "test-google", "usd_per_image": "0.04"},
                        {"route": "openai", "model": "test-openai", "usd_per_image": "0.02"},
                        {"route": "replicate", "model": "test-replicate", "usd_per_image": "0.01"},
                    ]
                )
            ]
        }
    ).models

    route = available_route(model, "text_to_image")

    # Replicate is cheapest but has no backend, so it's never chosen.
    assert route is not None and route.route == "openai"


def test_a_model_is_refused_for_a_task_it_does_not_list(
    monkeypatch: pytest.MonkeyPatch, both_routes_configured: None
) -> None:
    generate_only = MediaCatalogue.model_validate({"models": [_model()]})
    monkeypatch.setattr(catalogue, "media_catalogue", lambda: generate_only)
    monkeypatch.setattr(image_generation, "media_catalogue", lambda: generate_only)

    with pytest.raises(ModelRetry, match="test-image can't edit images"):
        image_generation.resolve_image_model("test-image", "edit_image")


def test_the_approval_estimate_for_a_10_second_720p_omni_clip_matches_billed_pricing() -> None:
    omni = catalogue.media_catalogue().get("omni-1.2-flash")
    assert omni is not None
    [route] = omni.routes
    price = find_price(route.route, route.model, datetime.now(UTC).date())
    assert price is not None
    # Google lists 5,792 video output tokens a second at 720p.
    billed = Decimal(57_920) * price.output_usd_per_mtok / Decimal(1_000_000)

    estimate = route.clip_estimate("720p", Decimal(10))

    assert abs(estimate - billed) < Decimal("0.005")


def test_reference_clips_are_estimated_at_the_output_resolutions_rate() -> None:
    seedance = catalogue.media_catalogue().get("seedance-2.6")
    assert seedance is not None
    [route] = seedance.routes

    # Runway bills 117 credits a second of 4K output and 61 a second of input.
    assert route.clip_estimate("4k", Decimal(8), input_seconds=Decimal(9)) == Decimal("14.85")


def test_meta_media_models_require_meta_ai_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "META_AI_API_KEY", None)
    muse_image = catalogue.media_catalogue().get("muse-image-2")
    muse_video = catalogue.media_catalogue().get("muse-video-2")
    assert muse_image is not None and muse_video is not None
    assert available_route(muse_image, "text_to_image") is None
    assert available_route(muse_video, "text_to_video") is None

    monkeypatch.setattr(settings, "META_AI_API_KEY", SecretStr("meta-key"))
    image_route = available_route(muse_image, "edit_image")
    video_route = available_route(muse_video, "edit_video")
    assert image_route is not None and image_route.model == "muse-image-2.0"
    assert video_route is not None and video_route.model == "muse-video-2.0"
