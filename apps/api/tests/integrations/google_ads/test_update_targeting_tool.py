# apps/api/tests/integrations/google_ads/test_update_targeting_tool.py

"""Changing Google Ads targeting: checks before approval, grouped requests, and read-back."""

import re
from dataclasses import replace
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic_ai import ModelRetry

from integrations.google_ads.client import GoogleAdsRequestRejectedError
from integrations.google_ads.entity_resolvers.targeting import search_location_options
from integrations.google_ads.tools import (
    search_targeting as search_module,
    update_targeting as tool_module,
)
from integrations.google_ads.tools.schemas.targeting import (
    GoogleAdsTargetingSearchOutput,
    GoogleAdsUpdateTargetingOutput,
    GoogleAdsUpdateTargetingRequest,
)
from integrations.google_ads.tools.utils import edit_runs
from services.integrations.context.domain import ResolvedActiveContext
from tests.integrations.google_ads.support import _writable_google_ads_entry

_CAMPAIGN = "customers/111/campaigns/10"
_LOCATIONS = {
    "2826": "United Kingdom",
    "1006": "Manchester",
    "1007": "Leeds",
    "2000": "Wales",
    "2250": "France",
}
# The locations Google wants a campaign's EU political answer for.
_EU_LOCATIONS = {"2250"}
_NOT_POLITICAL = "DOES_NOT_CONTAIN_EU_POLITICAL_ADVERTISING"
_NO_ANSWER = "The campaign is missing its EU political advertising declaration."
_LANGUAGES = {"1000": "English", "1039": "Welsh"}


def _location(
    key: str, *, negative: bool = False, modifier: float | None = None, campaign: str = "10"
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "resourceName": f"{_C_CRITERIA}{campaign}~{key}",
        "criterionId": key,
        "type": "LOCATION",
        "negative": negative,
        "location": {"geoTargetConstant": f"geoTargetConstants/{key}"},
    }
    return {**row, "bidModifier": modifier} if modifier else row


_C_CRITERIA = "customers/111/campaignCriteria/"
_AG_CRITERIA = "customers/111/adGroupCriteria/"
_AD_GROUP = "customers/111/adGroups/20"


def _demographic(
    dimension: str, value: str, criterion_id: str, *, negative: bool = False, modifier=None
) -> dict[str, Any]:
    field = {"AGE_RANGE": "ageRange", "GENDER": "gender"}[dimension]
    row: dict[str, Any] = {
        "resourceName": f"{_AG_CRITERIA}20~{criterion_id}",
        "criterionId": criterion_id,
        "type": dimension,
        "negative": negative,
        field: {"type": value},
    }
    return row if modifier is None else {**row, "bidModifier": modifier}


def _language(key: str) -> dict[str, Any]:
    return {
        "resourceName": f"{_C_CRITERIA}10~{key}",
        "criterionId": key,
        "type": "LANGUAGE",
        "negative": False,
        "language": {"languageConstant": f"languageConstants/{key}"},
    }


def _device(device: str, criterion_id: str, modifier: float | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "resourceName": f"{_C_CRITERIA}10~{criterion_id}",
        "criterionId": criterion_id,
        "type": "DEVICE",
        "device": {"type": device},
    }
    return row if modifier is None else {**row, "bidModifier": modifier}


def _window(
    criterion_id: str, day: str, start: int, end: int, modifier: float | None = None
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "resourceName": f"{_C_CRITERIA}10~{criterion_id}",
        "criterionId": criterion_id,
        "type": "AD_SCHEDULE",
        "adSchedule": {
            "dayOfWeek": day,
            "startHour": start,
            "startMinute": "ZERO",
            "endHour": end,
            "endMinute": "ZERO",
        },
    }
    return row if modifier is None else {**row, "bidModifier": modifier}


