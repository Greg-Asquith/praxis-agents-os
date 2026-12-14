# apps/api/integrations/meta_ads/access.py

"""Explains why Praxis can't build in a Meta ad account or use an asset, and who can fix it."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic_ai import ModelRetry

from core.exceptions.integration import (
    IntegrationAuthError,
    IntegrationConnectionError,
    IntegrationError,
    IntegrationPermissionError,
    IntegrationRateLimitError,
    IntegrationTimeoutError,
)
from services.integrations.context.domain import ResolvedContextEntry
from utils.metadata import metadata_str

from .client import meta_error_facts

AccessCategory = Literal[
    "account", "grant", "connection", "denied", "missing", "incomplete", "unavailable"
]
Fixer = Literal["operator", "connection_owner", "business_admin"]
AssetKind = Literal["page", "instagram_account", "pixel", "app", "media", "post"]

_KIND_NOUNS: dict[AssetKind, str] = {
    "page": "Facebook Page",
    "instagram_account": "Instagram account",
    "pixel": "pixel",
    "app": "app",
    "media": "image or video",
    "post": "post",
}
_MAX_LABEL = 200


@dataclass(frozen=True, slots=True)
class MetaAdsAccessProblem:
    """One access problem, bounded and safe to show: never a token, URL, or Meta's own text."""

    category: AccessCategory
    message: str
    fixer: Fixer
    operation: str
    # Confirmed when Meta or discovery said so; possible when the cause is a likely reading.
    certainty: Literal["confirmed", "possible"] = "confirmed"
    asset_kind: AssetKind | None = None
    asset_id: str | None = None
    asset_label: str | None = None
    code: int | None = None
    subcode: int | None = None
    trace: str | None = None
    # The failed read behind the problem, for callers with no card to explain it on.
    cause: IntegrationError | None = field(default=None, compare=False, repr=False)

    def as_display(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "message": self.message[:1000],
            "fixer": self.fixer,
            "operation": self.operation[:100],
            "certainty": self.certainty,
            "asset_kind": self.asset_kind,
            "asset_id": (self.asset_id or "")[:100] or None,
            "asset_label": (self.asset_label or "")[:_MAX_LABEL] or None,
            "code": self.code,
            "subcode": self.subcode,
            "trace": self.trace,
        }

    def for_agent(self) -> str:
        """The message with what the agent should do next, so it doesn't retry a refusal."""
        if self.category == "missing":
            return f"{self.message} Choose another from meta_ads_list_assets."
        if self.category in ("incomplete", "unavailable"):
            return f"{self.message} Tell the user, and try again only when they ask."
        return (
            f"{self.message} Tell the user who can fix this, and don't call again until they "
            "say it's fixed."
        )


def access_refusal(problem: MetaAdsAccessProblem) -> Exception:
    """Returns what to raise where no card can explain the problem and check again.

    A throttle, timeout, or rejected token keeps its own error and wait time; the rest
    goes back to the agent in words.
    """
    if problem.cause is not None and problem.category in ("connection", "unavailable"):
        return problem.cause
    return ModelRetry(problem.for_agent())


def account_access_problem(entry: ResolvedContextEntry) -> MetaAdsAccessProblem | None:
    """Explains a read-only ad account from what discovery recorded about it."""
    if entry.write_allowed:
        return None
    name = entry.display_name[:_MAX_LABEL]
    metadata = entry.permissions_metadata
    status = metadata_str(metadata.get("account_status")) or ""
    grants = metadata.get("token_permissions")
    tasks = metadata.get("tasks")
    if status and status != "ACTIVE":
        return MetaAdsAccessProblem(
            category="account",
            message=(
                f"Meta shows {name} as {status.replace('_', ' ').lower()}, so Praxis can't build "
                "campaigns in it. Ask your Meta business administrator to check the account in "
                "Business Settings, then look for new resources on the Meta connection."
            ),
            fixer="business_admin",
            operation="check_account",
        )
    if isinstance(grants, list) and grants and "ads_management" not in grants:
        return MetaAdsAccessProblem(
            category="grant",
            message=(
                f"The Meta connection can only read {name}: its token doesn't include "
                "ads_management. Ask the connection owner to generate a System User token with "
                "ads_management and replace it."
            ),
            fixer="connection_owner",
            operation="check_account",
        )
    if isinstance(tasks, list) and not {"MANAGE", "ADVERTISE"}.intersection(tasks):
        return MetaAdsAccessProblem(
            category="account",
            message=(
                f"The system user can view {name} but can't advertise in it. Ask your Meta "
                "business administrator to give it access to manage campaigns in this ad "
                "account, then look for new resources on the Meta connection."
            ),
            fixer="business_admin",
            operation="check_account",
        )
    return MetaAdsAccessProblem(
        category="incomplete",
        message=(
            f"Praxis couldn't confirm it can build campaigns in {name}, because the last check of "
            "the Meta connection didn't finish. Look for new resources on the connection, then "
            "check access again."
        ),
        fixer="connection_owner",
        operation="check_account",
        certainty="possible",
    )


