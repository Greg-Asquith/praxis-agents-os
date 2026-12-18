# apps/api/tests/integrations/meta_ads/test_launch_campaign.py

"""Launching a Meta campaign: build order, where a build stops, and what it reports as on."""

import asyncio
import json
import time
from dataclasses import replace
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qsl
from uuid import uuid4

import httpx2
import pytest
from pydantic import ValidationError
from pydantic_ai import ModelRetry

from integrations.meta_ads import throttle
from integrations.meta_ads.access import account_access_problem, asset_access_problem
from integrations.meta_ads.client import MetaAdsClient
from integrations.meta_ads.operations import (
    create_ads as create_ads_module,
    launch_campaign as launch_module,
)
from integrations.meta_ads.operations.create_ad_set import EuNames
from integrations.meta_ads.operations.create_campaign import plan_campaign
from integrations.meta_ads.operations.creatives import CreativeImage
from integrations.meta_ads.operations.launch_campaign import (
    AdSetTerms,
    launch_campaign,
    launch_intent_groups,
    launch_problems,
    plan_launch,
)
from integrations.meta_ads.tools import launch_campaign as tool_module
from integrations.meta_ads.tools.launch_campaign import DEFINITION, meta_ads_launch_campaign
from integrations.meta_ads.tools.schemas.campaigns import MetaAdsCreateCampaignRequest
from integrations.meta_ads.tools.schemas.launch import (
    MetaAdsLaunchCampaignOutput,
    MetaAdsLaunchCampaignRequest,
)
from integrations.meta_ads.tools.utils import ad_preparation as preparation_module
from integrations.meta_ads.tools.utils.mutation_evidence import (
    audit_status,
    meta_ads_account_target,
    terminal_operation_detail,
)
from services.audit_events import AuditStatus, PendingIntegrationOperationDetail
from services.integrations.files import FileReference
from tests.integrations.meta_ads.support import (
    GRAPH_EDGES,
    FakeGraph,
    context_entry,
    echoed,
    obj,
    runtime_ctx,
    static_token,
    write_tool_context,
)
from tests.integrations.meta_ads.test_create_ads import FACEBOOK_POST, file_source

PAGE = {"account_id": "123", "page_id": "11", "label": "Acme"}
IMAGE = {
    "entity_kind": "meta_ads_media",
    "account_id": "123",
    "media_type": "image",
    "image_hash": "abc",
    "label": "hero.jpg",
}
THROTTLE_HEADERS = {
    "x-business-use-case-usage": json.dumps(
        {
            "123": [
                {"type": "ads_management", "call_count": 100, "estimated_time_to_regain_access": 5}
            ]
        }
    )
}


def ad_set(key: str, name: str, **overrides) -> dict:
    return {
        "key": key,
        "name": name,
        "goal": "website_conversions",
        "targeting": {"locations": [{"kind": "country", "key": "GB"}]},
        "pixel": {"account_id": "123", "pixel_id": "77", "label": "Shop Pixel"},
        "conversion_event": "PURCHASE",
        **overrides,
    }


def ad(name: str, *keys: str, **overrides) -> dict:
    return {
        "name": name,
        "ad_set_keys": list(keys),
        "format": "image",
        "primary_text": "Spring sale on now",
        "headline": "20% off",
        "media": IMAGE,
        **overrides,
    }


def launch(**overrides) -> MetaAdsLaunchCampaignRequest:
    values = {
        "campaign": {
            "name": "Spring Sale",
            "objective": "sales",
            "budget": {"mode": "campaign_daily", "amount": "60"},
        },
        "ad_sets": [ad_set("prospecting", "Prospecting"), ad_set("retargeting", "Retargeting")],
        "ads": [ad("Hero", "prospecting"), ad("Offer", "retargeting")],
        "page": PAGE,
        "link": "https://shop.example.com/spring",
        **overrides,
    }
    return MetaAdsLaunchCampaignRequest.model_validate(values)


def plan(request: MetaAdsLaunchCampaignRequest, sources=()):
    return plan_launch(
        request,
        campaign=plan_campaign(request.campaign, currency="GBP", start_time=None, end_time=None),
        currency="GBP",
        terms={item.key: AdSetTerms(None, None, EuNames("not_needed")) for item in request.ad_sets},
        sources=list(sources),
        media={("image", "abc"): CreativeImage("abc")},
    )


