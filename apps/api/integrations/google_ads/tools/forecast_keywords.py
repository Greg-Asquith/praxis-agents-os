# apps/api/integrations/google_ads/tools/forecast_keywords.py

"""Forecasts what a Search campaign, drafted or live, would deliver at up to three settings."""

from collections.abc import Sequence
from datetime import date, timedelta
from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

from core.settings import settings
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.audit_events import (
    IntegrationOperationIntent,
    IntegrationOperationIntentGroup,
    IntegrationOperationTarget,
    PendingIntegrationOperationDetail,
    terminal_applied_operation_detail,
)
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.context.targeted import run_context_scope
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..client import GoogleAdsClient, GoogleAdsRequestRejectedError
from ..operations.keyword_forecast import ForecastMetrics, generate_keyword_forecast
from ..references import GoogleAdsCampaignReference
from .schemas.ad_groups import MAX_NEW_AD_GROUPS, GoogleAdsNewAdGroup
from .schemas.campaigns import GoogleAdsNewSearchCampaign
from .schemas.keyword_forecast import (
    MAX_FORECAST_LANGUAGES,
    MAX_FORECAST_LOCATIONS,
    MAX_FORECAST_VARIANTS,
    GoogleAdsForecastVariant,
    GoogleAdsKeywordForecastOutput,
)
from .utils.accounts import account_facts
from .utils.bindings import GOOGLE_ADS_BINDING, RESULTS_FIELD
from .utils.client import google_ads_available, google_ads_client
from .utils.forecast_plans import ForecastPlan, ForecastRun, draft_plan, forecast_run, live_plan
from .utils.money import micros_to_money
from .utils.planning import planning_entry
from .utils.routing import login_customer_id

_TOOL = "google_ads_forecast_keywords"
_DEFAULT_DAYS = 30
# Google forecasts up to a year ahead.
_MAX_DAYS_AHEAD = 365
_ONE_SOURCE = (
    "Give either a draft (campaign and ad_groups, as google_ads_create_campaign takes them) or "
    "live_campaign, not both."
)

type _Key = Annotated[str, Field(pattern=r"^[0-9]{1,20}$")]


