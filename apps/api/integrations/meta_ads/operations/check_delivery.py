# apps/api/integrations/meta_ads/operations/check_delivery.py

"""Find what stops or limits delivery in an ad account, at every level."""

import json
from collections.abc import Sequence
from typing import Any

from pydantic import ValidationError

from services.integrations.http import IntegrationRequestPolicy
from services.integrations.report_results import ReportResultBudget, report_result_max_bytes

from ..client import MetaAdsClient, ad_account_path
from ..throttle import ensure_account_available
from ..tools.schemas.delivery_check import (
    DELIVERY_CHECK_MAX_OBJECTS,
    MetaAdsDeliveryData,
    MetaAdsDeliveryLevel,
    MetaAdsDeliveryObject,
    MetaAdsDeliveryProblem,
    MetaAdsDeliveryProblemKind,
)
from .ad_review import review_reasons
from .delivery_problems import SEVERITY_ORDER, delivery_problem
from .paging import read_pages
from .values import bounded_string, disable_reason, invalid_response, numeric_value, squashed_text

_OPERATION = "check_delivery"
_ACCOUNT_FIELDS = "account_status,disable_reason,failed_delivery_checks,tos_accepted"
_FIELDS: dict[MetaAdsDeliveryLevel, str] = {
    "campaign": "id,name,status,effective_status,issues_info",
    "adset": "id,name,status,effective_status,campaign_id,issues_info,learning_stage_info",
    "ad": "id,name,status,effective_status,campaign_id,adset_id,issues_info,ad_review_feedback,failed_delivery_checks",
}
_EDGES: dict[MetaAdsDeliveryLevel, str] = {"campaign": "campaigns", "adset": "adsets", "ad": "ads"}
# Objects that are on or that Meta holds back; paused ones are the operator's choice.
_STATUSES: dict[MetaAdsDeliveryLevel, list[str]] = {
    "campaign": ["ACTIVE", "WITH_ISSUES", "IN_PROCESS"],
    "adset": ["ACTIVE", "WITH_ISSUES", "IN_PROCESS", "CAMPAIGN_PAUSED"],
    # Ads held by a paused campaign are left out: their ad set already reports it.
    "ad": [
        "ACTIVE",
        "WITH_ISSUES",
        "IN_PROCESS",
        "ADSET_PAUSED",
        "DISAPPROVED",
        "PENDING_REVIEW",
        "PENDING_BILLING_INFO",
        "PREAPPROVED",
    ],
}
_PARENT_PAUSED = frozenset({"CAMPAIGN_PAUSED", "ADSET_PAUSED"})
_ACCOUNT_STATES: dict[int, MetaAdsDeliveryProblemKind] = {
    2: "account_disabled",
    3: "account_unpaid",
    7: "account_in_review",
    8: "account_unpaid",
    9: "account_grace_period",
    100: "account_closed",
    101: "account_closed",
}
_MAX_PROVIDER_TEXT = 300


async def check_delivery(
    client: MetaAdsClient,
    *,
    account_id: str,
    campaign_ids: Sequence[str] = (),
    max_response_bytes: int | None = None,
) -> MetaAdsDeliveryData:
    budget = ReportResultBudget(
        "meta_ads",
        _OPERATION,
        maximum=max_response_bytes if max_response_bytes is not None else report_result_max_bytes(),
    )
    ensure_account_available(account_id, operation=_OPERATION)
    account = await client.graph_get(
        ad_account_path(account_id),
        params={"fields": _ACCOUNT_FIELDS},
        operation=_OPERATION,
        policy=IntegrationRequestPolicy.READ,
        max_response_bytes=budget.remaining,
        usage_account_id=account_id,
    )
    budget.add(account)
    rows: list[tuple[MetaAdsDeliveryLevel, dict[str, Any]]] = []
    truncated = False
    for level in ("campaign", "adset", "ad"):
        remaining = DELIVERY_CHECK_MAX_OBJECTS - len(rows)
        if remaining == 0:
            truncated = True
            break
        found, more = await read_pages(
            client,
            path=f"{ad_account_path(account_id)}/{_EDGES[level]}",
            account_id=account_id,
            params={
                "fields": _FIELDS[level],
                "filtering": json.dumps(_filters(level, campaign_ids)),
            },
            limit=remaining,
            budget=budget,
            operation=_OPERATION,
            include=_switched_on,
        )
        truncated = truncated or more
        rows.extend((level, row) for row in found)
    try:
        account_problems = _account_problems(account)
        objects = sorted((_object(level, row) for level, row in rows), key=_worst_first)
    except ValidationError:
        raise invalid_response(
            "Meta Ads returned an invalid delivery check.", operation=_OPERATION
        ) from None
    return MetaAdsDeliveryData(
        account_problems=account_problems,
        objects=objects,
        object_count=len(objects),
        problem_count=len(account_problems) + sum(len(item.problems) for item in objects),
        truncated=truncated,
    )


