# apps/api/integrations/meta_ads/operations/list_recommendations.py

"""Read an ad account's opportunity score and Meta's recommendations, routed to Praxis tools."""

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import ValidationError

from core.exceptions.integration import IntegrationValidationError
from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.http import IntegrationRequestPolicy
from services.integrations.report_results import ReportResultBudget, report_result_max_bytes

from ..client import MetaAdsClient, ad_account_path
from ..throttle import ensure_account_available
from ..tools.schemas.objects import MetaAdsObject
from ..tools.schemas.recommendations import (
    RECOMMENDATION_MAX_OBJECTS,
    RECOMMENDATIONS_MAX,
    MetaAdsRecommendation,
    MetaAdsRecommendationLevel,
    MetaAdsRecommendationObject,
    MetaAdsRecommendationsData,
    MetaAdsScoreDay,
)
from .create_ad_set import LEGACY_ADVANTAGE_TYPES
from .list_objects import read_objects_by_id
from .paging import read_pages
from .recommendation_types import AD_SET_ADVICE, recommendation_type
from .values import https_url, invalid_response, iso_datetime, squashed_text

_OPERATION = "list_recommendations"
_HISTORY_DAYS = 14
_MAX_LIFT = 200
_MAX_BODY = 600
_MAX_OBJECT_IDS = 200
_LEVELS: tuple[MetaAdsRecommendationLevel, ...] = ("campaign", "adset", "ad")

type _Found = dict[str, tuple[MetaAdsRecommendationLevel, MetaAdsObject]]


async def list_recommendations(
    client: MetaAdsClient,
    *,
    account_id: str,
    currency: str,
    adset_ids: Sequence[str] = (),
    include_guidance: bool = False,
    today: date | None = None,
    max_response_bytes: int | None = None,
) -> MetaAdsRecommendationsData:
    budget = ReportResultBudget(
        "meta_ads",
        _OPERATION,
        maximum=max_response_bytes if max_response_bytes is not None else report_result_max_bytes(),
    )
    account = await _get(client, account_id, "", {"fields": "opportunity_score"}, budget)
    # Meta's history lags by up to two days and refuses today, so it ends yesterday.
    until = (today or datetime.now(UTC).date()) - timedelta(days=1)
    history = await _get(
        client,
        account_id,
        "/opportunity_score_history",
        {
            "from_date": (until - timedelta(days=_HISTORY_DAYS - 1)).isoformat(),
            "to_date": until.isoformat(),
        },
        budget,
    )
    listed = await _get(client, account_id, "/recommendations", {}, budget)
    stages = {"mid_flight_recommendation", *(("pre_create_guidance",) if include_guidance else ())}
    raw = [item for item in _recommendations(listed) if item.get("recommendation_stage") in stages]
    ad_sets = await _read_ad_sets(client, account_id, adset_ids, budget) if adset_ids else []
    raw.extend(_ad_set_advice(ad_sets))
    found = await _resolve(client, account_id, currency, raw)
    if adset_ids:
        raw = [item for item in raw if _touches(item, ad_sets, found)]
    try:
        recommendations = [
            recommendation
            for item in raw
            if (recommendation := _recommendation(item, found)) is not None
        ]
        return MetaAdsRecommendationsData(
            opportunity_score=_score(account.get("opportunity_score")),
            score_history=_history(history),
            recommendations=recommendations[:RECOMMENDATIONS_MAX],
            recommendation_count=min(len(recommendations), RECOMMENDATIONS_MAX),
            truncated=len(recommendations) > RECOMMENDATIONS_MAX,
        )
    except ValidationError:
        raise invalid_response(
            "Meta Ads returned invalid recommendations.", operation=_OPERATION
        ) from None


async def _get(
    client: MetaAdsClient,
    account_id: str,
    edge: str,
    params: dict[str, Any],
    budget: ReportResultBudget,
) -> dict[str, Any]:
    ensure_account_available(account_id, operation=_OPERATION)
    payload = await client.graph_get(
        f"{ad_account_path(account_id)}{edge}",
        params=params,
        operation=_OPERATION,
        policy=IntegrationRequestPolicy.READ,
        max_response_bytes=budget.remaining,
        usage_account_id=account_id,
    )
    budget.add(payload)
    return payload