ASSETS = {
    "promote_pages": [{"id": "11", "name": "Acme"}],
    "adspixels": [{"id": "77", "name": "Shop Pixel"}],
    "adimages": [{"hash": "abc", "name": "hero.jpg", "status": "ACTIVE"}],
    "minimum_budgets": [],
}


class LaunchGraph(FakeGraph):
    """Serves the account's assets, dry-runs and creates objects by name, and reads them back."""

    def __init__(self, behaviour=None, fail_reads=(), refuse_reads=()):
        super().__init__(
            [],
            account={"currency": "GBP", "timezone_name": "Europe/London", "min_daily_budget": 100},
        )
        self.behaviour = behaviour or {}
        self.fail_reads = set(fail_reads)
        self.refuse_reads = set(refuse_reads)
        self.creates: list[tuple[str, dict[str, str]]] = []
        self.next_id = 900

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path.split("/")[2:]
        if request.method == "POST" and path[0] == "act_123":
            return self.create(request, path[1])
        if len(path) == 2 and path[1] in self.refuse_reads:
            error = {"code": 200, "message": "Permissions error", "fbtrace_id": "trace-7"}
            return httpx2.Response(403, json={"error": error}, request=request)
        if len(path) == 2 and path[1] in ASSETS:
            return httpx2.Response(200, json={"data": ASSETS[path[1]]}, request=request)
        if len(path) == 2 and path[1] in self.fail_reads:
            error = {"code": 1, "message": "An unknown error occurred", "fbtrace_id": "t"}
            return httpx2.Response(500, json={"error": error}, request=request)
        return super().handle(request)

    def create(self, request: httpx2.Request, edge: str) -> httpx2.Response:
        form = dict(parse_qsl(request.content.decode()))
        behaviour = self.behaviour.get(form["name"], "apply")
        if "execution_options" in form:
            if behaviour == "reject_dry_run":
                error = {"code": 100, "error_user_msg": "The link is broken.", "fbtrace_id": "t"}
                return httpx2.Response(400, json={"error": error}, request=request)
            return httpx2.Response(200, json={"success": True}, request=request)
        self.creates.append((edge, form))
        if behaviour == "throttle":
            error = {"code": 613, "error_subcode": 1487742, "fbtrace_id": "t"}
            return httpx2.Response(
                400, json={"error": error}, headers=THROTTLE_HEADERS, request=request
            )
        for _ in range(2 if behaviour == "lose_reply_twice" else 1):
            object_id = self.add(edge, form)
        if behaviour == "lose_reply_twice":
            raise httpx2.ReadTimeout("lost", request=request)
        return httpx2.Response(200, json={"id": object_id}, request=request)

    def add(self, edge: str, form: dict[str, str]) -> str:
        object_id = str(self.next_id)
        self.next_id += 1
        # Meta can show an object on even though it was sent paused.
        status = "ACTIVE" if self.behaviour.get(form["name"]) == "switch_on" else form["status"]
        row = obj(
            object_id,
            GRAPH_EDGES[edge],
            name=form["name"],
            status=status,
            created_time="2099-01-01T00:00:00+0000",
            **echoed(form),
        )
        if self.behaviour.get(form["name"]) == "change_budget":
            row["daily_budget"] = str(int(form["daily_budget"]) * 10)
        if edge == "adsets":
            row["campaign_id"] = form["campaign_id"]
        if edge == "ads":
            creative = json.loads(form["creative"])
            if self.behaviour.get(form["name"]) == "ai_change":
                features = creative["degrees_of_freedom_spec"]["creative_features_spec"]
                features["inline_comment"] = {"enroll_status": "OPT_IN"}
            row.update(
                adset_id=form["adset_id"],
                campaign_id=self.objects[form["adset_id"]]["campaign_id"],
                effective_status="PENDING_REVIEW",
                creative={"id": f"5{object_id}", **creative},
            )
        self.objects[object_id] = row
        return object_id

    def created(self, edge: str) -> list[dict[str, str]]:
        return [form for sent_edge, form in self.creates if sent_edge == edge]


