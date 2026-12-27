# apps/api/integrations/google_ads/tools/list_report_fields.py

"""List Google Ads report fields runtime tool."""

from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

from core.exceptions.integration import IntegrationNotFoundError
from core.settings import settings
from integrations.google_ads.client import GOOGLE_ADS_API_VERSION
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.integrations.context.results import (
    IntegrationContextResult,
    serialize_fan_out_results,
)
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)
from services.integrations.report_results import REPORT_RESULT_GUIDANCE

from ..operations.list_report_fields import (
    list_report_fields,
    normalize_report_field_search,
    validate_report_field_limit,
    validate_report_resource,
)
from .schemas import GoogleAdsListReportFieldsOutput
from .utils import (
    GOOGLE_ADS_BINDING,
    RESULTS_FIELD,
    active_google_ads_entries,
    google_ads_available,
    google_ads_client,
)


async def google_ads_list_report_fields(
    ctx: RunContext[RuntimeDeps],
    resource: Annotated[
        str,
        Field(
            min_length=1,
            max_length=128,
            description="GAQL FROM resource name, such as campaign or search_term_view.",
        ),
    ],
    search: Annotated[
        str | None,
        Field(
            max_length=100,
            description=(
                "Optional space-separated terms. A name matches when it contains any term, so "
                "`shared_set keyword` finds shared_criterion.shared_set and "
                "shared_criterion.keyword.text."
            ),
        ),
    ] = None,
    limit: Annotated[
        int | None,
        Field(
            ge=1,
            description="Maximum matching fields, metrics, and segments returned per collection.",
        ),
    ] = None,
) -> dict[str, Any]:
    """Returns report fields and compatibility for one GAQL resource."""
    try:
        normalized_resource = validate_report_resource(resource)
        normalized_search = normalize_report_field_search(search)
        validate_report_field_limit(limit)
    except (TypeError, ValueError) as exc:
        raise ModelRetry(str(exc)) from exc

    entry = active_google_ads_entries(ctx)[0]

    async def execute() -> IntegrationAuditOutcome[dict[str, Any]]:
        client = await google_ads_client(ctx, entry)
        result = await list_report_fields(
            client,
            resource=normalized_resource,
            search=normalized_search,
            limit=limit,
        )
        return IntegrationAuditOutcome(result)

    try:
        data = await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="google_ads_list_report_fields",
            operation="list_report_fields",
            execute=execute,
        )
    except IntegrationNotFoundError as exc:
        raise ModelRetry(
            f"Google Ads has no report resource named {normalized_resource}. Use a GAQL FROM "
            "resource name such as campaign, ad_group, or search_term_view."
        ) from exc

    return {
        "results": serialize_fan_out_results(
            [IntegrationContextResult(entry=entry, status="success", data=data)]
        )
    }


DEFINITION = RuntimeToolDefinition(
    name="google_ads_list_report_fields",
    function=google_ads_list_report_fields,
    description=(
        f"List Google Ads {GOOGLE_ADS_API_VERSION} attributes, compatible metrics, and "
        "compatible segments for one GAQL FROM resource in a single call. `search` terms match "
        "independently. When none match, the full lists are returned and `search_matched` is "
        "false. Fields of any resource in `attribute_resources` (for example shared_set.name "
        "when querying shared_criterion) are selectable too and need no separate lookup. Use "
        "the returned names to construct a query, then call google_ads_run_report to execute "
        "it. Omit limit to retrieve all matching fields, metrics, and segments. "
        "Set limit only for an explicitly requested subset. "
        "Do not confirm fields one at a time afterwards."
    )
    + REPORT_RESULT_GUIDANCE,
    provider="google_ads",
    label="List Google Ads Report Fields",
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    takes_ctx=True,
    default_policy=TOOL_POLICY_AUTO,
    supports_auto=True,
    supports_approval=False,
    timeout=30,
    max_public_result_chars=settings.AGENT_STRUCTURED_RESULT_MAX_CHARS,
    output_model=GoogleAdsListReportFieldsOutput,
    configurable=False,
    auto_mount=True,
    integration_binding=GOOGLE_ADS_BINDING,
    availability_check=google_ads_available,
    presentation=ToolPresentation(
        icon="google_ads",
        running_label="Listing Google Ads Report Fields",
        completed_label="Listed Google Ads Report Fields",
        failed_label="Couldn't List Google Ads Report Fields",
        arg_fields=(
            ToolFieldPresentation(key="resource", label="Resource"),
            ToolFieldPresentation(key="search", label="Search"),
            ToolFieldPresentation(key="limit", label="Limit", format="number"),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