def _recommendations(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Meta nests the list under `data`; a list at the top is read too."""
    groups = payload.get("data")
    sources = (
        [item for item in groups if isinstance(item, dict)] if isinstance(groups, list) else []
    )
    lists = [source.get("recommendations") for source in [payload, *sources]]
    return [
        item
        for found in lists
        if isinstance(found, list)
        for item in found
        if isinstance(item, dict)
    ]


async def _read_ad_sets(
    client: MetaAdsClient, account_id: str, adset_ids: Sequence[str], budget: ReportResultBudget
) -> list[dict[str, Any]]:
    """Reads the ad sets through the account's own edge, so another account's IDs drop out."""
    rows, _ = await read_pages(
        client,
        path=f"{ad_account_path(account_id)}/adsets",
        account_id=account_id,
        params={
            "fields": "id,campaign_id,recommendations",
            "filtering": json.dumps([{"field": "id", "operator": "IN", "value": list(adset_ids)}]),
        },
        limit=len(adset_ids),
        budget=budget,
        operation=_OPERATION,
    )
    return rows


def _touches(raw: dict[str, Any], ad_sets: list[dict[str, Any]], found: _Found) -> bool:
    """Keeps recommendations on the ad sets, their ads, or the campaigns above them."""
    wanted = {str(row.get("id")) for row in ad_sets}
    campaigns = {str(row.get("campaign_id")) for row in ad_sets}
    for object_id in _object_ids(raw):
        if object_id in wanted or object_id in campaigns:
            return True
        if object_id in found and found[object_id][1].adset_id in wanted:
            return True
    return False


def _ad_set_advice(ad_sets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The ad sets' own `recommendations` have no type, so each becomes advice."""
    advice: list[dict[str, Any]] = []
    for row in ad_sets:
        entries = row.get("recommendations")
        for entry in entries[:5] if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            texts = [squashed_text(entry.get(key), _MAX_BODY) for key in ("title", "message")]
            advice.append(
                {
                    "type": AD_SET_ADVICE,
                    "object_ids": [row.get("id")],
                    "recommendation_content": {"body": ": ".join(text for text in texts if text)},
                }
            )
    return advice


async def _resolve(
    client: MetaAdsClient, account_id: str, currency: str, raw: list[dict[str, Any]]
) -> _Found:
    """Finds each object in this account's own edges, then the campaigns above ad sets and ads."""
    ids = list(dict.fromkeys(object_id for item in raw for object_id in _object_ids(item)))
    found: _Found = {}
    for level in _LEVELS:
        remaining = [object_id for object_id in ids[:_MAX_OBJECT_IDS] if object_id not in found]
        if not remaining:
            break
        objects = await read_objects_by_id(
            client,
            account_id=account_id,
            object_type=level,
            object_ids=remaining,
            currency=currency,
        )
        found.update((object_id, (level, item)) for object_id, item in objects.items())
    parents = {
        item.campaign_id
        for level, item in found.values()
        if level != "campaign" and item.campaign_id and item.campaign_id not in found
    }
    if parents:
        campaigns = await read_objects_by_id(
            client,
            account_id=account_id,
            object_type="campaign",
            object_ids=sorted(parents),
            currency=currency,
        )
        found.update((object_id, ("campaign", item)) for object_id, item in campaigns.items())
    return found


def _object_ids(raw: dict[str, Any]) -> list[str]:
    ids = raw.get("object_ids")
    if not isinstance(ids, list):
        return []
    return [str(item) for item in ids if isinstance(item, (str, int)) and str(item).isdigit()][
        :RECOMMENDATION_MAX_OBJECTS
    ]


def _recommendation(raw: dict[str, Any], found: _Found) -> MetaAdsRecommendation | None:
    kind = squashed_text(raw.get("type"), 128) or "UNKNOWN"
    route, tool, title = recommendation_type(kind)
    requested = _object_ids(raw)
    # Objects the account's own edges don't list are dropped, with the recommendation if none remain.
    resolved = [found[object_id] for object_id in requested if object_id in found]
    if requested and not resolved:
        return None
    if any(_legacy(item, found) for _, item in resolved):
        route, tool = "ads_manager", None
    content = raw.get("recommendation_content")
    content = content if isinstance(content, dict) else {}
    source = squashed_text(raw.get("recommendation_signature"), 128) or kind
    return MetaAdsRecommendation(
        type=kind,
        title=title,
        stage=squashed_text(raw.get("recommendation_stage"), 64),
        route=route,
        tool=tool,
        objects=[
            MetaAdsRecommendationObject(
                level=level, id=item.id, name=item.name, campaign_id=item.campaign_id
            )
            for level, item in resolved
        ],
        target_ids=_targets(route, resolved),
        score_points=_score(content.get("opportunity_score_lift")),
        lift=_provider_text(content.get("lift_estimate"), _MAX_LIFT, source),
        body=_provider_text(content.get("body"), _MAX_BODY, source),
        ads_manager_url=https_url(raw.get("url"), ("facebook.com",)),
        recommended_at=_time(raw.get("recommendation_time")),
    )


def _legacy(item: MetaAdsObject, found: _Found) -> bool:
    """Meta refuses every update to legacy Advantage+ shopping and app campaigns."""
    parent = found.get(item.campaign_id) if item.campaign_id else None
    campaign = parent[1] if parent else item
    return campaign.smart_promotion_type in LEGACY_ADVANTAGE_TYPES


def _targets(
    route: str, resolved: list[tuple[MetaAdsRecommendationLevel, MetaAdsObject]]
) -> list[str]:
    """Budget changes on ad sets under a campaign budget go through the campaign, as Meta's do."""
    targets = [
        item.campaign_id
        if route == "update_budgets"
        and level == "adset"
        and item.budget is not None
        and item.budget.kind == "campaign"
        and item.campaign_id
        else item.id
        for level, item in resolved
    ]
    return list(dict.fromkeys(targets))


def _provider_text(value: Any, maximum: int, source: str) -> UntrustedNode | None:
    text = squashed_text(value, maximum)
    if text is None:
        return None
    return UntrustedNode(source_kind="meta_recommendation", source_ref=source, content=text)


def _score(value: Any) -> int | None:
    """Meta sends scores as numbers or numeric strings; anything outside 0 to 100 is unknown."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(str(value).strip().lstrip("+"))
    except ValueError:
        return None
    return round(number) if 0 <= number <= 100 else None


def _history(payload: dict[str, Any]) -> list[MetaAdsScoreDay]:
    days: dict[str, int] = {}
    rows = payload.get("data")
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("date"), str):
            continue
        score = _score(row.get("opportunity_score"))
        try:
            day = date.fromisoformat(row["date"]).isoformat()
        except ValueError:
            continue
        if score is not None:
            days[day] = score
    return [MetaAdsScoreDay(date=day, score=days[day]) for day in sorted(days)][-_HISTORY_DAYS:]


def _time(value: Any) -> str | None:
    try:
        return iso_datetime(value, operation=_OPERATION)
    except IntegrationValidationError:
        return None