class _Account:
    """One Google Ads account: answers targeting reads and applies `googleAds:mutate` requests."""

    def __init__(
        self,
        criteria: list[dict[str, Any]],
        *,
        channel: str = "DISPLAY",
        rejected: dict[str, str] | None = None,
        rejected_at_send: dict[str, str] | None = None,
        status: str = "ENABLED",
        strategy: str = "MANUAL_CPC",
    ) -> None:
        self.criteria = criteria
        self.channel = channel
        self.rejected = rejected or {}
        self.rejected_at_send = rejected_at_send or {}
        self.status = status
        self.strategy = strategy
        self.setting = "PRESENCE_OR_INTEREST"
        # None is a campaign that hasn't answered, which Google returns without the field.
        self.eu_political: str | None = _NOT_POLITICAL
        # The campaign's target restrictions, and ad group 20's criteria and restrictions.
        self.restrictions: list[dict[str, Any]] = []
        self.ad_group_criteria: list[dict[str, Any]] = []
        self.ad_group_restrictions: list[dict[str, Any]] = []
        self.mutates: list[dict[str, Any]] = []
        self.next_id = 500
        self.removed = False

    async def post(self, path: str, **kwargs: Any) -> Any:
        body = kwargs["json"]
        if path.endswith("googleAds:searchStream"):
            return [{"results": self._search(body["query"])}]
        assert path == "customers/111/googleAds:mutate"
        self.mutates.append(body)
        return self._mutate(body)

    def _search(self, query: str) -> list[dict[str, Any]]:
        if "FROM geo_target_constant" in query:
            ids = re.search(r"IN \(([^)]*)\)", query).group(1).split(", ")
            return [
                {
                    "geoTargetConstant": {
                        "id": key,
                        "name": _LOCATIONS[key],
                        "requireEuPoliticalAdvertisingDeclaration": key in _EU_LOCATIONS,
                    }
                }
                for key in ids
                if key in _LOCATIONS
            ]
        if "FROM language_constant" in query:
            return [
                {"languageConstant": {"id": key, "name": name}} for key, name in _LANGUAGES.items()
            ]
        if "FROM campaign_criterion" in query:
            return [
                {"campaign": {"id": _owner_id(row["resourceName"])}, "campaignCriterion": row}
                for row in self.criteria
            ]
        if "FROM ad_group_criterion" in query:
            return [
                {"adGroup": {"id": _owner_id(row["resourceName"])}, "adGroupCriterion": row}
                for row in self.ad_group_criteria
            ]
        if "FROM ad_group " in query:
            return [
                {
                    "adGroup": {
                        "id": "20",
                        "name": "Men's Trail Shoes",
                        "status": "ENABLED",
                        "targetingSetting": {"targetRestrictions": self.ad_group_restrictions},
                    },
                    "campaign": {
                        "id": "10",
                        "name": "Trail",
                        "status": self.status,
                        "advertisingChannelType": "SEARCH",
                        "biddingStrategyType": self.strategy,
                    },
                }
            ]
        if "FROM user_interest" in query:
            return [{"userInterest": {"userInterestId": "80432", "name": "Running Shoes"}}]
        if "FROM user_list" in query or "_audience" in query:
            return []
        if self.removed:
            return []
        ids = re.search(r"IN \(([^)]*)\)", query).group(1).split(", ")
        return [
            {
                "campaign": {
                    "id": campaign_id,
                    "name": "Trail" if campaign_id == "10" else "Peak",
                    "status": self.status,
                    "advertisingChannelType": self.channel,
                    "biddingStrategyType": self.strategy,
                    "geoTargetTypeSetting": {"positiveGeoTargetType": self.setting},
                    "targetingSetting": {"targetRestrictions": self.restrictions},
                    **(
                        {"containsEuPoliticalAdvertising": self.eu_political}
                        if self.eu_political
                        else {}
                    ),
                }
            }
            for campaign_id in ids
        ]

    def _mutate(self, body: dict[str, Any]) -> dict[str, Any]:
        rejected = self.rejected if body["validateOnly"] else self.rejected_at_send | self.rejected
        problems = [
            next((m for text, m in rejected.items() if text in str(operation)), None)
            for operation in body["mutateOperations"]
        ]
        if self.eu_political is None and (
            body["partialFailure"]
            or "containsEuPoliticalAdvertising" not in str(body["mutateOperations"])
        ):
            # The strict case: an EU location passes only with the answer in its atomic request.
            problems = [
                problem or (_NO_ANSWER if _is_eu_location(operation) else None)
                for operation, problem in zip(body["mutateOperations"], problems, strict=True)
            ]
        errors = [
            {
                "message": problem,
                "errorCode": {"criterionError": "INVALID"},
                "location": {
                    "fieldPathElements": [{"fieldName": "mutate_operations", "index": index}]
                },
            }
            for index, problem in enumerate(problems)
            if problem
        ]
        if not body["partialFailure"] and errors:
            # Google rejects a whole request sent without partial failure and changes nothing.
            raise GoogleAdsRequestRejectedError(
                f"Google Ads rejected the request: {errors[0]['message']}",
                failure={"details": [{"errors": errors}]},
                operation="update_targeting",
            )
        responses: list[dict[str, Any]] = []
        for operation, problem in zip(body["mutateOperations"], problems, strict=True):
            ((key, value),) = operation.items()
            if problem:
                responses.append({})
                continue
            name = self._apply(value, apply=not body["validateOnly"])
            responses.append({key.replace("Operation", "Result"): {"resourceName": name}})
        reply: dict[str, Any] = {"mutateOperationResponses": responses}
        if errors:
            reply["partialFailureError"] = {"details": [{"errors": errors}]}
        return reply

    def _apply(self, value: dict[str, Any], *, apply: bool) -> str:
        if "remove" in value:
            if apply:
                self.criteria = [r for r in self.criteria if r["resourceName"] != value["remove"]]
                self.ad_group_criteria = [
                    r for r in self.ad_group_criteria if r["resourceName"] != value["remove"]
                ]
            return value["remove"]
        if "update" in value:
            update = value["update"]
            if apply and "geoTargetTypeSetting" in update:
                self.setting = update["geoTargetTypeSetting"]["positiveGeoTargetType"]
            if apply and "containsEuPoliticalAdvertising" in update:
                self.eu_political = update["containsEuPoliticalAdvertising"]
            if apply and "targetingSetting" in update:
                self.restrictions = update["targetingSetting"]["targetRestrictions"]
            for row in [*self.criteria, *self.ad_group_criteria] if apply else ():
                if row["resourceName"] == update["resourceName"]:
                    row["bidModifier"] = update["bidModifier"]
            return update["resourceName"]
        self.next_id += 1
        create = value["create"]
        owner = "adGroup" if "adGroup" in create else "campaign"
        prefix = _AG_CRITERIA if owner == "adGroup" else _C_CRITERIA
        name = f"{prefix}{create[owner].rsplit('/', 1)[1]}~{self.next_id}"
        if apply:
            kinds = {
                "location": "LOCATION",
                "proximity": "PROXIMITY",
                "device": "DEVICE",
                "adSchedule": "AD_SCHEDULE",
                "userInterest": "USER_INTEREST",
                "ageRange": "AGE_RANGE",
                "gender": "GENDER",
                "incomeRange": "INCOME_RANGE",
            }
            kind = next((kinds[key] for key in create if key in kinds), "LANGUAGE")
            rows = self.ad_group_criteria if owner == "adGroup" else self.criteria
            rows.append(
                {
                    "resourceName": name,
                    "criterionId": str(self.next_id),
                    "type": kind,
                    **{key: item for key, item in create.items() if key != owner},
                }
            )
        return name


