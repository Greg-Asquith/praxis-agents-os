# apps/api/integrations/google_ads/tools/schemas/keyword_forecast.py

"""Arguments and result contract for forecasting a Google Ads Search campaign."""

from datetime import date
from typing import Annotated, Literal

from pydantic import Field

from services.integrations.context.results import IntegrationFanOutEntry, IntegrationFanOutOutput

from ...operations.keyword_forecast import ForecastStrategy
from .accounts import GoogleAdsMoney, GoogleAdsText
from .base import GoogleAdsStrictModel
from .campaign_budgets import GoogleAdsMoneyAmount
from .campaigns import GoogleAdsMaxCpc, GoogleAdsMaximizeClicks

MAX_FORECAST_VARIANTS = 3
MAX_FORECAST_LANGUAGES = 50
# Places that stand in for a live campaign's own.
MAX_FORECAST_LOCATIONS = 50
# Place names a result carries; the counts cover the rest.
MAX_FORECAST_PLACE_NAMES = 10


class GoogleAdsForecastManualCpc(GoogleAdsStrictModel):
    strategy: Literal["MANUAL_CPC"]
    # Google forecasts manual bidding with one click bid for the whole campaign.
    max_cpc: GoogleAdsMaxCpc


class GoogleAdsForecastMaximizeConversions(GoogleAdsStrictModel):
    """Maximise Conversions without a target CPA, which Google's forecast doesn't take."""

    strategy: Literal["MAXIMIZE_CONVERSIONS"]


type GoogleAdsForecastBidding = Annotated[
    GoogleAdsForecastManualCpc | GoogleAdsMaximizeClicks | GoogleAdsForecastMaximizeConversions,
    Field(discriminator="strategy"),
]


class GoogleAdsForecastVariant(GoogleAdsStrictModel):
    """One version of the campaign to forecast; what's left out stays as the campaign has it."""

    daily_budget: GoogleAdsMoneyAmount | None = None
    bidding: GoogleAdsForecastBidding | None = None


# What the campaign has that Google's forecast leaves out, or simplifies.
type GoogleAdsForecastGap = Literal[
    "negative_keywords",
    "excluded_locations",
    "radius_targets",
    "search_partners",
    "display_expansion",
    "target_cpa",
    "keyword_bids",
]


class GoogleAdsForecastResult(GoogleAdsStrictModel):
    daily_budget: GoogleAdsMoney
    strategy: ForecastStrategy
    # The click bid for Manual CPC, and the ceiling for Maximise Clicks.
    max_cpc: GoogleAdsMoney | None = None
    # Whether using this variant changes the draft's or campaign's own budget or bidding.
    changes_budget: bool
    changes_bidding: bool
    # Google's totals for the period, null where it gives none for the bidding strategy.
    clicks: float | None = Field(default=None, ge=0)
    average_cpc: GoogleAdsMoney | None = None
    cost: GoogleAdsMoney | None = None
    conversions: float | None = Field(default=None, ge=0)
    cost_per_conversion: GoogleAdsMoney | None = None
    # Why Google refused this variant alone, such as a budget under its minimum.
    problem: str | None = Field(default=None, max_length=1_000)


class GoogleAdsKeywordForecastData(GoogleAdsStrictModel):
    account_id: str = Field(max_length=32)
    currency: str = Field(max_length=3)
    # Null for a draft.
    campaign_id: str | None = Field(default=None, max_length=32)
    campaign_name: GoogleAdsText
    ad_group_count: int = Field(ge=1)
    keyword_count: int = Field(ge=1)
    # The first names only; a count of 0 means every location or language.
    locations: list[GoogleAdsText] = Field(max_length=MAX_FORECAST_PLACE_NAMES)
    location_count: int = Field(ge=0)
    languages: list[GoogleAdsText] = Field(max_length=MAX_FORECAST_PLACE_NAMES)
    language_count: int = Field(ge=0)
    start_date: date
    end_date: date
    forecasts: list[GoogleAdsForecastResult] = Field(max_length=MAX_FORECAST_VARIANTS)
    not_counted: list[GoogleAdsForecastGap] = Field(max_length=7)


class GoogleAdsKeywordForecastEntry(IntegrationFanOutEntry):
    data: GoogleAdsKeywordForecastData | None = None


class GoogleAdsKeywordForecastOutput(IntegrationFanOutOutput):
    results: list[GoogleAdsKeywordForecastEntry]
