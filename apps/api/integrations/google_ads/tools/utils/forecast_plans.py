# apps/api/integrations/google_ads/tools/utils/forecast_plans.py

"""Turns a campaign draft or a live campaign into what Google's keyword forecast takes."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from statistics import median_low
from typing import Any, get_args

from pydantic_ai import ModelRetry

from ...client import GoogleAdsClient
from ...operations.campaign_bidding import STRATEGY_NAMES, Bidding
from ...operations.criteria import read_targeting
from ...operations.keyword_forecast import (
    ForecastKeyword,
    ForecastStrategy,
    forecast_bidding,
    read_forecast_campaign,
)
from ...operations.search_targeting import read_languages, read_locations
from ...references import GoogleAdsCampaignReference
from ..schemas.ad_groups import GoogleAdsNewAdGroup
from ..schemas.campaigns import GoogleAdsNewSearchCampaign
from ..schemas.keyword_forecast import (
    MAX_FORECAST_PLACE_NAMES,
    GoogleAdsForecastGap,
    GoogleAdsForecastVariant,
)
from .money import micros_to_money, money_to_micros
from .planning import read_place_names

_STRATEGIES: tuple[str, ...] = get_args(ForecastStrategy.__value__)


@dataclass(frozen=True, slots=True)
class ForecastPlan:
    """The parts of a draft or live campaign that Google's forecast takes."""

    name: str
    # None for a draft.
    campaign_id: str | None
    ad_groups: tuple[tuple[ForecastKeyword, ...], ...]
    locations: tuple[str, ...]
    languages: tuple[str, ...]
    # The first names, for the card.
    location_names: tuple[str, ...]
    language_names: tuple[str, ...]
    # None when the budget is shared or a total, so a variant must give a daily amount.
    daily_budget_micros: int | None
    bidding: Bidding
    gaps: frozenset[GoogleAdsForecastGap]


@dataclass(frozen=True, slots=True)
class ForecastRun:
    """One variant, resolved against the plan."""

    strategy: ForecastStrategy
    daily_budget_micros: int
    max_cpc_micros: int | None
    changes_budget: bool
    changes_bidding: bool
    gaps: frozenset[GoogleAdsForecastGap]

    def request(self) -> dict[str, Any]:
        return forecast_bidding(
            self.strategy,
            daily_budget_micros=self.daily_budget_micros,
            max_cpc_micros=self.max_cpc_micros,
        )

    def result(self) -> dict[str, Any]:
        """The settings this variant forecast, in the result's terms."""
        return {
            "daily_budget": micros_to_money(self.daily_budget_micros),
            "strategy": self.strategy,
            "max_cpc": micros_to_money(self.max_cpc_micros) if self.max_cpc_micros else None,
            "changes_budget": self.changes_budget,
            "changes_bidding": self.changes_bidding,
        }


async def draft_plan(
    client: GoogleAdsClient,
    routing: dict[str, str],
    campaign: GoogleAdsNewSearchCampaign,
    ad_groups: Sequence[GoogleAdsNewAdGroup],
    languages: Sequence[str],
) -> ForecastPlan:
    """Reads the draft's place names, refusing a location or language Google doesn't have."""
    locations = tuple(item.key for item in campaign.locations)
    languages = tuple(dict.fromkeys(languages))
    location_names, language_names = await read_place_names(client, routing, locations, languages)
    negatives = campaign.negative_keywords or any(group.negative_keywords for group in ad_groups)
    budget = campaign.budget
    return ForecastPlan(
        name=campaign.name,
        campaign_id=None,
        ad_groups=tuple(
            tuple(
                ForecastKeyword(
                    text=keyword.text,
                    match_type=keyword.match_type,
                    bid_micros=keyword.cpc_bid_micros or group.cpc_bid_micros,
                )
                for keyword in group.keywords
            )
            for group in ad_groups
            if group.keywords
        ),
        locations=locations,
        languages=languages,
        location_names=_first(location_names.values()),
        language_names=_first(language_names.values()),
        daily_budget_micros=budget.amount_micros if budget.kind == "new" else None,
        bidding=campaign.bidding.model_dump(mode="json"),
        gaps=_gaps(
            negative_keywords=bool(negatives),
            excluded_locations=bool(campaign.excluded_locations),
            search_partners=campaign.search_partners,
            display_expansion=campaign.display_expansion,
        ),
    )