def _is_eu_location(operation: dict[str, Any]) -> bool:
    created = operation.get("campaignCriterionOperation", {}).get("create", {})
    constant = created.get("location", {}).get("geoTargetConstant", "")
    return constant.removeprefix("geoTargetConstants/") in _EU_LOCATIONS


def _owner_id(resource_name: str) -> str:
    return resource_name.rsplit("/", 1)[1].split("~")[0]


def _campaign() -> dict[str, Any]:
    return {"customer_id": "111", "campaign_id": "10", "label": "Trail"}


def _args(**change: Any) -> dict[str, Any]:
    return GoogleAdsUpdateTargetingRequest.model_validate(
        {"changes": [{"campaign": _campaign(), **change}]}
    ).model_dump(mode="json")


def _entry():
    entry = _writable_google_ads_entry()
    metadata = {**entry.permissions_metadata, "currency_code": "GBP", "time_zone": "Europe/London"}
    return replace(entry, permissions_metadata=metadata)


async def _display(monkeypatch, account: _Account, args: dict[str, Any]) -> dict[str, Any]:
    monkeypatch.setattr(
        tool_module, "google_ads_client_for_principal", AsyncMock(return_value=account)
    )
    deps = SimpleNamespace(
        db=None,
        user=None,
        workspace=None,
        active_context=ResolvedActiveContext(entries=(_entry(),)),
    )
    return await tool_module._approval_display_args(deps, args)


async def _run(monkeypatch, account: _Account, args: dict[str, Any], display: dict[str, Any]):
    monkeypatch.setattr(edit_runs, "google_ads_client", AsyncMock(return_value=account))
    monkeypatch.setattr(tool_module, "approved_display_args", lambda _ctx: display)
    audit = AsyncMock(return_value=uuid4())
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event", audit
    )
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            active_context=ResolvedActiveContext(entries=(_entry(),)),
            workspace=SimpleNamespace(id=uuid4()),
            agent=SimpleNamespace(id=uuid4()),
            run=SimpleNamespace(id=uuid4()),
        ),
        tool_name="google_ads_update_targeting",
        tool_call_id="update-targeting-call",
    )
    changes = GoogleAdsUpdateTargetingRequest.model_validate(args).changes
    result = await tool_module.google_ads_update_targeting(ctx, changes)
    return GoogleAdsUpdateTargetingOutput.model_validate(result).model_dump(mode="json"), audit


def _rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    return result["results"][0]["data"]["outcomes"]


def _check(display: dict[str, Any]) -> dict[str, Any]:
    return display["_checks"]["entries"][_CAMPAIGN]


async def test_one_approval_adds_cities_moves_a_region_to_excluded_and_removes_a_language(
    monkeypatch,
) -> None:
    account = _Account([_location("2826"), _location("2000"), _language("1000"), _language("1039")])
    args = _args(
        add_locations=[
            {"key": "1006", "name": "Manchester", "bid_adjustment": 15},
            {"key": "1007", "name": "Leeds"},
        ],
        exclude_locations=[{"key": "2000", "name": "Wales"}],
        remove_languages=[{"key": "1039", "name": "Welsh"}],
    )

    display = await _display(monkeypatch, account, args)
    assert _check(display)["problem"] is None
    assert _check(display)["item_problems"] == []
    assert account.mutates[-1]["validateOnly"] is True

    result, audit = await _run(monkeypatch, account, args, display)

    # The region's move travels with the location adds; the language goes on its own.
    places, languages = account.mutates[-2:]
    assert places["validateOnly"] is False and places["partialFailure"] is False
    assert languages["partialFailure"] is True
    assert languages["mutateOperations"] == [
        {"campaignCriterionOperation": {"remove": f"{_C_CRITERIA}10~1039"}}
    ]
    assert places["mutateOperations"] == [
        {"campaignCriterionOperation": {"remove": f"{_C_CRITERIA}10~2000"}},
        {
            "campaignCriterionOperation": {
                "create": {
                    "campaign": _CAMPAIGN,
                    "negative": True,
                    "location": {"geoTargetConstant": "geoTargetConstants/2000"},
                }
            }
        },
        {
            "campaignCriterionOperation": {
                "create": {
                    "campaign": _CAMPAIGN,
                    "location": {"geoTargetConstant": "geoTargetConstants/1006"},
                    "bidModifier": 1.15,
                }
            }
        },
        {
            "campaignCriterionOperation": {
                "create": {
                    "campaign": _CAMPAIGN,
                    "location": {"geoTargetConstant": "geoTargetConstants/1007"},
                }
            }
        },
    ]
    assert {
        (row["setting"], row["action"], row["outcome"], row["count"]) for row in _rows(result)
    } == {
        ("locations", "remove", "updated", 1),
        ("excluded_locations", "add", "updated", 1),
        ("languages", "remove", "updated", 1),
        ("locations", "add", "updated", 2),
    }
    detail = audit.await_args.kwargs["operation_detail"]
    assert "Manchester" not in str(detail)


