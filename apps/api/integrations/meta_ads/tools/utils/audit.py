# apps/api/integrations/meta_ads/tools/utils/audit.py

"""Counts and request parameters for Meta read audit evidence."""

import time
from typing import Any

from services.audit_events import (
    IntegrationOperationIntent,
    IntegrationOperationIntentGroup,
    IntegrationOperationTarget,
    PendingIntegrationOperationDetail,
    TerminalIntegrationOperationDetail,
    terminal_applied_operation_detail,
    terminal_failed_operation_detail,
)

from ...operations.run_insights import ReportProgress
from ...operations.targeting import MetaAdsTargeting
from ..schemas.activities import MetaAdsActivitiesData, MetaAdsActivitiesInput
from ..schemas.assets import MetaAdsAssetKind, MetaAdsAssetsData
from ..schemas.conversions import MetaAdsConversionsData
from ..schemas.delivery_check import MetaAdsDeliveryData
from ..schemas.details import MetaAdsDetailsData, MetaAdsDetailsInput
from ..schemas.insights import MetaAdsInsightsData, MetaAdsInsightsInput
from ..schemas.objects import DEFAULT_STATUSES, MetaAdsObjectsData, MetaAdsObjectsInput
from ..schemas.recommendations import MetaAdsRecommendationsData
from ..schemas.targeting import (
    MetaAdsAudienceEstimateData,
    MetaAdsTargetingKind,
    MetaAdsTargetingSearchData,
)


def _read_audit_detail(
    account_id: str, key: str, fields: dict[str, Any]
) -> TerminalIntegrationOperationDetail:
    """Builds read evidence from caller-selected counts and request parameters."""
    return terminal_applied_operation_detail(_read_request(account_id, key, fields))


def _read_request(
    account_id: str, key: str, fields: dict[str, Any]
) -> PendingIntegrationOperationDetail:
    return PendingIntegrationOperationDetail(
        target=IntegrationOperationTarget(entity_type="ad_account", external_id=account_id),
        intent_groups=[
            IntegrationOperationIntentGroup(
                key=key,
                action="read",
                entity_type="ad_account",
                items=[IntegrationOperationIntent(fields=fields)],
            )
        ],
    )


def accounts_audit_detail(account_id: str) -> TerminalIntegrationOperationDetail:
    return _read_audit_detail(account_id, "accounts", {"account_count": 1})


def activities_audit_detail(
    account_id: str, request: MetaAdsActivitiesInput, result: MetaAdsActivitiesData
) -> TerminalIntegrationOperationDetail:
    return _read_audit_detail(
        account_id,
        "activities",
        {
            "since": request.since.isoformat(),
            "until": request.until.isoformat(),
            "object_id_count": len(request.object_ids or ()),
            "event_count": result.event_count,
        },
    )


def delivery_audit_detail(
    account_id: str, campaign_count: int, result: MetaAdsDeliveryData
) -> TerminalIntegrationOperationDetail:
    return _read_audit_detail(
        account_id,
        "delivery",
        {
            "campaign_id_count": campaign_count,
            "object_count": result.object_count,
            "problem_count": result.problem_count,
        },
    )


def details_audit_detail(
    account_id: str, request: MetaAdsDetailsInput, result: MetaAdsDetailsData
) -> TerminalIntegrationOperationDetail:
    return _read_audit_detail(
        account_id,
        "details",
        {
            "object_type": request.object_type,
            "object_ids": request.object_ids,
            "object_count": len(result.objects),
        },
    )


def recommendations_audit_detail(
    account_id: str, adset_count: int, result: MetaAdsRecommendationsData
) -> TerminalIntegrationOperationDetail:
    return _read_audit_detail(
        account_id,
        "recommendations",
        {
            "adset_id_count": adset_count,
            "recommendation_count": result.recommendation_count,
            "score_read": result.opportunity_score is not None,
        },
    )


def assets_audit_detail(
    account_id: str, kinds: tuple[MetaAdsAssetKind, ...], result: MetaAdsAssetsData
) -> TerminalIntegrationOperationDetail:
    fields: dict[str, Any] = {"kinds": list(kinds)}
    for kind in kinds:
        fields[f"{kind}_count"] = len(getattr(result, kind))
    return _read_audit_detail(account_id, "assets", fields)


def targeting_search_audit_detail(
    account_id: str, kind: MetaAdsTargetingKind, result: MetaAdsTargetingSearchData
) -> TerminalIntegrationOperationDetail:
    """Returns the kind and count without the agent's search text."""
    return _read_audit_detail(
        account_id, "targeting_search", {"kind": kind, "option_count": len(result.options)}
    )


def audience_estimate_audit_detail(
    account_id: str, targeting: MetaAdsTargeting, result: MetaAdsAudienceEstimateData
) -> TerminalIntegrationOperationDetail:
    return _read_audit_detail(
        account_id,
        "audience_estimate",
        {
            "location_count": len(targeting.locations),
            "detailed_group_count": len(targeting.detailed),
            "audience_count": len(targeting.audiences) + len(targeting.excluded_audiences),
            "advantage_audience": targeting.advantage_audience,
            "estimated": result.users_upper_bound is not None,
        },
    )


def conversions_audit_detail(
    account_id: str, result: MetaAdsConversionsData
) -> TerminalIntegrationOperationDetail:
    events = sum(item.kind == "custom_event" for item in result.conversions)
    return _read_audit_detail(
        account_id,
        "conversions",
        {"conversion_count": result.conversion_count, "custom_event_count": events},
    )


def objects_audit_detail(
    account_id: str, request: MetaAdsObjectsInput, result: MetaAdsObjectsData
) -> TerminalIntegrationOperationDetail:
    return _read_audit_detail(
        account_id,
        "objects",
        {
            "object_type": request.object_type,
            "statuses": request.statuses or DEFAULT_STATUSES[request.object_type],
            "object_count": result.object_count,
        },
    )


def insights_audit_detail(
    account_id: str, request: MetaAdsInsightsInput, result: MetaAdsInsightsData
) -> TerminalIntegrationOperationDetail:
    """Returns report parameters and counts without advertiser-authored text."""
    return _read_audit_detail(
        account_id,
        "insights",
        {**_insights_request(request), "mode": result.mode, "row_count": result.row_count},
    )


def insights_failure_detail(
    account_id: str,
    request: MetaAdsInsightsInput,
    progress: ReportProgress,
    *,
    limit_seconds: float,
    error_code: str,
) -> TerminalIntegrationOperationDetail:
    """Records the step that stopped a report, and the time it took against its limits."""
    step = {
        "phase": progress.phase,
        "phase_elapsed_ms": int((time.monotonic() - progress.started) * 1000),
        "phase_limit_seconds": progress.limit_seconds,
        "account_limit_seconds": round(max(0.0, limit_seconds), 1),
    }
    return terminal_failed_operation_detail(
        _read_request(account_id, "insights", {**_insights_request(request), **step}),
        action="read",
        ambiguous=False,
        error_code=error_code[:100],
    )


def _insights_request(request: MetaAdsInsightsInput) -> dict[str, Any]:
    return {
        "level": request.level,
        "since": str(request.since),
        "until": str(request.until),
        "field_count": len(request.fields),
        "breakdowns": list(request.breakdowns),
        "attribution_mode": "explicit" if request.attribution_windows else "unified",
    }
