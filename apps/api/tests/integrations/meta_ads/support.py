# apps/api/tests/integrations/meta_ads/support.py

"""Builds bounded Meta responses without live credentials."""

import json
from dataclasses import replace
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from urllib.parse import parse_qsl
from uuid import uuid4

import httpx2

from integrations.meta_ads.client import META_GRAPH_API_VERSION, MetaAdsClient
from integrations.meta_ads.tools.utils import create_operation
from services.integrations.context.domain import ResolvedActiveContext, ResolvedContextEntry

TOKEN = "meta-test-access-token"


def context_entry(account_id: str) -> ResolvedContextEntry:
    return ResolvedContextEntry(
        integration_resource_id=uuid4(),
        provider_key="meta_ads",
        resource_type="meta_ads_ad_account",
        external_id=account_id,
        display_name=f"Account {account_id}",
        connection_id=uuid4(),
        connection_label="Agency",
        connection_status="active",
        write_allowed=False,
        permissions_metadata={"currency": "EUR", "timezone_name": "Europe/Paris"},
    )


async def static_token() -> str:
    return TOKEN


def account(account_id: str = "123", **overrides: Any) -> dict[str, Any]:
    return {
        "id": f"act_{account_id}",
        "account_id": account_id,
        "name": f"Account {account_id}",
        "currency": "GBP",
        "timezone_name": "Europe/London",
        "account_status": 1,
        "user_tasks": ["MANAGE"],
        **overrides,
    }


class DiscoveryTransport(httpx2.MockTransport):
    def __init__(
        self,
        pages: list[list[dict[str, Any]]] | None = None,
        *,
        permission_status: str = "granted",
        identity: dict[str, Any] | None = None,
    ) -> None:
        self.pages = pages if pages is not None else [[account("2")], [account("1")]]
        self.permission_status = permission_status
        self.identity = identity if identity is not None else {"id": "700", "name": "Agent"}
        self.requests: list[httpx2.Request] = []
        super().__init__(self.handle)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if request.url.path.endswith("/me/permissions"):
            payload = {
                "data": [
                    {"permission": "ads_read", "status": "granted"},
                    {"permission": "ads_management", "status": self.permission_status},
                ]
            }
        elif request.url.path.endswith("/me/adaccounts"):
            page = int(request.url.params.get("after", "0"))
            payload = {"data": self.pages[page]}
            if page + 1 < len(self.pages):
                payload["paging"] = {
                    "next": f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/me/adaccounts?after={page + 1}"
                }
        else:
            assert request.url.path.endswith("/me")
            payload = self.identity
        return httpx2.Response(200, json=payload, request=request)


def install_transport(monkeypatch, transport: DiscoveryTransport) -> None:
    original_client = httpx2.AsyncClient
    monkeypatch.setattr(
        "services.integrations.http.httpx2.AsyncClient",
        lambda: original_client(transport=transport),
    )


GRAPH_EDGES = {"campaigns": "campaign", "adsets": "adset", "ads": "ad"}