async def run_launch(
    graph: LaunchGraph, request: MetaAdsLaunchCampaignRequest, *, deadline=None, launch_plan=None
):
    launch_plan = launch_plan or plan(request)
    # Checkpoints need an audited write; the tool tests below record them for real.
    checkpoints = patch.object(launch_module, "checkpoint_integration_operation", AsyncMock())
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(graph.handle)) as http:
        with checkpoints:
            run = await launch_campaign(
                MetaAdsClient(static_token, client=http),
                account_id="123",
                currency="GBP",
                scope_label="Account 123",
                plan=launch_plan,
                deadline=time.monotonic() + 60 if deadline is None else deadline,
            )
    pending = PendingIntegrationOperationDetail(
        target=meta_ads_account_target(context_entry("123")),
        intent_groups=launch_intent_groups(launch_plan),
    )
    # The ledger must account for every intent recorded before the build.
    detail = terminal_operation_detail(pending, run.ledger(), identity_key="key")
    return run, audit_status(detail)


async def test_a_launch_builds_every_level_paused_and_turns_nothing_on():
    graph = LaunchGraph()

    run, status = await run_launch(graph, launch())

    assert [form["status"] for form in graph.created("campaigns")] == ["PAUSED"]
    assert [form["status"] for form in graph.created("adsets")] == ["PAUSED", "PAUSED"]
    assert [form["status"] for form in graph.created("ads")] == ["PAUSED", "PAUSED"]
    assert graph.posts == []
    assert (run.state, status) == ("paused", AuditStatus.SUCCESS)


async def test_a_rejected_ad_set_skips_its_ads_while_the_rest_is_built():
    graph = LaunchGraph({"Prospecting": "reject_dry_run"})

    run, status = await run_launch(graph, launch())

    assert [form["name"] for form in graph.created("adsets")] == ["Retargeting"]
    assert [form["name"] for form in graph.created("ads")] == ["Offer"]
    assert run.ads[0].skip_code == "AD_SET_NOT_CREATED"
    assert (run.state, status) == ("partial", AuditStatus.PARTIAL)


async def test_a_rejected_ad_fails_alone_and_its_siblings_are_still_created():
    graph = LaunchGraph({"Hero": "reject_dry_run"})
    request = launch(
        ads=[ad("Hero", "prospecting"), ad("Extra", "prospecting"), ad("Offer", "retargeting")]
    )

    run, status = await run_launch(graph, request)

    assert [form["name"] for form in graph.created("ads")] == ["Extra", "Offer"]
    assert "The link is broken." in (run.ads[0].skip_message or "")
    assert (run.state, status) == ("partial", AuditStatus.PARTIAL)


async def test_an_unsettled_ad_set_create_stops_the_build_and_reports_the_state_unknown():
    graph = LaunchGraph({"Prospecting": "lose_reply_twice"})

    run, status = await run_launch(graph, launch())

    assert [form["name"] for form in graph.created("adsets")] == ["Prospecting"]
    assert graph.created("ads") == []
    # A lost reply never reads as a safe, paused build.
    assert (run.stopped, run.state, status) == ("unverified", "unknown", AuditStatus.UNVERIFIED)


async def test_an_unclear_ad_holds_back_the_ads_queued_behind_it(monkeypatch):
    monkeypatch.setattr(create_ads_module, "_CONCURRENCY", 1)
    graph = LaunchGraph({"Hero": "lose_reply_twice"})
    request = launch(
        ads=[ad("Hero", "prospecting"), ad("Extra", "prospecting"), ad("Offer", "retargeting")]
    )

    run, status = await run_launch(graph, request)

    assert [form["name"] for form in graph.created("ads")] == ["Hero"]
    assert run.ads[1].skip_code == "NOT_DISPATCHED"
    assert (run.stopped, run.state, status) == ("unverified", "unknown", AuditStatus.UNVERIFIED)


async def test_a_throttled_create_stops_the_build_with_metas_wait_time():
    graph = LaunchGraph({"Prospecting": "throttle"})

    run, _status = await run_launch(graph, launch())

    assert [form["name"] for form in graph.created("adsets")] == ["Prospecting"]
    assert run.stopped == "throttled"
    assert "Try again in 5 minutes" in run.message
    # The throttle stops the read-back too, so the created campaign's switch isn't confirmed.
    assert run.state == "unknown"


async def test_an_object_meta_shows_switched_on_is_reported_on():
    graph = LaunchGraph({"Offer": "switch_on"})

    run, _status = await run_launch(graph, launch())

    assert [form["status"] for form in graph.created("ads")] == ["PAUSED", "PAUSED"]
    assert run.state == "on"