def error_access_problem(
    error: IntegrationError,
    *,
    operation: str,
    kind: AssetKind | None = None,
    asset_id: str | None = None,
    label: str | None = None,
) -> MetaAdsAccessProblem | None:
    """Reads an access problem from a failed Meta read; None for any other failure."""
    facts = meta_error_facts(error)
    asset = _asset_phrase(kind, label)
    common: dict[str, Any] = {
        "operation": operation,
        "asset_kind": kind,
        "asset_id": asset_id,
        "asset_label": label,
        "cause": error,
        **(
            {"code": facts.code, "subcode": facts.subcode, "trace": facts.trace}
            if facts is not None
            else {}
        ),
    }
    if isinstance(error, IntegrationAuthError) or error.error_code == "meta_ads_app_proof":
        return MetaAdsAccessProblem(
            category="connection",
            message=(
                "Meta didn't accept the connection's token. Ask the connection owner to replace "
                "it with a new System User token for the agency's Meta app."
            ),
            fixer="connection_owner",
            **common,
        )
    if error.error_code == "meta_ads_app_not_permitted":
        return MetaAdsAccessProblem(
            category="connection",
            message=(
                f"Meta doesn't allow the agency's Meta app to check {asset}. Ask the connection "
                "owner to check the app's access in Meta's App Dashboard."
            ),
            fixer="connection_owner",
            **common,
        )
    if isinstance(error, IntegrationPermissionError):
        return MetaAdsAccessProblem(
            category="denied",
            message=(
                f"Meta wouldn't let Praxis check {asset}. Ask your Meta business administrator "
                "to check that the system user can use it with this ad account"
                f"{', or choose another' if kind else ''}."
            ),
            fixer="business_admin",
            **common,
        )
    if error.error_code == "meta_ads_object_unavailable":
        return MetaAdsAccessProblem(
            category="denied",
            message=(
                f"Meta couldn't find {asset}. It may have been removed, or the system user may "
                "not be allowed to see it. Choose another, or ask your Meta business "
                "administrator to check access."
            ),
            fixer="business_admin",
            certainty="possible",
            **common,
        )
    if isinstance(
        error, (IntegrationRateLimitError, IntegrationConnectionError, IntegrationTimeoutError)
    ):
        return MetaAdsAccessProblem(
            category="unavailable",
            message=(
                f"Meta didn't answer while Praxis was checking {asset}. Check access again in a "
                "minute."
            ),
            fixer="operator",
            certainty="possible",
            **common,
        )
    return None


async def asset_access_problem[T](
    *,
    kind: AssetKind,
    wanted: Mapping[str, str],
    read: Callable[[], Awaitable[tuple[Sequence[T], bool]]],
    id_of: Callable[[T], str | None],
    operation: str,
) -> MetaAdsAccessProblem | None:
    """Reads one kind of asset and explains the first wanted ID it refuses, lacks, or can't reach.

    `wanted` maps each ID to its label. A list Meta cut short can't prove an asset is missing.
    """
    if not wanted:
        return None
    first_id, first_label = next(iter(wanted.items()))
    try:
        found, more = await read()
    except IntegrationError as exc:
        problem = error_access_problem(
            exc, operation=operation, kind=kind, asset_id=first_id, label=first_label
        )
        if problem is None:
            raise
        return problem
    live = {id_of(item) for item in found}
    missing = next((item for item in wanted.items() if item[0] not in live), None)
    if missing is None:
        return None
    asset_id, label = missing
    asset = _asset_phrase(kind, label)
    if more:
        return MetaAdsAccessProblem(
            category="incomplete",
            message=(
                f"Praxis couldn't find {asset} before Meta's list ended early, so the check "
                "is incomplete. Check access again, or choose another."
            ),
            fixer="operator",
            operation=operation,
            certainty="possible",
            asset_kind=kind,
            asset_id=asset_id,
            asset_label=label,
        )
    verb = "advertise as" if kind in ("page", "instagram_account") else "use"
    return MetaAdsAccessProblem(
        category="missing",
        message=f"This ad account can't {verb} {asset}.",
        fixer="operator",
        operation=operation,
        asset_kind=kind,
        asset_id=asset_id,
        asset_label=label,
    )


def unavailable_asset_problem(
    *, operation: str, kind: AssetKind | None, label: str | None
) -> MetaAdsAccessProblem:
    """A lookup found nothing: the asset is gone, unshared, or outside a writable account."""
    return MetaAdsAccessProblem(
        category="missing",
        message=f"Praxis couldn't find {_asset_phrase(kind, label)} in this ad account.",
        fixer="operator",
        operation=operation,
        certainty="possible",
        asset_kind=kind,
        asset_label=label,
    )


def _asset_phrase(kind: AssetKind | None, label: str | None) -> str:
    if kind is None:
        return "this ad account"
    noun = _KIND_NOUNS[kind]
    label = (label or "").strip()[:_MAX_LABEL]
    return f"the {noun} {label}" if label else f"the {noun}"
