# apps/api/integrations/meta_ads/tools/schemas/details.py

"""Every readable setting of named campaigns, ad sets, and ads."""

from typing import Literal

from pydantic import Field

from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.context.results import IntegrationFanOutEntry, IntegrationFanOutOutput

from ...creative_features import MetaAdsAdFormat
from ...models import MetaAdsId, MetaAdsStrictModel, MetaAdsText
from ...operations.targeting import MetaAdsDetailedItem, MetaAdsLocation
from ...operations.targeting_reader import MetaAdsInventoryFilter
from ...references import MetaAdsAudienceReference, MetaAdsMediaReference, MetaAdsPostReference
from .ad_sets import MetaAdsAdSetPlacements
from .objects import MetaAdsObject, MetaAdsObjectType

MAX_DETAIL_OBJECTS = 10
MAX_OTHER_SETTINGS = 50
MAX_OTHER_VALUE = 2000


class MetaAdsDetailsInput(MetaAdsStrictModel):
    object_type: MetaAdsObjectType
    object_ids: list[MetaAdsId] = Field(min_length=1, max_length=MAX_DETAIL_OBJECTS)


class MetaAdsOtherSetting(MetaAdsStrictModel):
    """A setting Praxis can't change, as Meta returned it: JSON text, shortened when long."""

    setting: MetaAdsText
    value: UntrustedNode


class MetaAdsTargetingDetails(MetaAdsStrictModel):
    """Who an ad set reaches; a null field holds something only `other_settings` can show."""

    locations: list[MetaAdsLocation] | None = None
    excluded_locations: list[MetaAdsLocation] | None = None
    location_types: Literal["home_or_recent", "home"] | None = None
    age_min: int | None = None
    # Text, so 65+ differs from an age range that couldn't be read.
    age_max: str | None = None
    genders: Literal["all", "men", "women"] | None = None
    languages: list[str] | None = None
    # Interests, behaviours, and demographics: groups combine with AND, items within one with OR.
    detailed: list[list[MetaAdsDetailedItem]] | None = None
    audiences: list[MetaAdsAudienceReference] | None = None
    excluded_audiences: list[MetaAdsAudienceReference] | None = None
    advantage_audience: bool | None = None
    placements: MetaAdsAdSetPlacements | None = None
    inventory_filter: MetaAdsInventoryFilter | None = None
    other_settings: list[MetaAdsOtherSetting] = Field(max_length=MAX_OTHER_SETTINGS)


class MetaAdsCardDetails(MetaAdsStrictModel):
    media: MetaAdsMediaReference
    headline: UntrustedNode | None = None
    description: UntrustedNode | None = None
    link: str | None = None
    call_to_action: str | None = None


class MetaAdsDisclaimerDetails(MetaAdsStrictModel):
    type: MetaAdsText
    text: UntrustedNode | None = None
    url: str | None = None


class MetaAdsCreativeContent(MetaAdsStrictModel):
    """What the ad says and shows, in the fields meta_ads_update_ads changes.

    Its words come from the advertiser, so they reach the model as untrusted content.
    """

    format: MetaAdsAdFormat
    primary_text: UntrustedNode | None = None
    headline: UntrustedNode | None = None
    description: UntrustedNode | None = None
    link: str | None = None
    call_to_action: str | None = None
    url_tags: str | None = None
    media: MetaAdsMediaReference | None = None
    vertical_media: MetaAdsMediaReference | None = None
    cards: list[MetaAdsCardDetails] | None = None
    post: MetaAdsPostReference | None = None
    disclaimer: MetaAdsDisclaimerDetails | None = None


class MetaAdsShownCreative(MetaAdsStrictModel):
    """The words and picture of an ad Praxis can't edit; the first of each when it mixes several."""

    primary_text: UntrustedNode | None = None
    headline: UntrustedNode | None = None
    description: UntrustedNode | None = None
    media: MetaAdsMediaReference | None = None


class MetaAdsCreativeDetails(MetaAdsStrictModel):
    """An ad's creative; `content` is null when Praxis can't edit it, with the reason."""

    page_id: MetaAdsText | None = None
    instagram_user_id: MetaAdsText | None = None
    content: MetaAdsCreativeContent | None = None
    # Labels of the automatic changes Meta shows on.
    automatic_changes: list[MetaAdsText] = Field(max_length=50)
    cannot_edit: MetaAdsText | None = None
    # Set with cannot_edit; other_settings has the whole creative.
    shown: MetaAdsShownCreative | None = None
    other_settings: list[MetaAdsOtherSetting] = Field(max_length=MAX_OTHER_SETTINGS)


class MetaAdsObjectDetails(MetaAdsStrictModel):
    settings: MetaAdsObject
    created_time: str | None
    updated_time: str | None
    # Ad sets only; null when Meta didn't return it.
    targeting: MetaAdsTargetingDetails | None = None
    # Ads only; null when Meta didn't return it.
    creative: MetaAdsCreativeDetails | None = None
    preview_url: str | None = Field(default=None, max_length=2048, pattern=r"^https://")


class MetaAdsDetailsData(MetaAdsStrictModel):
    object_type: MetaAdsObjectType
    objects: list[MetaAdsObjectDetails] = Field(max_length=MAX_DETAIL_OBJECTS)
    # Requested IDs this ad account doesn't have.
    not_found: list[MetaAdsId] = Field(max_length=MAX_DETAIL_OBJECTS)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class MetaAdsDetailsEntry(IntegrationFanOutEntry):
    data: MetaAdsDetailsData | None = None


class MetaAdsDetailsOutput(IntegrationFanOutOutput):
    results: list[MetaAdsDetailsEntry]
