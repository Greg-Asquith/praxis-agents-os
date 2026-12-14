# apps/api/integrations/meta_ads/tools/schemas/launch.py

"""Input and result contracts for building a campaign, its ad sets, and their ads paused."""

from collections import Counter
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from services.integrations.context.results import IntegrationFanOutEntry, IntegrationFanOutOutput

from ...creative_features import OFFERED_CHANGE_KEYS
from ...goals import GOAL_KEYS, GOALS, MetaAdsGoal
from ...models import MetaAdsId, MetaAdsStrictModel, MetaAdsText
from ...references import MetaAdsInstagramAccountReference, MetaAdsPageReference
from .ad_sets import MetaAdsAdSetSettings, MetaAdsCreatedAdSet
from .ads import (
    MAX_AD_SETS,
    MAX_ADS,
    MAX_FILES,
    MetaAdsAdContent,
    MetaAdsAutomaticChangeKey,
    MetaAdsButton,
    MetaAdsCreatedAd,
    MetaAdsLink,
    MetaAdsUrlTags,
    check_ads,
)
from .campaigns import OBJECTIVES, MetaAdsCreateCampaignRequest, MetaAdsCreatedCampaign
from .media import MetaAdsMediaUpload

type MetaAdsAdSetKey = Annotated[
    str,
    Field(pattern=r"^[a-z0-9_]{1,40}$", description="Short key such as uk_prospecting."),
]

# A Page likes ad needs a creative format a launch can't build yet; leads has no goal here.
LAUNCH_GOALS: tuple[MetaAdsGoal, ...] = tuple(goal for goal in GOAL_KEYS if goal != "page_likes")
_LAUNCH_OBJECTIVES = frozenset(GOALS[goal].objective for goal in LAUNCH_GOALS)


class MetaAdsLaunchAdSet(MetaAdsAdSetSettings):
    key: MetaAdsAdSetKey


class MetaAdsLaunchAd(MetaAdsAdContent):
    ad_set_keys: list[MetaAdsAdSetKey] = Field(min_length=1, max_length=MAX_AD_SETS)


class MetaAdsLaunchCampaignRequest(MetaAdsStrictModel):
    """Every argument of a launch; shared ad values apply unless an ad sets its own."""

    campaign: MetaAdsCreateCampaignRequest
    ad_sets: list[MetaAdsLaunchAdSet] = Field(min_length=1, max_length=MAX_AD_SETS)
    ads: list[MetaAdsLaunchAd] = Field(min_length=1, max_length=MAX_ADS)
    page: MetaAdsPageReference
    instagram_account: MetaAdsInstagramAccountReference | None = None
    link: MetaAdsLink | None = None
    call_to_action: MetaAdsButton | None = None
    url_tags: MetaAdsUrlTags | None = None
    automatic_changes: list[MetaAdsAutomaticChangeKey] | None = Field(
        default=None, max_length=len(OFFERED_CHANGE_KEYS)
    )

    @model_validator(mode="after")
    def _check_launch(self) -> Self:
        keys = [ad_set.key for ad_set in self.ad_sets]
        if len(set(keys)) != len(keys):
            raise ValueError("Give each ad set a different key.")
        # A lost create's candidates are looked up by name in its campaign, so names must differ.
        names = Counter(ad_set.name.casefold() for ad_set in self.ad_sets)
        if any(count > 1 for count in names.values()):
            raise ValueError("Give each ad set a different name.")
        used = {key for ad in self.ads for key in ad.ad_set_keys}
        if unknown := sorted(used - set(keys)):
            raise ValueError(f"No ad set has the key {unknown[0]}.")
        if empty := [ad_set.name for ad_set in self.ad_sets if ad_set.key not in used]:
            raise ValueError(f"The ad set {empty[0]} needs at least one ad.")
        if OBJECTIVES[self.campaign.objective] not in _LAUNCH_OBJECTIVES:
            raise ValueError(
                f"A launch can't build a {self.campaign.objective} campaign yet. Choose another "
                "objective, or use meta_ads_create_campaign and build it step by step."
            )
        if any(ad_set.goal not in LAUNCH_GOALS for ad_set in self.ad_sets):
            raise ValueError(
                "A launch can't build Page likes ad sets yet. Choose another goal, or build it "
                "with meta_ads_create_ad_set."
            )
        if self.campaign.status != "paused":
            raise ValueError("A launch builds everything paused, so leave the status paused.")
        if any(ad.status is not None for ad in self.ads):
            raise ValueError("A launch builds every ad paused, so leave status off each ad.")
        accounts = {account for ad_set in self.ad_sets for account in ad_set.asset_accounts}
        check_ads(self, [ad.ad_set_keys for ad in self.ads], accounts=accounts)
        return self

    @property
    def account_id(self) -> str:
        return self.page.account_id

    @property
    def instagram_user_id(self) -> str | None:
        return self.instagram_account.instagram_user_id if self.instagram_account else None


# Paused: everything built and Meta shows every switch off. Partial: something wasn't built,
# and Meta shows everything built off. Unknown: a create or read wasn't confirmed, so what
# exists or is on isn't known. On: Meta shows a switch on, though everything was sent paused.
type MetaAdsLaunchState = Literal["paused", "partial", "unknown", "on"]
# The switch Meta shows, such as PAUSED; None when the object wasn't created or read back.
type MetaAdsSwitch = MetaAdsText | None


class MetaAdsLaunchedCampaign(MetaAdsCreatedCampaign):
    status: MetaAdsSwitch


class MetaAdsLaunchedAdSet(MetaAdsCreatedAdSet):
    key: MetaAdsAdSetKey
    status: MetaAdsSwitch


class MetaAdsLaunchedAd(MetaAdsCreatedAd):
    ad_set_key: MetaAdsAdSetKey
    # None while the ad's ad set wasn't created.
    adset_id: MetaAdsId | None
    status: MetaAdsSwitch


class MetaAdsLaunchData(MetaAdsStrictModel):
    account_id: MetaAdsId
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    state: MetaAdsLaunchState
    # What happened and what to do next, for the banner.
    message: str = Field(max_length=1000)
    campaign: MetaAdsLaunchedCampaign
    ad_sets: list[MetaAdsLaunchedAdSet] = Field(max_length=MAX_AD_SETS)
    ads: list[MetaAdsLaunchedAd] = Field(max_length=MAX_ADS)
    uploads: list[MetaAdsMediaUpload] = Field(max_length=MAX_FILES)
    automatic_changes: list[MetaAdsAutomaticChangeKey]
    created_off_for_ai: bool


class MetaAdsLaunchEntry(IntegrationFanOutEntry):
    data: MetaAdsLaunchData | None = None


class MetaAdsLaunchCampaignOutput(IntegrationFanOutOutput):
    results: list[MetaAdsLaunchEntry]