async def test_an_automatic_change_meta_turned_on_keeps_the_build_from_reading_as_ready():
    graph = LaunchGraph({"Offer": "ai_change"})

    run, _status = await run_launch(graph, launch())

    assert run.state == "unknown"


async def test_no_create_starts_after_the_deadline_and_queued_ads_are_held_back(monkeypatch):
    graph = LaunchGraph()
    expired = time.monotonic()

    run, _status = await run_launch(graph, launch(), deadline=expired)

    assert graph.creates == []
    assert run.stopped == "deadline"

    # The deadline passes while the first ads are in flight, so no queued ad starts.
    request = launch(
        ads=[ad(f"Ad {index}", "prospecting") for index in range(6)] + [ad("Offer", "retargeting")]
    )
    graph = LaunchGraph()
    clock = iter([0.0] * 4 + [float("inf")] * 10)
    monkeypatch.setattr(create_ads_module, "monotonic", lambda: next(clock))

    run, status = await run_launch(graph, request)

    assert len(graph.created("ads")) == 4
    assert [item.skip_code for item in run.ads[4:6]] == ["NOT_DISPATCHED"] * 2
    assert (run.stopped, run.state, status) == ("deadline", "partial", AuditStatus.PARTIAL)


def test_ad_sets_are_checked_against_the_campaign_the_launch_creates():
    # The campaign holds the budget, so an ad set budget is refused before anything exists.
    request = launch(
        ad_sets=[
            ad_set("prospecting", "Prospecting", budget={"kind": "daily", "amount": "20"}),
            ad_set("retargeting", "Retargeting"),
        ]
    )

    assert launch_problems(request) == [
        "Prospecting: This campaign holds the budget, so leave the ad set's budget out."
    ]


# The account values the approval card showed, as LaunchGraph reports them.
REVIEWED_ACCOUNT = {"_currency": "GBP", "_timezone": "Europe/London"}


async def run_tool(monkeypatch, graph: LaunchGraph, request: MetaAdsLaunchCampaignRequest, **kw):
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(graph.handle))
    ctx, audit = write_tool_context(
        monkeypatch,
        http,
        tool_name="meta_ads_launch_campaign",
        proposed=request.model_dump(mode="json"),
        reviewed={**REVIEWED_ACCOUNT, **kw.get("reviewed", {})},
        tool_modules=(tool_module, preparation_module),
    )
    async with http:
        result = await meta_ads_launch_campaign(ctx, **dict(request))
    MetaAdsLaunchCampaignOutput.model_validate(result)
    return result["results"][0], audit


async def test_one_approval_checks_then_builds_the_whole_campaign_paused(monkeypatch):
    graph = LaunchGraph()

    entry, audit = await run_tool(monkeypatch, graph, launch())

    data = entry["data"]
    # The campaign is dry-run at preparation, before the pending event and any create.
    assert graph.creates[0][0] == "campaigns"
    assert audit.await_args_list[0].kwargs["status"] == AuditStatus.PENDING
    assert data["state"] == "paused"
    # Each row carries the switch Meta shows, not the one requested.
    rows = [data["campaign"], *data["ad_sets"], *data["ads"]]
    assert {row["status"] for row in rows} == {"PAUSED"}
    # Created references come back, so the step tools can extend the campaign.
    assert data["campaign"]["campaign"]["campaign_id"] == data["ad_sets"][0]["campaign_id"]
    assert {row["ad_set_key"]: row["adset_id"] for row in data["ads"]} == {
        row["key"]: row["adset_id"] for row in data["ad_sets"]
    }
    # Each parent's ID is recorded before anything is created in it, for recovery.
    checkpoints = [
        checkpoint.references
        for call in audit.await_args_list[1:-1]
        for checkpoint in call.kwargs["checkpoints"]
    ]
    assert checkpoints[0] == {"campaign_id": data["campaign"]["campaign_id"]}
    assert [item["adset_id"] for item in checkpoints[1:]] == [
        row["adset_id"] for row in data["ad_sets"]
    ]
    assert audit.await_args_list[-1].kwargs["status"] == AuditStatus.SUCCESS