async def test_a_radius_and_a_bid_change_send_exact_values_and_an_equal_bid_is_already_set(
    monkeypatch,
) -> None:
    account = _Account([_location("2826", modifier=1.2), _location("1006", modifier=1.1)])
    args = _args(
        add_locations=[
            {"key": "2826", "bid_adjustment": 20},
            {"key": "1006", "bid_adjustment": -30},
        ],
        add_radius=[{"latitude": 51.5, "longitude": -0.12, "radius": 10, "units": "MILES"}],
        location_setting="PRESENCE",
    )

    display = await _display(monkeypatch, account, args)
    result, _audit = await _run(monkeypatch, account, args, display)

    assert account.mutates[-1]["mutateOperations"] == [
        {
            "campaignCriterionOperation": {
                "update": {"resourceName": f"{_C_CRITERIA}10~1006", "bidModifier": 0.7},
                "updateMask": "bidModifier",
            }
        },
        {
            "campaignCriterionOperation": {
                "create": {
                    "campaign": _CAMPAIGN,
                    "proximity": {
                        "geoPoint": {
                            "latitudeInMicroDegrees": 51_500_000,
                            "longitudeInMicroDegrees": -120_000,
                        },
                        "radius": 10.0,
                        "radiusUnits": "MILES",
                    },
                }
            }
        },
        {
            "campaignOperation": {
                "update": {
                    "resourceName": _CAMPAIGN,
                    "geoTargetTypeSetting": {"positiveGeoTargetType": "PRESENCE"},
                },
                "updateMask": "geoTargetTypeSetting.positiveGeoTargetType",
            }
        },
    ]
    outcomes = {(row["setting"], row["action"], row["outcome"]) for row in _rows(result)}
    assert ("locations", "change_bid", "already_set") in outcomes
    assert ("locations", "change_bid", "updated") in outcomes
    # The read-back finds the radius it sent, so the add isn't reported as unconfirmed.
    assert ("radius", "add", "updated") in outcomes
    changed = next(
        row
        for row in _rows(result)
        if row["outcome"] == "updated" and row["action"] == "change_bid"
    )
    assert changed["items"][0]["previous_bid_adjustment"] == 10


async def test_an_eu_location_on_a_campaign_that_hasnt_answered_sends_the_answer_with_it(
    monkeypatch,
) -> None:
    account = _Account([_location("2826")])
    account.eu_political = None
    args = _args(add_locations=[{"key": "2250", "name": "France"}])

    display = await _display(monkeypatch, account, args)
    assert _check(display)["eu_political_question"] is True
    assert _check(display)["item_problems"] == []

    result, _audit = await _run(monkeypatch, account, args, display)

    # The answer goes ahead of the location in one request Google applies whole.
    sent = account.mutates[-1]
    assert sent["validateOnly"] is False and sent["partialFailure"] is False
    assert sent["mutateOperations"] == [
        {
            "campaignOperation": {
                "update": {
                    "resourceName": _CAMPAIGN,
                    "containsEuPoliticalAdvertising": _NOT_POLITICAL,
                },
                "updateMask": "containsEuPoliticalAdvertising",
            }
        },
        {
            "campaignCriterionOperation": {
                "create": {
                    "campaign": _CAMPAIGN,
                    "location": {"geoTargetConstant": "geoTargetConstants/2250"},
                }
            }
        },
    ]
    assert {(row["setting"], row["action"], row["outcome"]) for row in _rows(result)} == {
        ("contains_eu_political_advertising", "set", "updated"),
        ("locations", "add", "updated"),
    }


async def test_a_campaign_that_has_answered_or_stays_outside_the_eu_isnt_asked_again(
    monkeypatch,
) -> None:
    answered = _Account([_location("2826")])
    args = _args(add_locations=[{"key": "2250"}])
    display = await _display(monkeypatch, answered, args)
    assert _check(display)["eu_political_question"] is False
    await _run(monkeypatch, answered, args, display)
    # The answer Google already holds is never changed.
    assert "campaignOperation" not in str(answered.mutates)
    # A yes that can't be sent is refused, not dropped.
    with pytest.raises(ModelRetry):
        await _display(
            monkeypatch,
            answered,
            _args(add_locations=[{"key": "2250"}], contains_eu_political_advertising=True),
        )

    unanswered = _Account([_location("2826")])
    unanswered.eu_political = None
    display = await _display(monkeypatch, unanswered, _args(add_locations=[{"key": "1006"}]))
    assert _check(display)["eu_political_question"] is False


async def test_a_location_swap_google_rejects_at_the_send_leaves_the_campaign_unchanged(
    monkeypatch,
) -> None:
    account = _Account(
        [_location("2826"), _location("2826", campaign="20")],
        rejected_at_send={"geoTargetConstants/1006": "This location isn't available."},
    )
    args = GoogleAdsUpdateTargetingRequest.model_validate(
        {
            "changes": [
                {
                    "campaign": _campaign(),
                    "remove_locations": [{"key": "2826"}],
                    "add_locations": [{"key": "1006"}],
                },
                {
                    "campaign": {"customer_id": "111", "campaign_id": "20", "label": "Peak"},
                    "add_locations": [{"key": "1007"}],
                },
            ]
        }
    ).model_dump(mode="json")
    display = await _display(monkeypatch, account, args)
    assert _check(display)["problem"] is None

    result, _audit = await _run(monkeypatch, account, args, display)

    held = {(_owner_id(row["resourceName"]), row["criterionId"]) for row in account.criteria}
    assert ("10", "2826") in held
    rows = {(row["campaign_id"], row["action"]): row for row in _rows(result)}
    assert {rows["10", "remove"]["outcome"], rows["10", "add"]["outcome"]} == {"failed"}
    assert "none were made" in rows["10", "remove"]["message"]
    assert rows["20", "add"]["outcome"] == "updated"


