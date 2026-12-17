# apps/api/integrations/google_ads/operations/keyword_forecast.py

"""Forecasts a Search campaign with Keyword Planner, and reads a live one to forecast."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from core.exceptions.integration import IntegrationFailureDisposition, IntegrationValidationError
from services.integrations.http import IntegrationRequestPolicy

from ..client import GoogleAdsClient, normalize_customer_id
from .campaign_bidding import BIDDING_FIELDS, Bidding, bidding_values, card_bidding
from .utils import nonnegative_int, stream_rows

MAX_FORECAST_KEYWORDS = 20_000
_MATCH_TYPES = frozenset({"EXACT", "PHRASE", "BROAD"})

type ForecastStrategy = Literal["MANUAL_CPC", "MAXIMIZE_CLICKS", "MAXIMIZE_CONVERSIONS"]


@dataclass(frozen=True, slots=True)
class ForecastKeyword:
    text: str
    match_type: str
    # The click bid this keyword uses; only manual bidding has one.
    bid_micros: int | None = None


@dataclass(frozen=True, slots=True)
class ForecastMetrics:
    """Google's totals for the period; each is None when Google doesn't give it."""

    # Only for manual bidding and Maximise Clicks.
    clicks: float | None
    cost_micros: int | None
    average_cpc_micros: int | None
    # Only for Maximise Conversions.
    conversions: float | None
    average_cpa_micros: int | None


@dataclass(frozen=True, slots=True)
class LiveForecastCampaign:
    name: str
    status: str
    channel: str
    bidding: Bidding
    # None when the campaign has no daily amount of its own.
    daily_budget_micros: int | None
    search_partners: bool
    display_expansion: bool
    # The keywords in each ad group that has any.
    ad_groups: tuple[tuple[ForecastKeyword, ...], ...]


def forecast_bidding(
    strategy: ForecastStrategy, *, daily_budget_micros: int, max_cpc_micros: int | None
) -> dict[str, Any]:
    """Returns one member of Google's forecast bidding oneof.

    `max_cpc_micros` is the click bid for manual bidding, and the ceiling for Maximise Clicks.
    """
    daily = str(daily_budget_micros)
    if strategy == "MANUAL_CPC":
        return {
            "manualCpcBiddingStrategy": {
                "dailyBudgetMicros": daily,
                "maxCpcBidMicros": str(max_cpc_micros),
            }
        }
    if strategy == "MAXIMIZE_CLICKS":
        ceiling = {"maxCpcBidCeilingMicros": str(max_cpc_micros)} if max_cpc_micros else {}
        return {"maximizeClicksBiddingStrategy": {"dailyTargetSpendMicros": daily, **ceiling}}
    return {"maximizeConversionsBiddingStrategy": {"dailyTargetSpendMicros": daily}}


async def generate_keyword_forecast(
    client: GoogleAdsClient,
    *,
    customer_id: str,
    login_customer_id: str,
    ad_groups: Sequence[Sequence[ForecastKeyword]],
    locations: Sequence[str],
    languages: Sequence[str],
    bidding: Mapping[str, Any],
    start_date: date,
    end_date: date,
) -> ForecastMetrics:
    """Returns Google's campaign totals; it gives none per ad group or keyword.

    Raises:
        IntegrationValidationError: When Google refuses the request, such as a budget under its
            minimum for the currency.
    """
    payload = await client.post(
        f"customers/{normalize_customer_id(customer_id)}:generateKeywordForecastMetrics",
        operation="generate_keyword_forecast",
        policy=IntegrationRequestPolicy.READ,
        login_customer_id=login_customer_id,
        json={
            "forecastPeriod": {
                "startDate": start_date.isoformat(),
                "endDate": end_date.isoformat(),
            },
            "campaign": {
                "languageConstants": [f"languageConstants/{key}" for key in languages],
                "geoTargetConstants": [f"geoTargetConstants/{key}" for key in locations],
                "biddingStrategy": dict(bidding),
                "adGroups": [
                    {
                        "keywords": [
                            {"text": keyword.text, "matchType": keyword.match_type}
                            for keyword in keywords
                        ]
                    }
                    for keywords in ad_groups
                ],
            },
        },
    )
    metrics = payload.get("campaignForecastMetrics") if isinstance(payload, Mapping) else None
    metrics = metrics if isinstance(metrics, Mapping) else {}
    conversions = _count(metrics.get("conversions"))
    return ForecastMetrics(
        clicks=_count(metrics.get("clicks")),
        cost_micros=nonnegative_int(metrics.get("costMicros")),
        average_cpc_micros=nonnegative_int(metrics.get("averageCpcMicros")),
        conversions=conversions,
        # Under 0.05 conversions shows as 0.0, which a cost per conversion would contradict.
        average_cpa_micros=nonnegative_int(metrics.get("averageCpaMicros"))
        if conversions
        else None,
    )


def _count(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return round(float(value), 1)


async def read_forecast_campaign(
    client: GoogleAdsClient, *, customer_id: str, login_customer_id: str, campaign_id: str
) -> LiveForecastCampaign | None:
    """Returns the campaign's budget, bidding, networks, and keywords, or None if it's missing.

    The keywords are the ones that are on in ad groups that are on. A campaign whose ad groups
    are all paused, as a new one is, uses the paused ad groups' keywords.

    Raises:
        IntegrationValidationError: When the campaign holds too many keywords to forecast.
    """
    if not campaign_id.isdigit():
        raise ValueError("Google Ads campaign ids must contain only digits")
    path = f"customers/{normalize_customer_id(customer_id)}/googleAds:searchStream"
    payload = await client.post(
        path,
        operation="read_forecast_campaign",
        policy=IntegrationRequestPolicy.READ,
        login_customer_id=login_customer_id,
        json={
            "query": (
                "SELECT campaign.id, campaign.name, campaign.status, "  # noqa: S608 -- digits only
                "campaign.advertising_channel_type, "
                "campaign.network_settings.target_search_network, "
                "campaign.network_settings.target_content_network, "
                "campaign_budget.amount_micros, campaign_budget.period, "
                "campaign_budget.explicitly_shared, "
                f"{', '.join(BIDDING_FIELDS)} FROM campaign WHERE campaign.id = {campaign_id}"
            )
        },
    )
    rows = stream_rows(payload, max_rows=1)
    campaign = rows[0].get("campaign") if rows else None
    if not isinstance(campaign, Mapping):
        return None
    payload = await client.post(
        path,
        operation="read_forecast_keywords",
        policy=IntegrationRequestPolicy.READ,
        login_customer_id=login_customer_id,
        json={
            "query": (
                "SELECT ad_group.id, ad_group.status, ad_group_criterion.keyword.text, "  # noqa: S608 -- digits only
                "ad_group_criterion.keyword.match_type, "
                "ad_group_criterion.effective_cpc_bid_micros FROM ad_group_criterion "
                f"WHERE campaign.id = {campaign_id} AND ad_group_criterion.type = 'KEYWORD' "
                "AND ad_group_criterion.negative = FALSE "
                "AND ad_group_criterion.status = 'ENABLED' AND ad_group.status != 'REMOVED' "
                f"ORDER BY ad_group.id LIMIT {MAX_FORECAST_KEYWORDS + 1}"
            )
        },
    )
    keywords = stream_rows(payload, max_rows=MAX_FORECAST_KEYWORDS + 1)
    if len(keywords) > MAX_FORECAST_KEYWORDS:
        raise IntegrationValidationError(
            f"This campaign has more than {MAX_FORECAST_KEYWORDS:,} keywords, too many to "
            "forecast at once. Forecast a draft with some of its ad groups instead.",
            provider_key="google_ads",
            failure_disposition=IntegrationFailureDisposition.NOT_DISPATCHED,
        )
    networks = campaign.get("networkSettings")
    networks = networks if isinstance(networks, Mapping) else {}
    return LiveForecastCampaign(
        name=str(campaign.get("name") or "Campaign"),
        status=str(campaign.get("status") or ""),
        channel=str(campaign.get("advertisingChannelType") or ""),
        bidding=card_bidding(bidding_values(campaign)),
        daily_budget_micros=_daily_budget(rows[0].get("campaignBudget")),
        search_partners=networks.get("targetSearchNetwork") is True,
        display_expansion=networks.get("targetContentNetwork") is True,
        ad_groups=_ad_groups(keywords),
    )


def _daily_budget(budget: Any) -> int | None:
    """The campaign's own daily amount; a shared or total budget isn't one."""
    if (
        not isinstance(budget, Mapping)
        or budget.get("explicitlyShared") is True
        or budget.get("period") != "DAILY"
    ):
        return None
    return nonnegative_int(budget.get("amountMicros")) or None


def _ad_groups(rows: Sequence[Mapping[str, Any]]) -> tuple[tuple[ForecastKeyword, ...], ...]:
    by_status: dict[bool, dict[str, list[ForecastKeyword]]] = {True: {}, False: {}}
    for row in rows:
        ad_group, criterion = row.get("adGroup"), row.get("adGroupCriterion")
        keyword = criterion.get("keyword") if isinstance(criterion, Mapping) else None
        if not isinstance(ad_group, Mapping) or not isinstance(keyword, Mapping):
            continue
        text, match_type = keyword.get("text"), keyword.get("matchType")
        if not isinstance(text, str) or not text or match_type not in _MATCH_TYPES:
            continue
        found = by_status[ad_group.get("status") == "ENABLED"]
        found.setdefault(str(ad_group.get("id", "")), []).append(
            ForecastKeyword(
                text=text,
                match_type=match_type,
                bid_micros=nonnegative_int(criterion.get("effectiveCpcBidMicros")) or None,
            )
        )
    return tuple(tuple(group) for group in (by_status[True] or by_status[False]).values())