async def google_ads_forecast_keywords(
    ctx: RunContext[RuntimeDeps],
    campaign: Annotated[
        GoogleAdsNewSearchCampaign | None,
        Field(description="A draft Search campaign, as google_ads_create_campaign takes it."),
    ] = None,
    ad_groups: Annotated[
        list[GoogleAdsNewAdGroup],
        Field(
            max_length=MAX_NEW_AD_GROUPS,
            description="The draft's ad groups with their keywords. Ads aren't needed.",
        ),
    ] = [],  # noqa: B006 -- pydantic copies defaults
    live_campaign: Annotated[
        GoogleAdsCampaignReference | None,
        Field(description="An existing Search campaign to forecast, in place of a draft."),
    ] = None,
    variants: Annotated[
        list[GoogleAdsForecastVariant],
        Field(
            max_length=MAX_FORECAST_VARIANTS,
            description="Up to 3 budgets or biddings to compare. None forecasts it as it is.",
        ),
    ] = [],  # noqa: B006 -- pydantic copies defaults
    languages: Annotated[
        list[_Key],
        Field(
            max_length=MAX_FORECAST_LANGUAGES,
            description="For a draft: language keys from google_ads_search_targeting.",
        ),
    ] = [],  # noqa: B006 -- pydantic copies defaults
    locations: Annotated[
        list[_Key],
        Field(
            max_length=MAX_FORECAST_LOCATIONS,
            description=(
                "For a live campaign: location keys from google_ads_search_targeting to forecast "
                "in place of its own, such as places that cover its radius."
            ),
        ),
    ] = [],  # noqa: B006 -- pydantic copies defaults
    start_date: Annotated[
        date | None, Field(description="First day, after today. Default: tomorrow.")
    ] = None,
    end_date: Annotated[
        date | None,
        Field(description="Last day, within a year from today. Default: 30 days in all."),
    ] = None,
) -> dict[str, Any]:
    if (campaign is None) == (live_campaign is None) or (live_campaign and ad_groups):
        raise ModelRetry(_ONE_SOURCE)
    if campaign is not None and not any(group.keywords for group in ad_groups):
        raise ModelRetry("Give the draft at least one ad group with keywords.")
    if live_campaign is not None and languages:
        raise ModelRetry("Leave languages out: a live campaign is forecast in its own languages.")
    if campaign is not None and locations:
        raise ModelRetry("Leave locations out: a draft's places are in campaign.locations.")
    entry = planning_entry(
        ctx, {live_campaign.customer_id} if live_campaign else set(), what="campaigns"
    )
    start, end = _period(account_facts(entry).today(), start_date, end_date)

    async def operation(entry: ResolvedContextEntry) -> Any:
        async def execute() -> IntegrationAuditOutcome:
            client = await google_ads_client(ctx, entry)
            routing = {
                "customer_id": entry.external_id,
                "login_customer_id": login_customer_id(entry),
            }
            if live_campaign is not None:
                plan = await live_plan(client, routing, live_campaign, locations)
            else:
                plan = await draft_plan(client, routing, campaign, ad_groups, languages)
            runs = [forecast_run(plan, item) for item in variants or [GoogleAdsForecastVariant()]]
            data = {
                "account_id": entry.external_id,
                "currency": account_facts(entry).currency,
                "campaign_id": plan.campaign_id,
                "campaign_name": plan.name,
                "ad_group_count": len(plan.ad_groups),
                "keyword_count": sum(len(group) for group in plan.ad_groups),
                "locations": list(plan.location_names),
                "location_count": len(plan.locations),
                "languages": list(plan.language_names),
                "language_count": len(plan.languages),
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "forecasts": await _forecasts(client, routing, plan, runs, start, end),
                "not_counted": sorted(plan.gaps.union(*(run.gaps for run in runs))),
            }
            return IntegrationAuditOutcome(
                data, operation_detail=_audit_detail(entry.external_id, data)
            )

        return await run_audited_integration_operation(
            ctx, entry, tool_name=_TOOL, operation="forecast_keywords", execute=execute
        )

    results = await run_context_scope(
        ctx, binding=GOOGLE_ADS_BINDING, provider_scope_id=entry.external_id, operation=operation
    )
    return {"results": serialize_fan_out_results(results)}


def _period(today: date, start: date | None, end: date | None) -> tuple[date, date]:
    """Fills in the dates, refusing a period Google doesn't forecast."""
    start = start or today + timedelta(days=1)
    latest = today + timedelta(days=_MAX_DAYS_AHEAD)
    end = end or min(start + timedelta(days=_DEFAULT_DAYS - 1), latest)
    if start <= today:
        raise ModelRetry("Google forecasts future dates only. Start tomorrow or later.")
    if end < start:
        raise ModelRetry("The end date must be on or after the start date.")
    if end > latest:
        raise ModelRetry("Google forecasts up to a year from today. Choose an earlier end date.")
    return start, end


async def _forecasts(
    client: GoogleAdsClient,
    routing: dict[str, str],
    plan: ForecastPlan,
    runs: Sequence[ForecastRun],
    start: date,
    end: date,
) -> list[dict[str, Any]]:
    """Forecasts each variant in turn, because Google takes about one request a second.

    A variant Google refuses carries its reason beside the others; when Google refuses them all,
    the call fails with the last reason.
    """
    forecasts: list[dict[str, Any]] = []
    refusal: GoogleAdsRequestRejectedError | None = None
    for run in runs:
        try:
            metrics = await generate_keyword_forecast(
                client,
                **routing,
                ad_groups=plan.ad_groups,
                locations=plan.locations,
                languages=plan.languages,
                bidding=run.request(),
                start_date=start,
                end_date=end,
            )
        except GoogleAdsRequestRejectedError as exc:
            refusal = exc
            forecasts.append({**run.result(), "problem": exc.user_message})
            continue
        forecasts.append({**run.result(), **_metrics(metrics)})
    if refusal is not None and all("problem" in item for item in forecasts):
        raise refusal
    return forecasts