async def test_a_search_campaign_can_remove_a_language_but_not_add_one(monkeypatch) -> None:
    account = _Account([_location("2826"), _language("1039")], channel="SEARCH")
    args = _args(
        add_languages=[{"key": "1000", "name": "English"}],
        remove_languages=[{"key": "1039", "name": "Welsh"}],
    )

    display = await _display(monkeypatch, account, args)

    assert [item["field"] for item in _check(display)["item_problems"]] == ["add_languages"]
    # Only the removal reaches Google's dry run.
    assert account.mutates[-1]["mutateOperations"] == [
        {"campaignCriterionOperation": {"remove": f"{_C_CRITERIA}10~1039"}}
    ]

    result, _audit = await _run(monkeypatch, account, args, display)

    assert {(row["action"], row["outcome"]) for row in _rows(result)} == {
        ("add", "failed"),
        ("remove", "updated"),
    }
    assert "language" not in str(account.mutates[-1]["mutateOperations"][1:])


async def test_leaving_a_campaign_with_no_location_is_refused_on_the_card_and_after_approval(
    monkeypatch,
) -> None:
    account = _Account([_location("2826")])
    args = _args(exclude_locations=[{"key": "2826"}])

    display = await _display(monkeypatch, account, args)

    assert "no location" in _check(display)["problem"]
    assert account.mutates == []

    result, _audit = await _run(monkeypatch, account, args, display)

    assert account.mutates == []
    assert {row["outcome"] for row in _rows(result)} == {"failed"}


async def test_an_add_that_cant_be_sent_doesnt_count_as_the_location_left(monkeypatch) -> None:
    account = _Account([_location("2826")], rejected={"geoTargetConstants/1006": "Not allowed."})
    for added in ("1006", "999999"):
        args = _args(remove_locations=[{"key": "2826"}], add_locations=[{"key": added}])

        display = await _display(monkeypatch, account, args)
        assert "no location" in _check(display)["problem"]
        account.mutates.clear()

        result, _audit = await _run(monkeypatch, account, args, display)

        assert account.mutates == []
        assert {row["outcome"] for row in _rows(result)} == {"failed"}


async def test_a_location_removed_after_the_check_stops_the_last_location_removal(
    monkeypatch,
) -> None:
    account = _Account([_location("2826"), _location("1006")])
    args = _args(remove_locations=[{"key": "1006"}])
    display = await _display(monkeypatch, account, args)
    assert _check(display)["problem"] is None
    account.mutates.clear()

    # Someone removes the only other location between the check and the send.
    account.criteria = [_location("1006")]
    result, _audit = await _run(monkeypatch, account, args, display)

    assert account.mutates == []
    assert {row["outcome"] for row in _rows(result)} == {"failed"}


async def test_a_location_changed_since_approval_refuses_its_whole_swap(monkeypatch) -> None:
    account = _Account([_location("2826"), _location("1006")])
    args = _args(
        remove_locations=[{"key": "1006"}],
        add_locations=[{"key": "1007"}],
    )
    display = await _display(monkeypatch, account, args)

    account.criteria = [_location("2826")]
    result, _audit = await _run(monkeypatch, account, args, display)

    by_action = {row["action"]: row for row in _rows(result)}
    assert by_action["remove"]["error_code"] == "CHANGED_SINCE_APPROVAL"
    # The swap is one unit, so its add isn't sent alone.
    assert by_action["add"]["error_code"] == "CHANGED_SINCE_APPROVAL"
    assert account.mutates[-1]["validateOnly"] is True


async def test_a_campaign_google_couldnt_check_is_never_sent(monkeypatch) -> None:
    account = _Account([_location("2826")])
    args = _args(add_locations=[{"key": "1006"}])
    display = {"_checks": {"entries": {_CAMPAIGN: {"unavailable": True}}, "names": {}}}

    result, _audit = await _run(monkeypatch, account, args, display)

    assert account.mutates == []
    assert {row["outcome"] for row in _rows(result)} == {"failed"}


async def test_a_campaign_removed_since_approval_is_named_by_id_not_by_its_label(
    monkeypatch,
) -> None:
    account = _Account([_location("2826")])
    args = _args(add_locations=[{"key": "1006"}])
    display = await _display(monkeypatch, account, args)
    account.removed = True
    args["changes"][0]["campaign"]["label"] = "Text from the arguments"

    result, _audit = await _run(monkeypatch, account, args, display)

    assert account.mutates[1:] == []
    assert {row["campaign_name"] for row in _rows(result)} == {"10"}


async def test_googles_rejection_names_its_item_and_an_unknown_key_never_reaches_google(
    monkeypatch,
) -> None:
    account = _Account([_location("2826")], rejected={"geoTargetConstants/1006": "Not allowed."})
    args = _args(add_locations=[{"key": "1006"}, {"key": "999999"}])

    display = await _display(monkeypatch, account, args)

    problems = {item["key"]: item["message"] for item in _check(display)["item_problems"]}
    assert problems == {
        "1006": "Google says: Not allowed.",
        "999999": "Google Ads doesn't recognise this location.",
    }
    assert "999999" not in str(account.mutates[-1])


async def test_a_campaign_from_another_account_is_refused(monkeypatch) -> None:
    account = _Account([_location("2826")])
    args = _args(add_locations=[{"key": "1006"}])
    args["changes"][0]["campaign"]["customer_id"] = "222"

    with pytest.raises(ModelRetry):
        await _run(monkeypatch, account, args, {"_checks": {}})

    assert account.mutates == []


