# apps/api/integrations/meta_ads/tools/schemas/objects.py

"""Bounded filters and typed Meta advertising objects."""

from typing import Annotated, Literal, get_args

from pydantic import Field, model_validator

from services.integrations.context.results import IntegrationFanOutEntry, IntegrationFanOutOutput

from ...models import (
    MetaAdsId,
    MetaAdsMoney,
    MetaAdsObjectBudget,
    MetaAdsPlacements,
    MetaAdsPromotedObject,
    MetaAdsStrictModel,
    MetaAdsText,
)
from .delivery import MetaAdsAdSchedule, MetaAdsAttribution, MetaAdsFrequencyCap

type MetaAdsObjectType = Literal["campaign", "adset", "ad"]
type MetaAdsReviewState = Literal["in_review", "approved", "rejected", "with_issues", "unknown"]
type MetaAdsCampaignStatus = Literal[
    "ACTIVE", "PAUSED", "ARCHIVED", "DELETED", "IN_PROCESS", "WITH_ISSUES"
]
type MetaAdsAdsetStatus = Literal[
    "ACTIVE", "PAUSED", "ARCHIVED", "DELETED", "IN_PROCESS", "WITH_ISSUES", "CAMPAIGN_PAUSED"
]
type MetaAdsAdStatus = Literal[
    "ACTIVE",
    "PAUSED",
    "ARCHIVED",
    "DELETED",
    "IN_PROCESS",
    "WITH_ISSUES",
    "CAMPAIGN_PAUSED",
    "ADSET_PAUSED",
    "DISAPPROVED",
    "PENDING_BILLING_INFO",
    "PENDING_REVIEW",
    "PREAPPROVED",
]

# Archived and deleted objects can't be turned on, paused, or added to.
CLOSED_STATUSES = frozenset({"ARCHIVED", "DELETED"})
OBJECT_STATUSES = {
    "campaign": get_args(MetaAdsCampaignStatus.__value__),
    "adset": get_args(MetaAdsAdsetStatus.__value__),
    "ad": get_args(MetaAdsAdStatus.__value__),
}
# Ads in review or held by a paused parent still count, so only deleted ones are left out.
UNDELETED_AD_STATUSES = [status for status in OBJECT_STATUSES["ad"] if status != "DELETED"]
# A new object reads IN_PROCESS until Meta finishes it, so the default hides only closed ones.
DEFAULT_STATUSES = {
    kind: [status for status in statuses if status not in CLOSED_STATUSES]
    for kind, statuses in OBJECT_STATUSES.items()
}


class MetaAdsObjectsInput(MetaAdsStrictModel):
    object_type: MetaAdsObjectType
    statuses: list[MetaAdsAdStatus] | None = Field(default=None, min_length=1, max_length=12)
    campaign_ids: list[MetaAdsId] | None = Field(default=None, min_length=1, max_length=50)
    adset_ids: list[MetaAdsId] | None = Field(default=None, min_length=1, max_length=50)
    name_contains: str | None = Field(default=None, min_length=1, max_length=512)
    limit: int = Field(default=100, strict=True, ge=1, le=500)

    @model_validator(mode="after")
    def validate_filters(self) -> "MetaAdsObjectsInput":
        allowed = OBJECT_STATUSES[self.object_type]
        if unsupported := [item for item in self.statuses or () if item not in allowed]:
            raise ValueError(
                f"A {self.object_type} can't have status {', '.join(unsupported)}. "
                f"Use only {', '.join(allowed)}."
            )
        if self.campaign_ids and self.object_type == "campaign":
            raise ValueError("campaign_ids only filters ad sets and ads.")
        if self.adset_ids and self.object_type != "ad":
            raise ValueError("adset_ids only filters ads.")
        return self


class MetaAdsObject(MetaAdsStrictModel):
    id: MetaAdsId
    name: MetaAdsText | None
    status: MetaAdsText | None
    effective_status: MetaAdsText | None
    objective: MetaAdsText | None
    optimization_goal: MetaAdsText | None
    bid_strategy: MetaAdsText | None
    budget: MetaAdsObjectBudget | None
    bid_amount: MetaAdsMoney | None
    start_time: MetaAdsText | None
    end_time: MetaAdsText | None
    campaign_id: MetaAdsId | None
    adset_id: MetaAdsId | None
    destination_type: MetaAdsText | None = None
    promoted_object: MetaAdsPromotedObject | None = None
    placements: MetaAdsPlacements | None = None
    is_dynamic_creative: bool | None = None
    # Campaigns, and ad sets from their campaign: categories such as HOUSING, or NONE.
    special_ad_categories: list[MetaAdsText] | None = Field(default=None, max_length=8)
    # Campaigns only: whether ad sets may share up to 20% of their own budgets.
    share_between_ad_sets: bool | None = None
    # Ad sets only: return goal as a ratio, spend controls under a campaign budget (null for
    # none), EU payer and beneficiary, learning phase, and the countries the ad set reaches.
    min_roas: MetaAdsText | None = None
    min_daily_spend: MetaAdsMoney | None = None
    max_daily_spend: MetaAdsMoney | None = None
    min_lifetime_spend: MetaAdsMoney | None = None
    max_lifetime_spend: MetaAdsMoney | None = None
    eu_payer: MetaAdsText | None = None
    eu_beneficiary: MetaAdsText | None = None
    learning_status: MetaAdsText | None = None
    countries: list[Annotated[str, Field(pattern=r"^[A-Z]{2}$")]] | None = Field(
        default=None, max_length=300
    )
    # Ad sets only, null for Meta's default or none: attribution windows, frequency cap, and
    # ad scheduling.
    attribution: MetaAdsAttribution | None = None
    frequency_cap: MetaAdsFrequencyCap | None = None
    ad_schedule: MetaAdsAdSchedule | None = None
    # Campaigns only: the lifetime spending limit, null for none.
    spend_limit: MetaAdsMoney | None = None
    # Campaigns only: set for legacy Advantage+ shopping and app campaigns.
    smart_promotion_type: MetaAdsText | None = None
    # Campaigns only: Meta's Advantage+ state, such as ADVANTAGE_PLUS_SALES, or DISABLED.
    advantage_state: MetaAdsText | None = None
    # Ads only: start_time and end_time are the ad's own schedule, null when it follows its ad
    # set's. Why Meta's review rejected the ad, what stops it delivering, and its creative.
    review_reasons: list[MetaAdsText] | None = Field(default=None, max_length=5)
    issues: list[MetaAdsText] | None = Field(default=None, max_length=5)
    creative_id: MetaAdsId | None = None


class MetaAdsObjectsData(MetaAdsStrictModel):
    object_type: MetaAdsObjectType
    objects: list[MetaAdsObject]
    object_count: int = Field(ge=0)
    truncated: bool
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class MetaAdsObjectsEntry(IntegrationFanOutEntry):
    data: MetaAdsObjectsData | None = None


class MetaAdsObjectsOutput(IntegrationFanOutOutput):
    results: list[MetaAdsObjectsEntry]