def _metrics(metrics: ForecastMetrics) -> dict[str, Any]:
    return {
        "clicks": metrics.clicks,
        "average_cpc": _money(metrics.average_cpc_micros),
        "cost": _money(metrics.cost_micros),
        "conversions": metrics.conversions,
        "cost_per_conversion": _money(metrics.average_cpa_micros),
    }


def _money(micros: int | None) -> str | None:
    return None if micros is None else micros_to_money(micros)


def _audit_detail(account_id: str, data: dict[str, Any]):
    """Records what was forecast in counts, without names or keyword text."""
    return terminal_applied_operation_detail(
        PendingIntegrationOperationDetail(
            target=IntegrationOperationTarget(entity_type="customer", external_id=account_id),
            intent_groups=[
                IntegrationOperationIntentGroup(
                    key="keyword_forecast",
                    action="read",
                    entity_type="customer",
                    items=[
                        IntegrationOperationIntent(
                            fields={
                                "campaign_id": data["campaign_id"] or "draft",
                                "ad_group_count": data["ad_group_count"],
                                "keyword_count": data["keyword_count"],
                                "variant_count": len(data["forecasts"]),
                            }
                        )
                    ],
                )
            ],
        )
    )


DEFINITION = RuntimeToolDefinition(
    name=_TOOL,
    function=google_ads_forecast_keywords,
    description=(
        "Forecast what a Google Ads Search campaign would deliver over a future period, with "
        "Google's Keyword Planner. Give a draft (campaign and ad_groups exactly as "
        "google_ads_create_campaign takes them, so the same draft can then be created), or "
        "live_campaign for an existing Search campaign, which is read from Google. variants "
        "compares up to 3 settings side by side: each takes a daily_budget, a bidding, or both, "
        "and keeps the rest; list the campaign's own budget as a variant to compare against it. "
        "bidding is MANUAL_CPC with max_cpc, MAXIMIZE_CLICKS with optional max_cpc, or "
        "MAXIMIZE_CONVERSIONS; Google can't forecast other strategies. Results are totals for "
        "the whole period: cost and average CPC, clicks only for MANUAL_CPC and "
        "MAXIMIZE_CLICKS, and conversions only for MAXIMIZE_CONVERSIONS, so compare budgets "
        "under one strategy. Google gives no impressions and no figures per ad group or keyword. "
        "not_counted lists what the forecast leaves out of this campaign, such as negative "
        "keywords or a target CPA; keyword_bids means one typical click bid stands in for "
        "different bids. A live campaign that targets only a radius needs locations: ask the "
        "person which places it covers. A budget that is shared or a total needs a daily_budget in every "
        "variant. These are Google's estimates; present them as estimates, never as commitments. "
        "A draft is forecast in the first selected client account."
    ),
    provider="google_ads",
    label="Forecast Google Ads Keywords",
    takes_ctx=True,
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    timeout=90,
    output_model=GoogleAdsKeywordForecastOutput,
    max_public_result_chars=settings.AGENT_STRUCTURED_RESULT_MAX_CHARS,
    integration_binding=GOOGLE_ADS_BINDING,
    availability_check=google_ads_available,
    presentation=ToolPresentation(
        icon="google_ads",
        running_label="Forecasting Google Ads Keywords",
        completed_label="Forecast Google Ads Keywords",
        failed_label="Couldn't Forecast Google Ads Keywords",
        arg_fields=(
            ToolFieldPresentation(key="start_date", label="From"),
            ToolFieldPresentation(key="end_date", label="To"),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
