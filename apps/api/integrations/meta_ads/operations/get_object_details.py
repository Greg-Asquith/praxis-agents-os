# apps/api/integrations/meta_ads/operations/get_object_details.py

"""Read every setting of named campaigns, ad sets, or ads: targeting and creative included."""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from services.agents.runtime.untrusted import UntrustedNode

from ..client import MetaAdsClient
from ..creative_features import applied_changes, change_labels
from ..tools.schemas.details import (
    MAX_OTHER_SETTINGS,
    MAX_OTHER_VALUE,
    MetaAdsCreativeDetails,
    MetaAdsDetailsData,
    MetaAdsObjectDetails,
    MetaAdsOtherSetting,
    MetaAdsTargetingDetails,
)
from ..tools.schemas.objects import MetaAdsObject, MetaAdsObjectType
from .ad_rows import preview_url
from .create_objects import MetaAdsCreateEdge, read_created
from .list_objects import read_objects_by_id
from .read_creative import CREATIVE_FIELDS, UneditableCreativeError, live_creative
from .targeting_reader import FIELD_SECTIONS, SECTION_KEYS, read_targeting
from .values import invalid_response, iso_datetime

_OPERATION = "get_object_details"
_EDGES: dict[MetaAdsObjectType, MetaAdsCreateEdge] = {
    "campaign": "campaigns",
    "adset": "adsets",
    "ad": "ads",
}
_FIELDS: dict[MetaAdsObjectType, str] = {
    "campaign": "id,created_time,updated_time",
    "adset": "id,created_time,updated_time,targeting",
    "ad": f"created_time,updated_time,preview_shareable_link,{CREATIVE_FIELDS}",
}
# Creative fields that hold words people read in the ad.
_AD_TEXT = frozenset({"primary_text", "headline", "description", "text"})


async def get_object_details(
    client: MetaAdsClient,
    *,
    account_id: str,
    object_type: MetaAdsObjectType,
    object_ids: Sequence[str],
    currency: str,
) -> MetaAdsDetailsData:
    """Reads each object through the ad account's own edge, so other accounts' IDs aren't found."""
    ids = list(dict.fromkeys(object_ids))
    objects = await read_objects_by_id(
        client,
        account_id=account_id,
        object_type=object_type,
        object_ids=ids,
        currency=currency,
    )
    rows = (
        await read_created(
            client,
            account_id=account_id,
            edge=_EDGES[object_type],
            object_ids=list(objects),
            fields=_FIELDS[object_type],
            operation=_OPERATION,
        )
        if objects
        else {}
    )
    try:
        details = [
            _details(objects[object_id], object_type, rows.get(object_id, {}), account_id)
            for object_id in ids
            if object_id in objects
        ]
    except ValidationError:
        raise invalid_response(
            "Meta Ads returned settings Praxis couldn't read.", operation=_OPERATION
        ) from None
    return MetaAdsDetailsData(
        object_type=object_type,
        objects=details,
        not_found=[object_id for object_id in ids if object_id not in objects],
        currency=currency,
    )


def _details(
    settings: MetaAdsObject, object_type: MetaAdsObjectType, row: dict[str, Any], account_id: str
) -> MetaAdsObjectDetails:
    targeting, creative = row.get("targeting"), row.get("creative")
    return MetaAdsObjectDetails(
        settings=settings,
        created_time=iso_datetime(row.get("created_time"), operation=_OPERATION),
        updated_time=iso_datetime(row.get("updated_time"), operation=_OPERATION),
        targeting=_targeting(targeting, account_id, settings.id)
        if object_type == "adset" and isinstance(targeting, Mapping)
        else None,
        creative=_creative(creative, account_id, settings.id)
        if object_type == "ad" and isinstance(creative, Mapping)
        else None,
        preview_url=preview_url(row.get("preview_shareable_link")),
    )


def _targeting(spec: Mapping[str, Any], account_id: str, object_id: str) -> MetaAdsTargetingDetails:
    """Shows what the typed draft holds, and everything else as Meta returned it.

    A section the draft can't express is null, because its defaults would read as real settings.
    """
    read = read_targeting(spec, account_id=account_id)
    values = {
        field: value
        for field, value in read.draft.model_dump().items()
        if FIELD_SECTIONS[field] not in read.unmodelled
    }
    if "age_min" in values:
        values["age_max"] = str(read.draft.age_max or "65+")
    shown = {
        key
        for section, keys in SECTION_KEYS.items()
        if section not in read.unmodelled
        for key in keys
    }
    other = {key: value for key, value in spec.items() if key not in shown}
    automation = spec.get("targeting_automation")
    if "targeting_automation" in shown and isinstance(automation, Mapping):
        # The draft holds only the Advantage+ audience switch.
        other["targeting_automation"] = {
            key: value for key, value in automation.items() if key != "advantage_audience"
        }
    return MetaAdsTargetingDetails(**values, other_settings=_other_settings(other, object_id))