async def test_a_budget_meta_shows_differently_from_the_approval_marks_the_build(monkeypatch):
    graph = LaunchGraph({"Spring Sale": "change_budget"})

    entry, audit = await run_tool(monkeypatch, graph, launch())

    # Approved at 60 a day; Meta shows 600, so the build can't read as safely paused.
    campaign = entry["data"]["campaign"]
    assert (entry["data"]["state"], campaign["verified"]) == ("unknown", False)
    assert "600 GBP daily, not 60 GBP daily" in campaign["message"]
    assert audit.await_args_list[-1].kwargs["status"] == AuditStatus.UNVERIFIED


async def test_a_build_that_cant_be_read_back_is_unknown_on_the_card_and_in_audit(monkeypatch):
    graph = LaunchGraph(fail_reads={"ads"})

    entry, audit = await run_tool(monkeypatch, graph, launch())

    assert len(graph.created("ads")) == 2
    assert entry["data"]["state"] == "unknown"
    assert {row["status"] for row in entry["data"]["ads"]} == {None}
    assert audit.await_args_list[-1].kwargs["status"] == AuditStatus.UNVERIFIED


def test_an_approval_that_asks_to_go_live_is_refused_before_any_write():
    values = {**launch().model_dump(mode="json"), "go_live": True}
    tool = DEFINITION.to_pydantic_tool(policy="approval")

    # Fresh calls and resumed approvals pass the tool's arguments; edits pass the input model.
    with pytest.raises(ValidationError):
        tool.function_schema.validator.validate_python(values)
    with pytest.raises(ValidationError):
        MetaAdsLaunchCampaignRequest.model_validate(values)


async def test_a_preparation_rejection_creates_nothing(monkeypatch):
    graph = LaunchGraph({"Spring Sale": "reject_dry_run"})

    entry, audit = await run_tool(monkeypatch, graph, launch())

    assert entry["status"] == "error"
    assert "The link is broken." in entry["error_message"]
    assert graph.creates == []
    assert all(call.kwargs["status"] != AuditStatus.PENDING for call in audit.await_args_list)


async def test_usage_at_three_quarters_of_the_hourly_allowance_fails_fast(monkeypatch):
    graph = LaunchGraph()
    usage = {"type": "ads_management", "call_count": 80, "estimated_time_to_regain_access": 12}
    throttle.record_usage("123", {"x-business-use-case-usage": json.dumps({"123": [usage]})})

    entry, _audit = await run_tool(monkeypatch, graph, launch())

    assert entry["status"] == "error"
    assert "12 minutes" in entry["error_message"]
    assert graph.creates == []


async def test_a_stalled_image_upload_stops_the_build_at_its_deadline(monkeypatch):
    posts = []

    class StalledUpload(LaunchGraph):
        async def respond(self, request: httpx2.Request) -> httpx2.Response:
            if request.method == "POST" and request.url.path.endswith("/adimages"):
                posts.append(request)
                await asyncio.Event().wait()
            return LaunchGraph.handle(self, request)

    graph = StalledUpload()
    graph.handle = graph.respond
    source = file_source()
    monkeypatch.setattr(
        "integrations.meta_ads.operations.upload_media.read_pinned_file_source",
        AsyncMock(return_value=b"image"),
    )
    image = FileReference(entity_id=source.file.id, label="spring.png").model_dump(mode="json")
    request = launch(ads=[ad("Hero", "prospecting", media=image), ad("Offer", "retargeting")])

    run, status = await run_launch(
        graph, request, launch_plan=plan(request, [source]), deadline=time.monotonic() + 0.5
    )

    # The image may have reached Meta, so nothing is sent again and no ad is created.
    assert len(posts) == 1
    assert graph.created("ads") == []
    assert len(graph.created("adsets")) == 2
    assert (run.stopped, status) == ("unverified", AuditStatus.UNVERIFIED)


async def test_a_file_changed_after_approval_fails_in_preparation(monkeypatch):
    graph = LaunchGraph()
    source = file_source()
    monkeypatch.setattr(preparation_module, "resolve_media_source", AsyncMock(return_value=source))
    image = FileReference(entity_id=source.file.id, label="spring.png").model_dump(mode="json")
    request = launch(ads=[ad("Hero", "prospecting", media=image), ad("Offer", "retargeting")])
    stale = {**source.approval_details(), "revision_id": str(uuid4())}

    entry, _audit = await run_tool(monkeypatch, graph, request, reviewed={"_files": [stale]})

    assert entry["error_code"] == "source_changed"
    assert graph.creates == []


