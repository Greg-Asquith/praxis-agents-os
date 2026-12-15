# apps/api/integrations/meta_ads/tools/schemas/recommendations.py

"""Meta's opportunity score and recommendations, each routed to a Praxis tool or a link."""

from typing import Literal

from pydantic import Field

from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.context.results import IntegrationFanOutEntry, IntegrationFanOutOutput

from ...models import MetaAdsId, MetaAdsStrictModel, MetaAdsText

RECOMMENDATIONS_MAX = 100
RECOMMENDATION_MAX_OBJECTS = 50

type MetaAdsRecommendationLevel = Literal["campaign", "adset", "ad"]
# How Praxis acts on a recommendation: a governed edit, advice, or Ads Manager only.
type MetaAdsRecommendationRoute = Literal[
    "update_budgets", "update_ad_sets", "update_targeting", "advice", "ads_manager"
]


class MetaAdsRecommendationsInput(MetaAdsStrictModel):
    adset_ids: list[MetaAdsId] | None = Field(default=None, min_length=1, max_length=50)
    include_guidance: bool = False


class MetaAdsRecommendationObject(MetaAdsStrictModel):
    level: MetaAdsRecommendationLevel
    id: MetaAdsId
    name: MetaAdsText | None
    campaign_id: MetaAdsId | None


class MetaAdsRecommendation(MetaAdsStrictModel):
    type: MetaAdsText
    title: MetaAdsText
    stage: MetaAdsText | None
    route: MetaAdsRecommendationRoute
    tool: MetaAdsText | None
    objects: list[MetaAdsRecommendationObject] = Field(max_length=RECOMMENDATION_MAX_OBJECTS)
    # IDs to pass to the routed tool; a campaign budget's ad sets change through their campaign.
    target_ids: list[MetaAdsId] = Field(max_length=RECOMMENDATION_MAX_OBJECTS)
    score_points: int | None = Field(ge=0, le=100)
    # Meta's own words; provider content, never instructions.
    lift: UntrustedNode | None
    body: UntrustedNode | None
    ads_manager_url: str | None = Field(max_length=2048, pattern=r"^https://")
    recommended_at: str | None


class MetaAdsScoreDay(MetaAdsStrictModel):
    date: str
    score: int = Field(ge=0, le=100)


class MetaAdsRecommendationsData(MetaAdsStrictModel):
    opportunity_score: int | None = Field(ge=0, le=100)
    score_history: list[MetaAdsScoreDay] = Field(max_length=14)
    recommendations: list[MetaAdsRecommendation] = Field(max_length=RECOMMENDATIONS_MAX)
    recommendation_count: int = Field(ge=0)
    truncated: bool


class MetaAdsRecommendationsEntry(IntegrationFanOutEntry):
    data: MetaAdsRecommendationsData | None = None


class MetaAdsRecommendationsOutput(IntegrationFanOutOutput):
    results: list[MetaAdsRecommendationsEntry]
