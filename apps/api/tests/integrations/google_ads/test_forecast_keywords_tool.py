# apps/api/tests/integrations/google_ads/test_forecast_keywords_tool.py

"""Keyword forecasts: what goes to Google for a draft and a live campaign, and what's refused."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic_ai import ModelRetry

from integrations.google_ads.client import GoogleAdsRequestRejectedError
from integrations.google_ads.references import GoogleAdsCampaignReference
from integrations.google_ads.tools import forecast_keywords as tool_module
from integrations.google_ads.tools.schemas.ad_groups import GoogleAdsNewAdGroup
from integrations.google_ads.tools.schemas.campaigns import GoogleAdsNewSearchCampaign
from integrations.google_ads.tools.schemas.keyword_forecast import (
    GoogleAdsForecastVariant,
    GoogleAdsKeywordForecastOutput,
)
from integrations.google_ads.tools.utils.accounts import account_facts
from services.integrations.context.domain import ResolvedActiveContext
from tests.integrations.google_ads.support import _writable_google_ads_entry

_FORECAST = "customers/111:generateKeywordForecastMetrics"


def _entry(external_id: str = "111", **metadata: Any):
    return replace(
        _writable_google_ads_entry(),
        external_id=external_id,
        permissions_metadata={
            "login_customer_id": "999",
            "currency_code": "GBP",
            "time_zone": "UTC",
            **metadata,
        },
    )


class _PlannerClient:
    """Answers reads from `live`, and refuses a forecast under £5 a day as Google would."""

    def __init__(self) -> None:
        self.forecasts: list[dict[str, Any]] = []
        self.paths: list[str] = []
        self.live: dict[str, list[dict[str, Any]]] = {}

    async def post(self, path: str, **kwargs):
        self.paths.append(path)
        body = kwargs["json"]
        if path.endswith(":generateKeywordForecastMetrics"):
            self.forecasts.append(body)
            [(name, bidding)] = body["campaign"]["biddingStrategy"].items()
            daily = int(bidding.get("dailyTargetSpendMicros") or bidding["dailyBudgetMicros"])
            if daily < 5_000_000:
                raise GoogleAdsRequestRejectedError(
                    "Google Ads rejected the request: The minimum is 5.",
                    failure={},
                    operation=kwargs["operation"],
                )
            if name == "maximizeConversionsBiddingStrategy" and daily < 10_000_000:
                metrics = {
                    "costMicros": "30000",
                    "conversions": 0.0117,
                    "averageCpaMicros": "2572392",
                }
            elif name == "maximizeConversionsBiddingStrategy":
                metrics = {
                    "costMicros": "1362000000",
                    "conversions": 54.04,
                    "averageCpaMicros": "25220000",
                }
            else:
                metrics = {
                    "costMicros": "908000000",
                    "clicks": 1720.25,
                    "averageCpcMicros": "530000",
                }
            return {"campaignForecastMetrics": metrics}
        query = body["query"]
        if "FROM geo_target_constant" in query:
            return [{"results": [{"geoTargetConstant": {"id": "2826", "name": "United Kingdom"}}]}]
        if "FROM language_constant" in query:
            return [{"results": [{"languageConstant": {"id": "1000", "name": "English"}}]}]
        source = query.split(" FROM ")[1].split(" ")[0]
        return [{"results": self.live.get(source, [])}]


def _ctx(*entries):
    return SimpleNamespace(
        deps=SimpleNamespace(
            active_context=ResolvedActiveContext(entries=entries),
            workspace=SimpleNamespace(id=uuid4()),
            agent=SimpleNamespace(id=uuid4()),
            run=SimpleNamespace(id=uuid4()),
        ),
        tool_name="google_ads_forecast_keywords",
        tool_call_id="forecast-call",
    )


@pytest.fixture
def client(monkeypatch) -> _PlannerClient:
    planner = _PlannerClient()
    monkeypatch.setattr(tool_module, "google_ads_client", AsyncMock(return_value=planner))
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event",
        AsyncMock(return_value=uuid4()),
    )
    return planner


def _campaign(bidding: dict[str, Any], **fields: Any) -> GoogleAdsNewSearchCampaign:
    return GoogleAdsNewSearchCampaign.model_validate(
        {
            "name": "Trail Running",
            "budget": {"kind": "new", "daily_amount": "30"},
            "bidding": bidding,
            "locations": [{"key": "2826"}],
            **fields,
        }
    )


def _ad_groups(*bids: str | None) -> list[GoogleAdsNewAdGroup]:
    return [
        GoogleAdsNewAdGroup.model_validate(
            {
                "name": "Trail Shoes",
                "cpc_bid": "0.50",
                "keywords": [
                    {"text": f"trail shoes {index}", "match_type": "PHRASE", "cpc_bid": bid}
                    for index, bid in enumerate(bids)
                ],
                "negative_keywords": [{"text": "free", "match_type": "BROAD"}],
            }
        )
    ]


def _reference(customer_id: str = "111") -> GoogleAdsCampaignReference:
    return GoogleAdsCampaignReference(customer_id=customer_id, campaign_id="10", label="Trail")


def _variants(*variants: dict[str, Any]) -> list[GoogleAdsForecastVariant]:
    return [GoogleAdsForecastVariant.model_validate(item) for item in variants]


def _data(result: dict[str, Any]):
    entry = GoogleAdsKeywordForecastOutput.model_validate(result).results[0]
    assert entry.data is not None, entry.error_message
    return entry.data


async def test_a_draft_is_forecast_at_each_budget_and_one_refusal_keeps_the_rest(client) -> None:
    start = account_facts(_entry()).today() + timedelta(days=5)
    result = await tool_module.google_ads_forecast_keywords(
        _ctx(_entry("222", manager=True), _entry()),
        campaign=_campaign({"strategy": "MAXIMIZE_CONVERSIONS", "target_cpa": "20"}),
        ad_groups=_ad_groups(None),
        variants=_variants(
            {},
            {"daily_budget": "45", "bidding": {"strategy": "MAXIMIZE_CLICKS", "max_cpc": "1.20"}},
            {"daily_budget": "1"},
        ),
        languages=["1000"],
        start_date=start,
        end_date=start + timedelta(days=6),
    )

    assert client.forecasts[1] == {
        "forecastPeriod": {
            "startDate": start.isoformat(),
            "endDate": (start + timedelta(days=6)).isoformat(),
        },
        "campaign": {
            "languageConstants": ["languageConstants/1000"],
            "geoTargetConstants": ["geoTargetConstants/2826"],
            "biddingStrategy": {
                "maximizeClicksBiddingStrategy": {
                    "dailyTargetSpendMicros": "45000000",
                    "maxCpcBidCeilingMicros": "1200000",
                }
            },
            "adGroups": [{"keywords": [{"text": "trail shoes 0", "matchType": "PHRASE"}]}],
        },
    }
    data = _data(result)
    own, clicks, refused = data.forecasts
    assert (own.cost, own.conversions, own.cost_per_conversion, own.clicks) == (
        "1362",
        54.0,
        "25.22",
        None,
    )
    assert (own.changes_budget, own.changes_bidding) == (False, False)
    assert (clicks.clicks, clicks.average_cpc, clicks.conversions) == (1720.2, "0.53", None)
    assert (clicks.changes_budget, clicks.changes_bidding) == (True, True)
    assert refused.cost is None and "The minimum is 5" in (refused.problem or "")
    assert data.not_counted == ["negative_keywords", "target_cpa"]


async def test_manual_bids_become_the_middle_bid(client) -> None:
    result = await tool_module.google_ads_forecast_keywords(
        _ctx(_entry()),
        campaign=_campaign({"strategy": "MANUAL_CPC"}),
        ad_groups=_ad_groups("0.90", None, "2.00", "0.40"),
    )

    assert client.forecasts[0]["campaign"]["biddingStrategy"] == {
        "manualCpcBiddingStrategy": {"dailyBudgetMicros": "30000000", "maxCpcBidMicros": "500000"}
    }
    data = _data(result)
    assert "keyword_bids" in data.not_counted
    # With no dates, the period is the 30 days from tomorrow.
    assert (data.end_date - data.start_date).days == 29


@pytest.mark.parametrize(
    ("bidding", "budget", "message"),
    [
        (
            {"strategy": "MAXIMIZE_CONVERSION_VALUE"},
            {"kind": "new", "daily_amount": "30"},
            "Google can't forecast Maximise Conversion Value",
        ),
        (
            {"strategy": "MAXIMIZE_CLICKS"},
            {
                "kind": "shared",
                "budget": {"customer_id": "111", "budget_id": "7", "label": "Shared"},
            },
            "daily_budget",
        ),
    ],
)
async def test_what_google_cant_forecast_is_refused_before_it_is_asked(
    client, bidding, budget, message
) -> None:
    result = await tool_module.google_ads_forecast_keywords(
        _ctx(_entry()), campaign=_campaign(bidding, budget=budget), ad_groups=_ad_groups(None)
    )

    entry = GoogleAdsKeywordForecastOutput.model_validate(result).results[0]
    assert message in (entry.error_message or "")
    assert client.forecasts == []


def _live(client: _PlannerClient, *, ad_group_statuses: tuple[str, str], criteria: list[dict]):
    client.live = {
        "campaign": [
            {
                "campaign": {
                    "id": "10",
                    "name": "Trail Running",
                    "status": "ENABLED",
                    "advertisingChannelType": "SEARCH",
                    "biddingStrategyType": "TARGET_SPEND",
                    "targetSpend": {"cpcBidCeilingMicros": "800000"},
                },
                "campaignBudget": {"amountMicros": "30000000", "period": "DAILY"},
            }
        ],
        "ad_group_criterion": [
            {
                "adGroup": {"id": str(index), "status": status},
                "adGroupCriterion": {"keyword": {"text": f"shoes {index}", "matchType": "EXACT"}},
            }
            for index, status in enumerate(ad_group_statuses)
        ],
        "campaign_criterion": [
            {
                "campaign": {"id": "10"},
                "campaignCriterion": {
                    "resourceName": f"customers/111/campaignCriteria/10~{index}",
                    "criterionId": str(index),
                    **criterion,
                },
            }
            for index, criterion in enumerate(criteria, start=1)
        ],
    }


_UK = {"type": "LOCATION", "location": {"geoTargetConstant": "geoTargetConstants/2826"}}
_RADIUS = {
    "type": "PROXIMITY",
    "proximity": {
        "geoPoint": {"latitudeInMicroDegrees": 51500000, "longitudeInMicroDegrees": -120000},
        "radius": 10,
    },
}


async def test_a_live_campaign_is_forecast_from_what_google_holds(client) -> None:
    _live(client, ad_group_statuses=("ENABLED", "PAUSED"), criteria=[_UK, _RADIUS])

    result = await tool_module.google_ads_forecast_keywords(
        _ctx(_entry()), live_campaign=_reference(), variants=_variants({"daily_budget": "45"})
    )

    assert client.forecasts[0]["campaign"] == {
        "languageConstants": [],
        "geoTargetConstants": ["geoTargetConstants/2826"],
        "biddingStrategy": {
            "maximizeClicksBiddingStrategy": {
                "dailyTargetSpendMicros": "45000000",
                "maxCpcBidCeilingMicros": "800000",
            }
        },
        # The paused ad group's keyword is left out while another ad group is on.
        "adGroups": [{"keywords": [{"text": "shoes 0", "matchType": "EXACT"}]}],
    }
    data = _data(result)
    assert (data.campaign_id, data.campaign_name, data.locations) == (
        "10",
        "Trail Running",
        ["United Kingdom"],
    )
    assert (data.forecasts[0].changes_budget, data.forecasts[0].changes_bidding) == (True, False)
    assert data.not_counted == ["negative_keywords", "radius_targets"]


async def test_a_paused_campaign_uses_its_paused_ad_groups(client) -> None:
    _live(client, ad_group_statuses=("PAUSED", "PAUSED"), criteria=[_UK])

    result = await tool_module.google_ads_forecast_keywords(
        _ctx(_entry()), live_campaign=_reference()
    )

    assert _data(result).ad_group_count == 2


async def test_conversions_that_round_to_zero_have_no_cost_per_conversion(client) -> None:
    result = await tool_module.google_ads_forecast_keywords(
        _ctx(_entry()),
        campaign=_campaign({"strategy": "MAXIMIZE_CONVERSIONS"}),
        ad_groups=_ad_groups(None),
        variants=_variants({"daily_budget": "6"}),
        languages=["1000"],
    )

    [forecast] = _data(result).forecasts
    assert (forecast.conversions, forecast.cost_per_conversion) == (0.0, None)


async def test_a_radius_only_campaign_is_forecast_only_in_places_given(client) -> None:
    _live(client, ad_group_statuses=("ENABLED", "ENABLED"), criteria=[_RADIUS])

    refused = await tool_module.google_ads_forecast_keywords(
        _ctx(_entry()), live_campaign=_reference()
    )
    entry = GoogleAdsKeywordForecastOutput.model_validate(refused).results[0]
    assert "radius" in (entry.error_message or "")
    assert client.forecasts == []

    result = await tool_module.google_ads_forecast_keywords(
        _ctx(_entry()), live_campaign=_reference(), locations=["2826"]
    )
    assert client.forecasts[0]["campaign"]["geoTargetConstants"] == ["geoTargetConstants/2826"]
    data = _data(result)
    assert (data.campaign_id, data.locations) == ("10", ["United Kingdom"])


async def test_a_campaign_outside_the_selected_accounts_is_refused(client) -> None:
    with pytest.raises(ModelRetry):
        await tool_module.google_ads_forecast_keywords(
            _ctx(_entry()), live_campaign=_reference("222")
        )

    assert client.paths == []


async def test_a_period_that_has_started_is_refused(client) -> None:
    with pytest.raises(ModelRetry):
        await tool_module.google_ads_forecast_keywords(
            _ctx(_entry()),
            live_campaign=_reference(),
            start_date=account_facts(_entry()).today(),
        )

    assert client.paths == []