async def test_an_asset_from_another_ad_account_cant_be_named():
    other_pixel = {"account_id": "456", "pixel_id": "88", "label": "Their Pixel"}
    values = launch().model_dump(mode="json")
    values["ad_sets"][0]["pixel"] = other_pixel
    entry = replace(context_entry("123"), write_allowed=True)

    with pytest.raises(ModelRetry, match="one ad account"):
        await tool_module._validate_args(runtime_ctx(entry), **values)


async def test_a_page_the_account_cant_advertise_as_is_refused_before_approval(monkeypatch):
    other_page = {**PAGE, "page_id": "99", "label": "Other Page"}
    values = launch(page=other_page).model_dump(mode="json")
    entry = replace(context_entry("123"), write_allowed=True)
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(LaunchGraph().handle))

    async def client(*_args, **_kwargs):
        return MetaAdsClient(static_token, client=http)

    monkeypatch.setattr(tool_module, "meta_ads_client_for_principal", client)

    async with http:
        with pytest.raises(ModelRetry, match="can't advertise as the Facebook Page Other Page"):
            await tool_module._validate_args(runtime_ctx(entry), **values)


async def approval_display(monkeypatch, graph: LaunchGraph, values: dict) -> dict:
    """Checks the proposal as the runtime does before approval, then builds the card's draft."""
    entry = replace(context_entry("123"), write_allowed=True)
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(graph.handle))

    async def client(*_args, **_kwargs):
        return MetaAdsClient(static_token, client=http)

    async def echo(_deps, _kind, _field, references):
        return [reference.model_dump(mode="json") for reference in references]

    monkeypatch.setattr(tool_module, "meta_ads_client_for_principal", client)
    monkeypatch.setattr(tool_module, "hydrate_references", echo)
    async with http:
        await tool_module._validate_args(runtime_ctx(entry), **values)
        return await tool_module._approval_display_args(runtime_ctx(entry).deps, values)


async def test_a_refused_pixel_keeps_the_draft_on_the_card_and_nothing_is_built(monkeypatch):
    values = launch().model_dump(mode="json")

    # The refusal goes to the card, not back to the agent to retry.
    display = await approval_display(monkeypatch, LaunchGraph(refuse_reads={"adspixels"}), values)

    problem = display["_access_problem"]
    assert (problem["category"], problem["fixer"]) == ("denied", "business_admin")
    assert (problem["asset_label"], problem["code"], problem["trace"]) == (
        "Shop Pixel",
        200,
        "trace-7",
    )
    assert MetaAdsCreateCampaignRequest.model_validate(display["campaign"]) == launch().campaign

    # An approval of the card that still showed the problem sends nothing.
    built = LaunchGraph()
    result, _audit = await run_tool(
        monkeypatch, built, launch(), reviewed={"_access_problem": problem}
    )
    assert built.creates == []
    assert result["status"] == "error"
    assert "Access wasn't confirmed" in result["error_message"]


@pytest.mark.parametrize(
    ("metadata", "category", "fixer"),
    [
        ({"account_status": "DISABLED"}, "account", "business_admin"),
        (
            {"account_status": "ACTIVE", "token_permissions": ["ads_read"]},
            "grant",
            "connection_owner",
        ),
        (
            {
                "account_status": "ACTIVE",
                "token_permissions": ["ads_management"],
                "tasks": ["ANALYZE"],
            },
            "account",
            "business_admin",
        ),
    ],
)
async def test_a_read_only_account_reaches_the_card_with_who_can_fix_it(metadata, category, fixer):
    entry = replace(context_entry("123"), permissions_metadata=metadata)

    await tool_module._validate_args(runtime_ctx(entry), **launch().model_dump(mode="json"))

    problem = account_access_problem(entry)
    assert problem is not None
    assert (problem.category, problem.fixer) == (category, fixer)


@pytest.mark.parametrize(("more", "category"), [(True, "incomplete"), (False, "missing")])
async def test_a_list_meta_cut_short_cant_prove_an_asset_is_missing(more, category):
    async def read():
        return [], more

    problem = await asset_access_problem(
        kind="page", wanted={"11": "Acme"}, read=read, id_of=lambda page: page, operation="check"
    )

    assert problem is not None
    assert problem.category == category


