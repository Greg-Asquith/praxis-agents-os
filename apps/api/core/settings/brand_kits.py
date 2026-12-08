# apps/api/core/settings/brand_kits.py

"""Brand Kit settings."""

from pydantic import Field


class BrandKitSettingsMixin:
    BRAND_KIT_EXTRACTION_PROVIDER: str = Field(
        default="openai",
        min_length=1,
        max_length=32,
        description="Provider of the vision model that reads a brand guide into a draft kit.",
    )
    BRAND_KIT_EXTRACTION_MODEL: str = Field(
        default="gpt-6-luna",
        min_length=1,
        max_length=128,
        description="Vision model that reads a brand guide into a draft kit.",
    )
