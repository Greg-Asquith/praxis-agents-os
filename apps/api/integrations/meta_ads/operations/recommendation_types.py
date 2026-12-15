# apps/api/integrations/meta_ads/operations/recommendation_types.py

"""Closed table of Meta recommendation types, each with a Praxis title and route."""

from ..tools.schemas.recommendations import MetaAdsRecommendationRoute

type _Route = tuple[MetaAdsRecommendationRoute, str | None]
type _Entry = tuple[MetaAdsRecommendationRoute, str | None, str]

_BUDGETS: _Route = ("update_budgets", "meta_ads_update_budgets")
_GOAL: _Route = ("update_ad_sets", "meta_ads_update_ad_sets")
_TARGETING: _Route = ("update_targeting", "meta_ads_update_targeting")
_LINK: _Route = ("ads_manager", None)
# Route, the Praxis tool for it, and the plain title shown instead of Meta's text.
_TYPES: dict[str, _Entry] = {
    "SCALE_GOOD_CAMPAIGN": (*_BUDGETS, "Raise the budget of a campaign that performs well"),
    "BUDGET_LIMITED": (*_BUDGETS, "Raise a budget that limits delivery"),
    "LANDING_PAGE_VIEW_OPTIMIZATION_GOAL": (*_GOAL, "Optimise for landing page views"),
    "OFFSITE_CONVERSION": (*_GOAL, "Optimise for conversions on your website"),
    "VALUE_OPTIMIZATION_GOAL": (*_GOAL, "Optimise for purchase value"),
    "CONVERSION_LEADS_OPTIMIZATION": (*_GOAL, "Optimise for leads that convert"),
    "ADVANTAGE_PLUS_AUDIENCE": (*_TARGETING, "Turn on Advantage+ audience"),
    "AUTOMATIC_PLACEMENTS": (*_TARGETING, "Use automatic placements"),
    "PERFORMANT_CREATIVE_REELS_OPT_IN": (*_TARGETING, "Add Reels placements"),
    "FRAGMENTATION": ("advice", "meta_ads_update_status", "Combine similar ad sets"),
    "FRAGMENTATION_V3": ("advice", "meta_ads_update_status", "Combine similar ad sets"),
    "DELIVERY_ERROR": ("advice", "meta_ads_check_delivery", "Fix a delivery problem"),
    "MULTI_TEXT": ("advice", None, "Add more text options to ads"),
    "PARTNERSHIP_ADS": ("advice", "meta_ads_create_ads", "Try partnership ads with creators"),
    "AUTOFLOW_OPT_IN": (*_LINK, "Let Meta change creative automatically"),
    "APLUSC_ADD_OVERLAYS": (*_LINK, "Let Meta add overlays to creative"),
    "APLUSC_STANDARD_ENHANCEMENTS_BUNDLE": (*_LINK, "Let Meta enhance creative"),
    "APLUSC_TEXT_IMPROVEMENTS": (*_LINK, "Let Meta rewrite ad text"),
    "APLUSC_VISUAL_TOUCHUPS": (*_LINK, "Let Meta touch up images"),
    "MUSIC": (*_LINK, "Let Meta add music"),
    "UNCROP_IMAGE": (*_LINK, "Let Meta expand images"),
    "BACKGROUND_GENERATION": (*_LINK, "Let Meta generate image backgrounds"),
    "GEN_AI_MVP": (*_LINK, "Let Meta generate creative"),
    "CREATIVE_FATIGUE": (*_LINK, "Refresh creative people have seen often"),
    "CREATIVE_LIMITED": (*_LINK, "Add more creative"),
    "MIXED_FORMATS": (*_LINK, "Mix image and video formats"),
    "ADOPT_SINGLE_MEDIA_AD_FORMAT_BUNDLE": (*_LINK, "Use Meta's flexible single media format"),
    "OPT_INTO_SINGLE_MEDIA_TO_COLLECTION_ADS": (*_LINK, "Show single media ads as collections"),
    "PRODUCT_EXTENSIONS_IMAGE_TO_CAROUSEL": (*_LINK, "Show products as a carousel"),
    "PIXEL_OPTIMIZATION_HIE": (*_LINK, "Improve pixel data"),
    "PIXEL_UPSELL": (*_LINK, "Set up the Meta pixel"),
    "CAPI_CRM_GUIDANCE": (*_LINK, "Connect your CRM to the Conversions API"),
    "CAPI_CRM_SETUP": (*_LINK, "Set up the Conversions API for your CRM"),
    "CAPI_PERFORMANCE_MATCH_KEY_V2": (*_LINK, "Send more customer details to the Conversions API"),
    "SIGNALS_GROWTH_CAPI_V2": (*_LINK, "Set up the Conversions API"),
    "UNIFIED_INBOX": (*_LINK, "Use a single inbox for messages"),
    "MESSAGING_EVENTS": (*_LINK, "Track messaging events"),
    "MESSAGING_PARTNERS": (*_LINK, "Connect a messaging partner"),
    "WA_MESSAGING_PARTNERS": (*_LINK, "Connect a WhatsApp partner"),
    "SHOPS_ADS_SAOFF": (*_LINK, "Send people to your Meta shop"),
    "ADVANTAGE_PLUS_CATALOG_ADS": (*_LINK, "Use Advantage+ catalogue ads"),
    "PRODUCT_SET_BOOSTING": (*_LINK, "Promote a product set"),
    "CTX_CREATION_PACKAGE": (*_LINK, "Add a click-to-message ad"),
}
AD_SET_ADVICE = "AD_SET_ADVICE"
_AD_SET_ADVICE: _Entry = ("advice", None, "Meta's advice for this ad set")
_UNKNOWN: _Entry = (*_LINK, "Meta has another suggestion")


def recommendation_type(kind: str) -> _Entry:
    """An unknown type is a link to Ads Manager, never an action."""
    if kind == AD_SET_ADVICE:
        return _AD_SET_ADVICE
    return _TYPES.get(kind.upper(), _UNKNOWN)