async def test_evidence_for_a_launch_at_the_maximum_size_stays_within_the_bound():
    regions = [
        {"kind": "region", "key": f"{index:032d}", "country_code": "GB"} for index in range(200)
    ]
    cards = [
        {"media": {**IMAGE, "image_hash": f"h{index}"}, "headline": "20% off"}
        for index in range(10)
    ]
    keys = [f"ad_set_{index}" for index in range(10)]
    request = launch(
        ad_sets=[ad_set(key, key, targeting={"locations": regions}) for key in keys],
        ads=[
            ad(
                f"Ad {index}",
                keys[index % 10],
                format="carousel",
                media=None,
                headline=None,
                cards=cards,
            )
            for index in range(50)
        ],
    )
    launch_plan = plan_launch(
        request,
        campaign=plan_campaign(request.campaign, currency="GBP", start_time=None, end_time=None),
        currency="GBP",
        terms={key: AdSetTerms(None, None, EuNames("not_needed")) for key in keys},
        sources=[],
        media={("image", f"h{index}"): CreativeImage(f"h{index}") for index in range(10)},
    )
    graph = LaunchGraph()

    # Both details validate their own size and item limits when built.
    run, _status = await run_launch(graph, request, launch_plan=launch_plan)
    pending = PendingIntegrationOperationDetail(
        target=meta_ads_account_target(context_entry("123")),
        intent_groups=launch_intent_groups(launch_plan),
    )
    terminal = terminal_operation_detail(pending, run.ledger(), identity_key="key")
    assert (run.state, len(graph.created("ads"))) == ("paused", 50)
    assert len(terminal.model_dump_json()) < 1_000_000


async def test_the_card_edits_the_campaign_budget_the_build_would_send(monkeypatch):
    values = launch().model_dump(mode="json")
    # The agent may leave the mode out; the tool reads that as a daily campaign budget.
    values["campaign"]["budget"] = {"amount": "60"}

    display = await approval_display(monkeypatch, LaunchGraph(), values)

    assert display["campaign"]["budget"] == {"mode": "campaign_daily", "amount": "60"}


@pytest.mark.parametrize(
    ("reviewed", "targeting", "account"),
    [
        # Every amount was reviewed as pounds.
        ({"_currency": "EUR"}, None, {}),
        # The ad set publishes the account's EU names, and the payer shown has since changed.
        (
            {
                "_ad_set_accounts": {
                    "prospecting": {"eu": {"default_payer": "Agency Ltd"}},
                }
            },
            {"locations": [{"kind": "country", "key": "FR"}]},
            {"default_dsa_payor": "New Agency Ltd", "default_dsa_beneficiary": "Shop Ltd"},
        ),
    ],
)
async def test_an_account_value_changed_since_review_builds_nothing(
    monkeypatch, reviewed, targeting, account
):
    graph = LaunchGraph()
    graph.account.update(account)
    ad_sets = [ad_set("prospecting", "Prospecting"), ad_set("retargeting", "Retargeting")]
    if targeting:
        ad_sets[0]["targeting"] = targeting

    entry, _audit = await run_tool(monkeypatch, graph, launch(ad_sets=ad_sets), reviewed=reviewed)

    assert entry["status"] == "error"
    assert "after this build was reviewed" in entry["error_message"]
    assert graph.creates == []


def test_a_launch_offers_only_goals_it_can_build():
    leads = launch().model_dump(mode="json")
    leads["campaign"]["objective"] = "leads"
    likes = launch().model_dump(mode="json")
    likes["campaign"]["objective"] = "engagement"
    likes["ad_sets"] = [
        {**ad_set(key, name, goal="page_likes", page=PAGE), "pixel": None, "conversion_event": None}
        for key, name in (("prospecting", "Prospecting"), ("retargeting", "Retargeting"))
    ]

    with pytest.raises(ValidationError, match="leads campaign"):
        MetaAdsLaunchCampaignRequest.model_validate(leads)
    with pytest.raises(ValidationError, match="Page likes"):
        MetaAdsLaunchCampaignRequest.model_validate(likes)


def test_a_facebook_post_in_a_pixel_ad_set_is_refused_rather_than_sent_without_a_domain():
    post = {"name": "Best post", "ad_set_keys": ["prospecting"], "format": "existing_post"}
    post["post"] = FACEBOOK_POST.model_dump(mode="json")
    request = launch(ads=[post, ad("Offer", "retargeting")])

    (problem,) = launch_problems(request)
    assert problem.startswith("Best post: A Facebook post can't run")