class FakeGraph:
    """Serves the account, its edges, and its history from memory, and applies posted changes."""

    def __init__(self, objects, *, post=None, account=None, activities=None, schedules=None):
        self.objects = {item["id"]: {"status": "PAUSED", **item} for item in objects}
        # High-demand periods by campaign or ad set ID.
        self.schedules: dict[str, list[dict]] = schedules or {}
        self.post = post or {}
        self.account = {"currency": "EUR", "account_status": 1, **(account or {})}
        self.activities = activities or []
        self.posts: list[str] = []
        self.dry_runs: list[str] = []
        self.sent: list[dict[str, str]] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path.split("/")[2:]
        if path[1:] == ["budget_schedules"]:
            return self.handle_schedule(request, path[0])
        if request.method == "POST":
            return self.handle_post(request, path[0])
        if len(path) == 1:
            return httpx2.Response(200, json=self.account, request=request)
        if path[1] == "activities":
            return httpx2.Response(200, json={"data": self.activities}, request=request)
        object_type = GRAPH_EDGES[path[1]]
        filters = json.loads(request.url.params["filtering"])
        rows = [item for item in self.objects.values() if matches(item, object_type, filters)]
        return httpx2.Response(200, json={"data": rows}, request=request)

    def handle_post(self, request: httpx2.Request, object_id: str) -> httpx2.Response:
        form = dict(parse_qsl(request.content.decode()))
        behaviour = self.post.get(object_id, "apply")
        if "execution_options" in form:
            self.dry_runs.append(object_id)
            if behaviour == "reject_dry_run":
                error = {"code": 100, "error_user_msg": "The budget is too low.", "fbtrace_id": "t"}
                return httpx2.Response(400, json={"error": error}, request=request)
            confirmed = behaviour != "unconfirmed_dry_run"
            return httpx2.Response(200, json={"success": confirmed}, request=request)
        self.posts.append(object_id)
        self.sent.append(form)
        if behaviour == "timeout":
            raise httpx2.ReadTimeout("lost", request=request)
        if behaviour == "throttle":
            error = {"code": 613, "error_subcode": 1487632, "fbtrace_id": "trace"}
            return httpx2.Response(400, json={"error": error}, request=request)
        if behaviour == "apply_as_lifetime":
            self.objects[object_id].pop("daily_budget", None)
            self.objects[object_id]["lifetime_budget"] = form["daily_budget"]
        if behaviour == "apply":
            for key in ("status", "daily_budget", "lifetime_budget"):
                if key in form:
                    self.objects[object_id][key] = form[key]
            self.hold_children()
        return httpx2.Response(200, json={"success": True}, request=request)

    def handle_schedule(self, request: httpx2.Request, object_id: str) -> httpx2.Response:
        periods = self.schedules.setdefault(object_id, [])
        if request.method == "GET":
            return httpx2.Response(200, json={"data": periods}, request=request)
        form = dict(parse_qsl(request.content.decode()))
        self.posts.append(object_id)
        self.sent.append(form)
        behaviour = self.post.get(object_id, "apply")
        if behaviour == "timeout":
            raise httpx2.ReadTimeout("lost", request=request)
        period_id = str(9000 + len(self.sent))
        end = int(form["time_end"]) + (3600 if behaviour == "shift_end" else 0)
        periods.append(
            {
                "id": period_id,
                "budget_value": int(form["budget_value"]),
                "budget_value_type": form["budget_value_type"],
                "time_start": int(form["time_start"]),
                "time_end": end,
            }
        )
        return httpx2.Response(200, json={"id": period_id}, request=request)

    def hold_children(self):
        """Shows a parent that is off as the delivery status of its children that are on."""
        for item in self.objects.values():
            if item["status"] != "ACTIVE":
                continue
            held = [
                f"{kind}_PAUSED"
                for kind, key in (("ADSET", "adset_id"), ("CAMPAIGN", "campaign_id"))
                if key in item and self.objects[item[key]]["status"] != "ACTIVE"
            ]
            item["effective_status"] = held[-1] if held else "ACTIVE"


def matches(item, object_type, filters) -> bool:
    if item["type"] != object_type:
        return False
    for rule in filters:
        field = {"campaign.id": "campaign_id", "adset.id": "adset_id"}.get(
            rule["field"], rule["field"]
        )
        if rule["operator"] == "IN" and item.get(field) not in rule["value"]:
            return False
    return True


# Create fields Meta reads back as sent, so a fake's read-back matches the approval.
_ECHOED = (
    "objective",
    "optimization_goal",
    "bid_strategy",
    "daily_budget",
    "lifetime_budget",
    "spend_cap",
    "bid_amount",
    "daily_min_spend_target",
    "daily_spend_cap",
)


def echoed(form: dict[str, str]) -> dict[str, str]:
    """The settings a created object reads back with, taken from its create form."""
    return {key: form[key] for key in _ECHOED if key in form}


def obj(object_id, object_type, **fields):
    return {
        "id": object_id,
        "type": object_type,
        "name": f"{object_type} {object_id}",
        "effective_status": fields.get("status", "PAUSED"),
        **fields,
    }


def runtime_ctx(*entries: ResolvedContextEntry, tool_name: str = "meta_ads_tool"):
    return SimpleNamespace(
        deps=SimpleNamespace(
            active_context=ResolvedActiveContext(entries=entries),
            db=None,
            user=SimpleNamespace(id=uuid4()),
            workspace=SimpleNamespace(id=uuid4()),
            agent=SimpleNamespace(id=uuid4(), name="Ads agent"),
            run=SimpleNamespace(id=uuid4(), user_id=uuid4()),
        ),
        tool_call_approved=True,
        tool_name=tool_name,
        tool_call_id=f"call-{tool_name}",
    )


def write_tool_context(
    monkeypatch,
    http: httpx2.AsyncClient,
    *,
    tool_name: str,
    proposed: dict,
    reviewed: dict | None = None,
    tool_modules=(),
):
    """Runs an approved write tool against `http`; returns its context and the audit recorder."""
    audit = AsyncMock(return_value=uuid4())
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event", audit
    )

    async def client(_ctx, _entry):
        return MetaAdsClient(static_token, client=http)

    entry = replace(context_entry("123"), write_allowed=True)
    pin = {"account_id": "123", "resource_id": str(entry.integration_resource_id)}
    monkeypatch.setattr(create_operation, "meta_ads_client", client)
    patches = {
        "approved_display_args": lambda _ctx: {"_account": pin, **(reviewed or {})},
        "proposed_args": lambda _ctx: proposed,
    }
    for module in (create_operation, *tool_modules):
        for name, patch in patches.items():
            if hasattr(module, name):
                monkeypatch.setattr(module, name, patch)
    return runtime_ctx(entry, tool_name=tool_name), audit