class _SuggestClient:
    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []

    async def post(self, path: str, **kwargs: Any) -> Any:
        if path.endswith("googleAds:searchStream"):
            # Only this read says a place needs the EU political answer; suggestions never do.
            assert "geo_target_constant.id IN (1006, 1007, 1014)" in kwargs["json"]["query"]
            constant = {
                "id": "1014",
                "name": "Manchester",
                "requireEuPoliticalAdvertisingDeclaration": True,
            }
            return [{"results": [{"geoTargetConstant": constant}]}]
        assert path == "geoTargetConstants:suggest"
        self.bodies.append(kwargs["json"])
        return {
            "geoTargetConstantSuggestions": [
                {
                    "searchTerm": "Manchester",
                    "reach": "2900000",
                    "geoTargetConstant": {
                        "resourceName": "geoTargetConstants/1006",
                        "id": "1006",
                        "name": "Manchester",
                        "countryCode": "GB",
                        "targetType": "City",
                        "canonicalName": "Manchester,England,United Kingdom",
                    },
                },
                {
                    "searchTerm": "Manchester",
                    "geoTargetConstant": {
                        "id": "1014",
                        "name": "Manchester",
                        "countryCode": "US",
                        "targetType": "City",
                        "canonicalName": "Manchester,New Hampshire,United States",
                    },
                },
                {
                    "searchTerm": "Leeds",
                    "geoTargetConstant": {"id": "1007", "name": "Leeds", "targetType": "City"},
                },
            ]
        }


async def test_search_returns_keys_regions_and_reach_for_every_name(monkeypatch) -> None:
    client = _SuggestClient()
    monkeypatch.setattr(search_module, "google_ads_client", AsyncMock(return_value=client))
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event",
        AsyncMock(return_value=uuid4()),
    )
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            active_context=ResolvedActiveContext(entries=(_entry(),)),
            workspace=SimpleNamespace(id=uuid4()),
            agent=SimpleNamespace(id=uuid4()),
            run=SimpleNamespace(id=uuid4()),
        ),
        tool_name="google_ads_search_targeting",
        tool_call_id="search-call",
    )

    result = await search_module.google_ads_search_targeting(
        ctx, "location", ["Manchester", "Leeds"], country_code="GB", limit=2
    )

    assert client.bodies == [
        {"locale": "en", "locationNames": {"names": ["Manchester", "Leeds"]}, "countryCode": "GB"}
    ]
    data = GoogleAdsTargetingSearchOutput.model_validate(result).results[0].data
    assert data.truncated is True
    assert [option.eu_political_declaration for option in data.options] == [False, True]
    assert (data.options[0].key, data.options[0].region, data.options[0].reach) == (
        "1006",
        "England, United Kingdom",
        2_900_000,
    )


async def test_a_pasted_list_finds_only_the_best_match_per_line(monkeypatch) -> None:
    client = _SuggestClient()
    monkeypatch.setattr(
        "integrations.google_ads.entity_resolvers.targeting.google_ads_client_for_principal",
        AsyncMock(return_value=client),
    )
    ctx = SimpleNamespace(
        db=None,
        actor=None,
        workspace=None,
        active_context=ResolvedActiveContext(entries=(_entry(),)),
    )

    pasted = await search_location_options(ctx, "Manchester\nLeeds\n", {}, 50, None)
    single = await search_location_options(ctx, "Manchester", {}, 50, None)

    assert [choice.value["key"] for choice in pasted.choices] == ["1006", "1007"]
    assert client.bodies[0]["locationNames"]["names"] == ["Manchester", "Leeds"]
    # One name lists every match, so the operator can choose between places with the same name.
    assert [choice.value["key"] for choice in single.choices] == ["1006", "1014", "1007"]


async def test_devices_and_a_weekday_schedule_go_in_one_approval_with_the_schedule_sent_whole(
    monkeypatch,
) -> None:
    account = _Account(
        [
            _location("2826"),
            _device("TABLET", "30002", modifier=1.2),
            _window("601", "MONDAY", 7, 22),
            _window("602", "TUESDAY", 7, 22),
            _window("603", "SATURDAY", 9, 17),
        ]
    )
    weekday = [
        {"day": "MONDAY", "start": "07:00", "end": "22:00"},
        {"day": "TUESDAY", "start": "07:00", "end": "22:00", "bid_adjustment": 10},
        {"day": "WEDNESDAY", "start": "08:00", "end": "20:00"},
    ]
    args = _args(
        devices=[
            {"device": "MOBILE", "bid_adjustment": -30},
            {"device": "TABLET", "excluded": True},
            {"device": "DESKTOP", "bid_adjustment": 0},
        ],
        ad_schedule=weekday,
    )

    display = await _display(monkeypatch, account, args)
    check = _check(display)
    assert check["problem"] is None and check["item_problems"] == []
    assert check["note"] is None
    # Desktop has no criterion and no adjustment is asked for, so it's already set.
    assert check["already_set"] == [{"field": "devices", "key": "DESKTOP"}]

    result, _audit = await _run(monkeypatch, account, args, display)

    # Removals come first, so the schedule's request goes before the shared one.
    schedule, devices = account.mutates[-2:]
    assert devices["partialFailure"] is True
    assert devices["mutateOperations"] == [
        {
            "campaignCriterionOperation": {
                "create": {
                    "campaign": _CAMPAIGN,
                    "device": {"type": "MOBILE"},
                    "bidModifier": 0.7,
                }
            }
        },
        {
            "campaignCriterionOperation": {
                "update": {"resourceName": f"{_C_CRITERIA}10~30002", "bidModifier": 0.0},
                "updateMask": "bidModifier",
            }
        },
    ]
    # Monday is kept, Tuesday's adjustment changes in place, and Saturday makes way for Wednesday.
    assert schedule["partialFailure"] is False
    assert schedule["mutateOperations"] == [
        {"campaignCriterionOperation": {"remove": f"{_C_CRITERIA}10~603"}},
        {
            "campaignCriterionOperation": {
                "update": {"resourceName": f"{_C_CRITERIA}10~602", "bidModifier": 1.1},
                "updateMask": "bidModifier",
            }
        },
        {
            "campaignCriterionOperation": {
                "create": {
                    "campaign": _CAMPAIGN,
                    "adSchedule": {
                        "dayOfWeek": "WEDNESDAY",
                        "startHour": 8,
                        "startMinute": "ZERO",
                        "endHour": 20,
                        "endMinute": "ZERO",
                    },
                }
            }
        },
    ]
    outcomes = {(row["setting"], row["action"], row["outcome"]) for row in _rows(result)}
    # The read-back sees the excluded tablet's zero modifier, so its change is confirmed.
    assert ("devices", "set", "updated") in outcomes
    assert ("devices", "set", "already_set") in outcomes
    assert {("ad_schedule", action, "updated") for action in ("remove", "change_bid", "add")} <= (
        outcomes
    )
    assert ("ad_schedule", "add", "already_set") in outcomes
    tablet = next(
        row for row in _rows(result) if row["setting"] == "devices" and row["outcome"] == "updated"
    )
    assert {item["name"]: item["bid_adjustment"] for item in tablet["items"]} == {
        "Mobile Phones": -30,
        "Tablets": -100,
    }