def _creative(
    creative: Mapping[str, Any], account_id: str, object_id: str
) -> MetaAdsCreativeDetails:
    """Shows an ad's content in edit fields, or as Meta returned it when Praxis can't edit it."""
    try:
        live = live_creative(creative, account_id=account_id)
    except UneditableCreativeError as exc:
        return MetaAdsCreativeDetails(
            automatic_changes=change_labels(applied_changes(creative)),
            cannot_edit=str(exc),
            shown=_framed(_shown(creative, account_id), object_id),
            other_settings=_other_settings(
                {
                    key: value
                    for key, value in creative.items()
                    if key not in ("id", "degrees_of_freedom_spec", "contextual_multi_ads")
                },
                object_id,
            ),
        )
    return MetaAdsCreativeDetails(
        page_id=live.page_id,
        instagram_user_id=live.instagram_user_id,
        content=_framed(live.content, object_id),
        automatic_changes=change_labels(live.enabled),
        other_settings=[],
    )


def _shown(creative: Mapping[str, Any], account_id: str) -> dict[str, Any]:
    """Finds the words and picture of a creative the ad model can't express."""
    story, feed = creative.get("object_story_spec"), creative.get("asset_feed_spec")
    story = story if isinstance(story, Mapping) else {}
    feed = feed if isinstance(feed, Mapping) else {}
    data = next(
        (
            story[key]
            for key in ("link_data", "video_data", "photo_data", "template_data")
            if isinstance(story.get(key), Mapping)
        ),
        {},
    )

    def first(edge: str, key: str) -> Any:
        items = feed.get(edge)
        item = items[0] if isinstance(items, list) and items else None
        return item.get(key) if isinstance(item, Mapping) else None

    # A link ad's caption is its display link, while a photo post's caption is its text.
    caption = data.get("caption") if data is story.get("photo_data") else None
    texts = {
        "primary_text": data.get("message") or caption or first("bodies", "text"),
        "headline": data.get("name") or data.get("title") or first("titles", "text"),
        "description": data.get("description")
        or data.get("link_description")
        or first("descriptions", "text"),
    }
    shown: dict[str, Any] = {
        key: text for key, text in texts.items() if isinstance(text, str) and text.strip()
    }
    media = {"entity_kind": "meta_ads_media", "account_id": account_id}
    if video_id := data.get("video_id") or first("videos", "video_id"):
        shown["media"] = media | {
            "label": "Current video",
            "media_type": "video",
            "video_id": str(video_id),
        }
    elif image_hash := data.get("image_hash") or first("images", "hash"):
        shown["media"] = media | {
            "label": "Current image",
            "media_type": "image",
            "image_hash": str(image_hash),
        }
    return shown


def _framed(content: Mapping[str, Any], object_id: str) -> dict[str, Any]:
    """Marks the advertiser's words as untrusted content wherever the ad holds them."""
    framed = {
        key: _node("meta_ad_text", object_id, value) if key in _AD_TEXT else value
        for key, value in content.items()
    }
    if cards := content.get("cards"):
        framed["cards"] = [_framed(card, object_id) for card in cards]
    if disclaimer := content.get("disclaimer"):
        framed["disclaimer"] = _framed(disclaimer, object_id)
    return framed


def _node(source_kind: str, object_id: str, text: str) -> UntrustedNode:
    return UntrustedNode(source_kind=source_kind, source_ref=object_id, content=text)


def _other_settings(values: Mapping[str, Any], object_id: str) -> list[MetaAdsOtherSetting]:
    return [
        MetaAdsOtherSetting(
            setting=key[:512],
            value=_node(
                "meta_setting",
                object_id,
                json.dumps(value, ensure_ascii=False)[:MAX_OTHER_VALUE],
            ),
        )
        for key, value in values.items()
        if value not in (None, "", [], {})
    ][:MAX_OTHER_SETTINGS]
