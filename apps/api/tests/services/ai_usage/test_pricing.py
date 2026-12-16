# apps/api/tests/services/ai_usage/test_pricing.py

"""Public model-price registry contracts."""

from datetime import date
from decimal import Decimal

from services.agents.models.registry import list_models
from services.ai_usage.get_model_pricing import get_model_pricing
from services.ai_usage.pricing import find_audio_input_price, find_image_output_price, find_price
from services.embeddings.registry import _CATALOG as EMBEDDING_MODELS


def test_pricing_catalogue_returns_one_effective_rate_per_model() -> None:
    catalogue = get_model_pricing(date(2026, 9, 10))
    keys = [(price.provider, price.model) for price in catalogue.models]
    assert keys == sorted(set(keys))
    assert all(price.effective_from <= catalogue.as_of for price in catalogue.models)
    payload = catalogue.model_dump(mode="json")
    assert payload["as_of"] == "2026-09-10"
    assert isinstance(payload["models"][0]["input_usd_per_mtok"], str)


def test_effective_date_lookup_selects_latest_applicable_price() -> None:
    launch = find_price("google", "gemini-4-carbon", date(2026, 11, 30))
    standard = find_price("google", "gemini-4-carbon", date(2026, 12, 1))
    cache_writes = find_price("google", "gemini-4-carbon", date(2027, 1, 12))

    assert launch is not None
    assert launch.input_usd_per_mtok == 2
    assert standard is not None
    assert standard.input_usd_per_mtok == 4
    assert standard.cache_write_usd_per_mtok == 0
    assert cache_writes is not None
    assert cache_writes.cache_write_usd_per_mtok == 5


def test_unknown_or_not_yet_effective_model_is_unpriced() -> None:
    assert find_price("azure", "customer-deployment", date(2026, 8, 12)) is None
    assert find_price("google", "gemini-4-carbon", date(2026, 11, 9)) is None


def test_every_live_catalog_model_has_current_pricing() -> None:
    on_date = date(2026, 12, 16)
    missing = [
        model.qualified_id
        for model in list_models()
        if find_price(model.provider, model.model, on_date) is None
    ]
    missing.extend(
        model.qualified_id
        for model in EMBEDDING_MODELS
        if find_price(model.provider, model.model, on_date) is None
    )

    assert missing == []


def test_gpt_image_output_pricing_uses_returned_quality_and_size() -> None:
    price = find_image_output_price(
        "openai",
        "gpt-image-2",
        "medium",
        "1024x1024",
        date(2026, 8, 12),
    )

    assert price is not None
    assert price.usd_per_image == Decimal("0.053")
    assert (
        find_image_output_price(
            "openai",
            "gpt-image-2",
            "auto",
            "1024x1024",
            date(2026, 8, 12),
        )
        is None
    )


def test_openai_data_residency_premium_applies_only_to_models_released_from_march_2026() -> None:
    day = date(2026, 11, 20)
    image = find_image_output_price(
        "openai", "gpt-image-2", "medium", "1024x1024", day, region="eu"
    )
    whisper = find_audio_input_price("openai", "whisper-1", day, region="eu")
    embedding = find_price("openai", "text-embedding-3-small", day, region="eu")

    assert image is not None and image.usd_per_image == Decimal("0.053") * Decimal("1.1")
    assert whisper is not None and whisper.usd_per_minute == Decimal("0.006")
    assert embedding is not None and embedding.input_usd_per_mtok == Decimal("0.02")
