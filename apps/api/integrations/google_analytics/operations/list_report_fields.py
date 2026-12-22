# apps/api/integrations/google_analytics/operations/list_report_fields.py

"""List complete report dimensions and metrics for one Analytics property."""

from typing import Any, Literal

from core.exceptions.integration import IntegrationValidationError
from services.integrations.http import IntegrationRequestPolicy
from services.integrations.report_results import report_result_max_bytes

from ..client import GoogleAnalyticsClient

type ReportFieldKind = Literal["dimensions", "metrics", "both"]


async def list_report_fields(
    client: GoogleAnalyticsClient,
    *,
    property_id: str,
    search: str | None,
    kind: ReportFieldKind,
    custom_only: bool,
    limit: int | None,
    max_response_bytes: int | None = None,
) -> dict[str, Any]:
    payload = await client.data_get(
        f"properties/{property_id}/metadata",
        operation="list_report_fields",
        policy=IntegrationRequestPolicy.READ,
        max_response_bytes=(
            max_response_bytes if max_response_bytes is not None else report_result_max_bytes()
        ),
    )
    if not isinstance(payload, dict):
        raise IntegrationValidationError(
            "Google Analytics returned an invalid report metadata response",
            provider_key="google_analytics",
            operation="list_report_fields",
        )
    terms = (search or "").casefold().split()
    dimensions = (
        _fields(payload.get("dimensions"), terms=terms, custom_only=custom_only, metric=False)
        if kind in {"dimensions", "both"}
        else []
    )
    metrics = (
        _fields(payload.get("metrics"), terms=terms, custom_only=custom_only, metric=True)
        if kind in {"metrics", "both"}
        else []
    )
    dimension_count = len(dimensions)
    metric_count = len(metrics)
    return {
        "dimensions": dimensions[:limit],
        "metrics": metrics[:limit],
        "dimension_count": dimension_count,
        "metric_count": metric_count,
        "truncated": limit is not None and (dimension_count > limit or metric_count > limit),
    }


def _fields(raw: Any, *, terms: list[str], custom_only: bool, metric: bool) -> list[dict[str, Any]]:
    values = raw if isinstance(raw, list) else []
    fields: list[dict[str, Any]] = []
    for item in values:
        if not isinstance(item, dict):
            continue
        api_name = str(item.get("apiName", "")).strip()
        ui_name = str(item.get("uiName", "")).strip()
        custom = bool(item.get("customDefinition")) or api_name.startswith(
            ("customEvent:", "customUser:", "customItem:")
        )
        if not api_name or (custom_only and not custom):
            continue
        names = f"{api_name}\n{ui_name}".casefold()
        if terms and not any(term in names for term in terms):
            continue
        value = {
            "api_name": api_name,
            "ui_name": ui_name,
            "description": str(item.get("description", ""))[:300],
            "category": str(item.get("category", "")),
            "custom": custom,
        }
        if metric:
            value["type"] = str(item.get("type", ""))
            blocked_reasons = item.get("blockedReasons", [])
            value["blocked_reasons"] = (
                [str(reason) for reason in blocked_reasons]
                if isinstance(blocked_reasons, list)
                else []
            )
        fields.append(value)
    return fields