def _filters(level: MetaAdsDeliveryLevel, campaign_ids: Sequence[str]) -> list[dict[str, Any]]:
    filters: list[dict[str, Any]] = [
        {"field": "effective_status", "operator": "IN", "value": _STATUSES[level]}
    ]
    if campaign_ids:
        field = "id" if level == "campaign" else "campaign.id"
        filters.append({"field": field, "operator": "IN", "value": list(campaign_ids)})
    return filters


def _switched_on(row: dict[str, Any]) -> bool:
    """Keeps a parent-paused child only when it's on itself, so the parent is what stops it."""
    return row.get("effective_status") not in _PARENT_PAUSED or row.get("status") == "ACTIVE"


def _account_problems(raw: dict[str, Any]) -> list[MetaAdsDeliveryProblem]:
    problems: list[MetaAdsDeliveryProblem] = []
    code = numeric_value(raw.get("account_status"), operation=_OPERATION, count=True)
    if kind := _ACCOUNT_STATES.get(int(code or 0)):
        reason = disable_reason(raw.get("disable_reason")) if kind == "account_disabled" else None
        problems.append(delivery_problem(kind, [reason] if reason else ()))
    problems.extend(_failed_checks(raw))
    terms = raw.get("tos_accepted")
    # Without the field, acceptance is unknown rather than missing.
    if isinstance(terms, dict) and terms.get("custom_audience_tos") != 1:
        problems.append(delivery_problem("audience_terms"))
    return problems[:12]


def _object(level: MetaAdsDeliveryLevel, raw: dict[str, Any]) -> MetaAdsDeliveryObject:
    effective = bounded_string(raw.get("effective_status"), operation=_OPERATION)
    problems: list[MetaAdsDeliveryProblem] = []
    if level == "adset":
        if effective == "CAMPAIGN_PAUSED":
            problems.append(delivery_problem("campaign_off"))
        learning = raw.get("learning_stage_info")
        status = learning.get("status") if isinstance(learning, dict) else None
        if status == "FAIL":
            problems.append(delivery_problem("learning_limited"))
        elif status == "LEARNING":
            problems.append(delivery_problem("learning"))
    if level == "ad":
        problems.extend(_ad_problems(raw, effective))
    problems.extend(_issues(raw))
    return MetaAdsDeliveryObject(
        level=level,
        id=raw.get("id"),
        name=bounded_string(raw.get("name"), operation=_OPERATION),
        status=bounded_string(raw.get("status"), operation=_OPERATION),
        effective_status=effective,
        campaign_id=raw.get("campaign_id"),
        adset_id=raw.get("adset_id"),
        problems=sorted(problems, key=lambda item: SEVERITY_ORDER[item.severity])[:12],
    )


def _ad_problems(raw: dict[str, Any], effective: str | None) -> list[MetaAdsDeliveryProblem]:
    problems: list[MetaAdsDeliveryProblem] = []
    if effective == "ADSET_PAUSED":
        problems.append(delivery_problem("ad_set_off"))
    rejected = review_reasons(raw, ("global",))
    if effective == "DISAPPROVED" or rejected:
        problems.append(delivery_problem("rejected", rejected))
    elif placements := review_reasons(raw, ("placement_specific",)):
        problems.append(delivery_problem("rejected_placements", placements))
    if effective in ("PENDING_REVIEW", "IN_PROCESS"):
        problems.append(delivery_problem("in_review"))
    if effective == "PENDING_BILLING_INFO":
        problems.append(delivery_problem("pending_billing"))
    problems.extend(_failed_checks(raw))
    return problems


def _issues(raw: dict[str, Any]) -> list[MetaAdsDeliveryProblem]:
    """Meta's own issues; a hard error stops delivery, anything else limits it."""
    issues = raw.get("issues_info")
    if not isinstance(issues, list):
        return []
    return [
        delivery_problem(
            "meta_issue",
            _texts(issue, "error_summary", "error_message"),
            severity="blocks" if issue.get("error_type") == "HARD_ERROR" else "limits",
        )
        for issue in issues
        if isinstance(issue, dict)
    ][:5]


def _failed_checks(raw: dict[str, Any]) -> list[MetaAdsDeliveryProblem]:
    checks = raw.get("failed_delivery_checks")
    if not isinstance(checks, list):
        return []
    return [
        delivery_problem("failed_check", _texts(check, "summary", "description"))
        for check in checks
        if isinstance(check, dict)
    ][:5]


def _texts(raw: dict[str, Any], *keys: str) -> list[str]:
    texts = [squashed_text(raw.get(key), _MAX_PROVIDER_TEXT) for key in keys]
    return list(dict.fromkeys(text for text in texts if text))


def _worst_first(item: MetaAdsDeliveryObject) -> int:
    return min((SEVERITY_ORDER[problem.severity] for problem in item.problems), default=3)