async def test_clearing_a_schedule_a_campaign_doesnt_have_is_already_set(monkeypatch) -> None:
    account = _Account([_location("2826")])
    args = _args(clear_ad_schedule=True)

    display = await _display(monkeypatch, account, args)
    result, _audit = await _run(monkeypatch, account, args, display)

    assert _check(display)["already_set"] == [{"field": "ad_schedule", "key": "ad_schedule"}]
    assert account.mutates == []
    assert [row["outcome"] for row in _rows(result)] == ["already_set"]


async def test_a_window_added_since_approval_refuses_the_whole_schedule(monkeypatch) -> None:
    account = _Account([_location("2826"), _window("601", "MONDAY", 7, 22)])
    args = _args(ad_schedule=[{"day": "MONDAY", "start": "09:00", "end": "17:00"}])
    display = await _display(monkeypatch, account, args)
    account.criteria.append(_window("602", "SUNDAY", 9, 17))

    result, _audit = await _run(monkeypatch, account, args, display)

    assert {row["outcome"] for row in _rows(result)} == {"failed"}
    assert {row["error_code"] for row in _rows(result)} == {"CHANGED_SINCE_APPROVAL"}
    assert [body["validateOnly"] for body in account.mutates] == [True]


async def test_a_bidding_strategy_that_ignores_adjustments_is_noted_but_not_blocked(
    monkeypatch,
) -> None:
    account = _Account([_location("2826")], strategy="TARGET_ROAS")
    args = _args(
        devices=[{"device": "MOBILE", "bid_adjustment": -30}],
        ad_schedule=[{"day": "MONDAY", "start": "00:00", "end": "24:00", "bid_adjustment": 10}],
    )

    check = _check(await _display(monkeypatch, account, args))

    assert check["problem"] is None
    assert "device and time bid adjustments" in check["note"]
    assert check["ad_schedule"] == []


def test_overlapping_schedule_windows_are_refused() -> None:
    with pytest.raises(ValueError, match="overlap"):
        _args(
            ad_schedule=[
                {"day": "MONDAY", "start": "07:00", "end": "12:15"},
                {"day": "MONDAY", "start": "12:00", "end": "22:00"},
            ]
        )


async def test_an_observed_audience_and_an_age_exclusion_go_in_one_approval(monkeypatch) -> None:
    account = _Account([_location("2826")])
    account.restrictions = [{"targetingDimension": "TOPIC", "bidOnly": False}]
    account.ad_group_criteria = [
        _demographic("AGE_RANGE", "AGE_RANGE_18_24", "701", modifier=1.1),
        _demographic("GENDER", "FEMALE", "702", negative=True),
    ]
    ad_group = {"customer_id": "111", "campaign_id": "10", "ad_group_id": "20", "label": "Shoes"}
    args = GoogleAdsUpdateTargetingRequest.model_validate(
        {
            "changes": [
                {
                    "campaign": _campaign(),
                    "add_audiences": [
                        {"kind": "user_interest", "key": "80432", "bid_adjustment": 20}
                    ],
                    "audience_mode": "OBSERVATION",
                },
                {
                    "ad_group": ad_group,
                    "demographics": [
                        {"dimension": "AGE_RANGE", "value": "AGE_RANGE_18_24", "excluded": True},
                        # 0 on an excluded value includes it again.
                        {"dimension": "GENDER", "value": "FEMALE", "bid_adjustment": 0},
                    ],
                },
            ]
        }
    ).model_dump(mode="json")

    display = await _display(monkeypatch, account, args)
    entries = display["_checks"]["entries"]
    assert entries[_CAMPAIGN]["item_problems"] == [] and entries[_AD_GROUP]["problem"] is None
    assert display["_checks"]["names"]["audiences"] == {"user_interest:80432": "Running Shoes"}

    result, _audit = await _run(monkeypatch, account, args, display)

    shared, age_move = account.mutates[-2:]
    assert shared["mutateOperations"] == [
        {
            "campaignCriterionOperation": {
                "create": {
                    "campaign": _CAMPAIGN,
                    "userInterest": {"userInterestCategory": "customers/111/userInterests/80432"},
                    "bidModifier": 1.2,
                }
            }
        },
        # Audience mode is merged into the live list, so the topic restriction is kept.
        {
            "campaignOperation": {
                "update": {
                    "resourceName": _CAMPAIGN,
                    "targetingSetting": {
                        "targetRestrictions": [
                            {"targetingDimension": "AUDIENCE", "bidOnly": True},
                            {"targetingDimension": "TOPIC", "bidOnly": False},
                        ]
                    },
                },
                "updateMask": "targetingSetting.targetRestrictions",
            }
        },
        {"adGroupCriterionOperation": {"remove": f"{_AG_CRITERIA}20~702"}},
    ]
    # Google can't flip a criterion to excluded, so the age range moves in one atomic request.
    assert age_move["partialFailure"] is False
    assert age_move["mutateOperations"] == [
        {"adGroupCriterionOperation": {"remove": f"{_AG_CRITERIA}20~701"}},
        {
            "adGroupCriterionOperation": {
                "create": {
                    "adGroup": _AD_GROUP,
                    "negative": True,
                    "ageRange": {"type": "AGE_RANGE_18_24"},
                }
            }
        },
    ]
    rows = {(row["setting"], row["action"], row["outcome"]): row for row in _rows(result)}
    assert set(rows) == {
        ("audiences", "add", "updated"),
        ("audience_mode", "set", "updated"),
        ("demographics", "set", "updated"),
    }
    demographics = rows["demographics", "set", "updated"]
    assert demographics["ad_group_name"] == "Men's Trail Shoes"
    assert [
        (item["name"], item["previous_bid_adjustment"], item["bid_adjustment"])
        for item in demographics["items"]
    ] == [("Age 18\u201324", 10, -100), ("Gender Female", -100, 0)]