async def live_plan(
    client: GoogleAdsClient,
    routing: dict[str, str],
    reference: GoogleAdsCampaignReference,
    places: Sequence[str] = (),
) -> ForecastPlan:
    """Reads a live Search campaign as Google forecasts it, refusing one it can't forecast.

    `places` are location keys that stand in for the campaign's own locations and radius.
    """
    live = await read_forecast_campaign(client, **routing, campaign_id=reference.campaign_id)
    if live is None or live.status == "REMOVED":
        raise ModelRetry("That campaign doesn't exist any more. Choose another campaign.")
    if live.channel != "SEARCH":
        raise ModelRetry("Google forecasts keywords for Search campaigns only.")
    if not live.ad_groups:
        raise ModelRetry("That campaign has no keywords that are on, so there's no forecast.")
    targeting = await read_targeting(
        client,
        **routing,
        campaign_ids=[reference.campaign_id],
        types=("LOCATION", "LANGUAGE", "PROXIMITY"),
    )
    criteria = [item for owner in targeting.values() for item in owner.criteria.values()]
    locations = tuple(dict.fromkeys(places)) or tuple(
        item.value for item in criteria if item.kind == "location"
    )
    languages = tuple(item.value for item in criteria if item.kind == "language")
    kinds = {item.kind for item in criteria}
    if "radius" in kinds and not locations:
        # Without a location, Google would forecast the whole world.
        raise ModelRetry(
            "That campaign targets only a radius, which Google can't forecast. Ask the person "
            "which towns or regions it covers, find their keys with google_ads_search_targeting, "
            "and forecast this campaign again with them as locations. Don't estimate from past "
            "results instead."
        )
    if places:
        names, _ = await read_place_names(client, routing, locations, ())
        location_names = list(names.values())
    else:
        found = await read_locations(client, **routing, keys=locations[:MAX_FORECAST_PLACE_NAMES])
        location_names = [found[key].name for key in locations if key in found]
    known = await read_languages(client, **routing) if languages else []
    return ForecastPlan(
        name=live.name,
        campaign_id=reference.campaign_id,
        ad_groups=live.ad_groups,
        locations=locations,
        languages=languages,
        location_names=_first(location_names),
        language_names=_first([option.name for option in known if option.key in languages]),
        daily_budget_micros=live.daily_budget_micros,
        bidding=live.bidding,
        gaps=_gaps(
            # Counting a live campaign's negatives means reading its ad groups and shared lists
            # too, so the card always says they're left out.
            negative_keywords=True,
            excluded_locations="excluded_location" in kinds,
            radius_targets="radius" in kinds,
            search_partners=live.search_partners,
            display_expansion=live.display_expansion,
        ),
    )


def forecast_run(plan: ForecastPlan, variant: GoogleAdsForecastVariant) -> ForecastRun:
    """Resolves a variant against the plan's own budget and bidding.

    Raises:
        ModelRetry: When the variant leaves Google without a budget, a bid, or a strategy it can
            forecast.
    """
    budget = money_to_micros(variant.daily_budget) if variant.daily_budget else None
    daily_budget = budget or plan.daily_budget_micros
    if daily_budget is None:
        raise ModelRetry(
            "This campaign doesn't have a daily budget of its own, so give every variant a "
            "daily_budget."
        )
    own = _own_bidding(plan)
    if variant.bidding is None:
        if own is None:
            name = STRATEGY_NAMES.get(str(plan.bidding.get("strategy")), "this bidding strategy")
            raise ModelRetry(
                f"Google can't forecast {name}. Give every variant a bidding of MANUAL_CPC, "
                "MAXIMIZE_CLICKS, or MAXIMIZE_CONVERSIONS, and tell the user the forecast uses it."
            )
        strategy, max_cpc = own[:2]
        if strategy == "MANUAL_CPC" and max_cpc is None:
            raise ModelRetry(
                "These keywords have no click bids. Give every variant a bidding of MANUAL_CPC "
                "with a max_cpc."
            )
    else:
        chosen = variant.bidding
        strategy = chosen.strategy
        amount = getattr(chosen, "max_cpc", None)
        max_cpc = money_to_micros(amount) if amount else None
    keeps_bidding = own is not None and (strategy, max_cpc) == own[:2]
    return ForecastRun(
        strategy=strategy,
        daily_budget_micros=daily_budget,
        max_cpc_micros=max_cpc,
        # A shared or total budget isn't this campaign's to set to a daily amount.
        changes_budget=plan.daily_budget_micros is not None
        and daily_budget != plan.daily_budget_micros,
        changes_bidding=not keeps_bidding,
        gaps=own[2] if keeps_bidding else frozenset(),
    )


def _own_bidding(
    plan: ForecastPlan,
) -> tuple[ForecastStrategy, int | None, frozenset[GoogleAdsForecastGap]] | None:
    """The plan's bidding as Google forecasts it, or None when Google can't."""
    strategy = plan.bidding.get("strategy")
    if strategy == "TARGET_CPA":
        # Google treats it as Maximise Conversions with a target.
        strategy = "MAXIMIZE_CONVERSIONS"
    if strategy not in _STRATEGIES:
        return None
    if strategy == "MANUAL_CPC":
        bids = [word.bid_micros for group in plan.ad_groups for word in group if word.bid_micros]
        # The middle bid is one the campaign uses, so it always suits the currency.
        return strategy, median_low(bids) if bids else None, _gaps(keyword_bids=len(set(bids)) > 1)
    amount = plan.bidding.get("max_cpc")
    return (
        strategy,
        money_to_micros(amount) if strategy == "MAXIMIZE_CLICKS" and amount else None,
        _gaps(target_cpa=bool(plan.bidding.get("target_cpa"))),
    )


def _gaps(**present: bool) -> frozenset[GoogleAdsForecastGap]:
    return frozenset(gap for gap, found in present.items() if found)


def _first(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(names)[:MAX_FORECAST_PLACE_NAMES]
