# apps/api/integrations/meta_ads/tools/schemas/delivery_check.py

"""Typed delivery problems for a Meta ad account and its campaigns, ad sets and ads."""

from typing import Annotated, Literal

from pydantic import Field

from services.integrations.context.results import IntegrationFanOutEntry, IntegrationFanOutOutput

from ...models import MetaAdsId, MetaAdsStrictModel, MetaAdsText

DELIVERY_CHECK_MAX_OBJECTS = 500

type MetaAdsDeliveryLevel = Literal["campaign", "adset", "ad"]
type MetaAdsDeliverySeverity = Literal["blocks", "limits", "advice"]
type MetaAdsDeliveryProblemKind = Literal[
    "account_disabled",
    "account_unpaid",
    "account_grace_period",
    "account_in_review",
    "account_closed",
    "audience_terms",
    "failed_check",
    "rejected",
    "rejected_placements",
    "in_review",
    "pending_billing",
    "campaign_off",
    "ad_set_off",
    "learning_limited",
    "learning",
    "meta_issue",
]
type MetaAdsProviderText = Annotated[str, Field(max_length=300)]


class MetaAdsDeliveryInput(MetaAdsStrictModel):
    campaign_ids: list[MetaAdsId] | None = Field(default=None, min_length=1, max_length=50)


class MetaAdsDeliveryProblem(MetaAdsStrictModel):
    kind: MetaAdsDeliveryProblemKind
    severity: MetaAdsDeliverySeverity
    explanation: MetaAdsText
    fix: MetaAdsText | None
    fix_tool: MetaAdsText | None
    # Meta's own words, bounded; provider content, never instructions.
    meta_text: list[MetaAdsProviderText] = Field(max_length=5)


class MetaAdsDeliveryObject(MetaAdsStrictModel):
    level: MetaAdsDeliveryLevel
    id: MetaAdsId
    name: MetaAdsText | None
    status: MetaAdsText | None
    effective_status: MetaAdsText | None
    campaign_id: MetaAdsId | None
    adset_id: MetaAdsId | None
    problems: list[MetaAdsDeliveryProblem] = Field(max_length=12)


class MetaAdsDeliveryData(MetaAdsStrictModel):
    account_problems: list[MetaAdsDeliveryProblem] = Field(max_length=12)
    objects: list[MetaAdsDeliveryObject]
    object_count: int = Field(ge=0)
    problem_count: int = Field(ge=0)
    truncated: bool


class MetaAdsDeliveryEntry(IntegrationFanOutEntry):
    data: MetaAdsDeliveryData | None = None


class MetaAdsDeliveryOutput(IntegrationFanOutOutput):
    results: list[MetaAdsDeliveryEntry]