async def test_performance_max_excludes_an_income_range_but_refuses_a_bid_adjustment(
    monkeypatch,
) -> None:
    account = _Account([_location("2826")], channel="PERFORMANCE_MAX")
    args = _args(
        demographics=[
            {"dimension": "INCOME_RANGE", "value": "INCOME_RANGE_0_50", "excluded": True},
            {"dimension": "INCOME_RANGE", "value": "INCOME_RANGE_90_UP", "bid_adjustment": 20},
        ]
    )

    display = await _display(monkeypatch, account, args)

    assert _check(display)["item_problems"] == [
        {
            "field": "demographics",
            "key": "INCOME_RANGE:INCOME_RANGE_90_UP",
            "message": tool_module._PMAX_DEMOGRAPHIC_BIDS,
        }
    ]

    result, _audit = await _run(monkeypatch, account, args, display)

    # The adjustment never reaches Google, in the dry run or the send.
    assert [body["mutateOperations"] for body in account.mutates] == [
        [
            {
                "campaignCriterionOperation": {
                    "create": {
                        "campaign": _CAMPAIGN,
                        "negative": True,
                        "incomeRange": {"type": "INCOME_RANGE_0_50"},
                    }
                }
            }
        ]
    ] * 2
    assert [(row["outcome"], [item["name"] for item in row["items"]]) for row in _rows(result)] == [
        ("updated", ["Household Income Lower 50%"]),
        ("failed", ["Household Income Top 10%"]),
    ]


async def test_an_audience_google_doesnt_know_never_reaches_google(monkeypatch) -> None:
    account = _Account([_location("2826")])
    args = _args(add_audiences=[{"kind": "user_list", "key": "999"}])

    display = await _display(monkeypatch, account, args)

    assert _check(display)["item_problems"] == [
        {
            "field": "add_audiences",
            "key": "user_list:999",
            "message": "Google Ads doesn't recognise this audience in this account.",
        }
    ]
    assert account.mutates == []


def test_an_ad_group_entry_cant_change_campaign_settings() -> None:
    ad_group = {"customer_id": "111", "campaign_id": "10", "ad_group_id": "20", "label": "Shoes"}
    with pytest.raises(ValueError, match="add_locations can only change on a campaign"):
        GoogleAdsUpdateTargetingRequest.model_validate(
            {"changes": [{"ad_group": ad_group, "add_locations": [{"key": "1006"}]}]}
        )


class _AudienceSearchClient:
    def __init__(self) -> None:
        self.queries: list[str] = []

    async def post(self, path: str, **kwargs: Any) -> Any:
        query = kwargs["json"]["query"]
        self.queries.append(query)
        if "FROM user_interest" in query:
            row = {"userInterestId": "80432", "name": "Running Shoes", "taxonomyType": "IN_MARKET"}
            return [{"results": [{"userInterest": row}]}]
        if "FROM user_list" in query:
            return [{"results": [{"userList": {"id": "7", "name": "Mum's Running Club"}}]}]
        return [{"results": []}]


async def test_an_audience_search_matches_any_case_and_escapes_the_name(monkeypatch) -> None:
    client = _AudienceSearchClient()
    monkeypatch.setattr(search_module, "google_ads_client", AsyncMock(return_value=client))
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event",
        AsyncMock(return_value=uuid4()),
    )
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            active_context=ResolvedActiveContext(entries=(_entry(),)),
            workspace=SimpleNamespace(id=uuid4()),
            agent=SimpleNamespace(id=uuid4()),
            run=SimpleNamespace(id=uuid4()),
        ),
        tool_name="google_ads_search_targeting",
        tool_call_id="search-call",
    )

    result = await search_module.google_ads_search_targeting(ctx, "audience", ["Mum's (run)"])

    # The quote can't end the GAQL string, and the brackets can't group the pattern.
    assert "REGEXP_MATCH '(?i).*Mum\\'s \\\\(run\\\\).*'" in client.queries[0]
    options = GoogleAdsTargetingSearchOutput.model_validate(result).results[0].data.options
    assert [(option.kind, option.key, option.category) for option in options] == [
        ("user_list", "7", "Your Data"),
        ("user_interest", "80432", "In-Market"),
    ]
