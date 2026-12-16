# apps/api/services/integrations/plugin.py

"""Provider contribution contract used by the settings-driven loader."""

import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, Protocol
from uuid import UUID

from pydantic import SecretStr

from core.exceptions.integration import IntegrationError
from services.integrations.manifest import IntegrationProviderManifest

OAUTH_AUTHORIZATION_RESERVED_PARAMETERS = frozenset(
    {
        "client_id",
        "code_challenge",
        "code_challenge_method",
        "redirect_uri",
        "response_type",
        "scope",
        "state",
    }
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from models.integrations import (
        IntegrationConnection,
        IntegrationEvent,
        IntegrationResource,
        IntegrationWebhook,
    )
    from models.user import User
    from models.workspace import Workspace
    from services.agents.runtime.entity_references.domain import ScopedEntityReference
    from services.agents.runtime.entity_references.registry import EntityResolverDefinition
    from services.agents.runtime.tools.contract import RuntimeToolDefinition
    from services.integrations.context.domain import ResolvedContextEntry
    from services.integrations.table_scopes.adapter import TableScopeAdapter


@dataclass(frozen=True)
class DiscoveredIntegrationResource:
    """Provider-neutral resource returned by a discovery implementation."""

    resource_type: str
    external_id: str
    display_name: str
    parent_external_id: str | None = None
    writable: bool = False
    required_write_scopes: tuple[str, ...] = ()
    permissions_metadata: dict[str, object] | None = None


@dataclass(frozen=True)
class IntegrationDiscoveryResult:
    """Resources plus an optional stable reason for partial discovery."""

    resources: Sequence[DiscoveredIntegrationResource]
    degraded_reason: str | None = None
    preserved_parent_external_ids: frozenset[str] = frozenset()


DiscoverResourcesFn = Callable[
    [str, str | None, str],
    Awaitable[Sequence[DiscoveredIntegrationResource] | IntegrationDiscoveryResult],
]


@dataclass(frozen=True)
class ExternalPrincipal:
    """Stable provider identity and bounded non-secret connection metadata."""

    external_id: str
    label: str | None
    connection_metadata: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class OAuthProtocol:
    """Provider-declared OAuth wire and identity behavior."""

    authorization_params: tuple[tuple[str, str], ...] = (
        ("access_type", "offline"),
        ("prompt", "consent"),
        ("include_granted_scopes", "false"),
    )
    scope_parameter: bool = True
    scope_separator: str = " "
    pkce: Literal["s256", "none"] = "s256"
    token_auth: Literal["client_secret_post", "client_secret_basic"] = "client_secret_post"
    token_encoding: Literal["form", "json"] = "form"
    identity_source: Literal["google_userinfo", "provider"] = "google_userinfo"
    extract_identity: Callable[[dict[str, Any]], ExternalPrincipal] | None = None
    fetch_identity: Callable[[str], Awaitable[ExternalPrincipal]] | None = None
    request_headers: tuple[tuple[str, str], ...] = ()
    revoke_token: Literal["refresh_or_access", "access", "none"] = "refresh_or_access"
    scope_resource_prefix: str = ""
    classify_token_error: Callable[[dict[str, Any]], str | None] | None = None


ClientAssertionFn = Callable[[], Awaitable[str]]


@dataclass(frozen=True)
class OAuthClientConfig:
    """Provider-owned OAuth application credentials and endpoints."""

    client_id: str
    client_secret: SecretStr
    authorization_url: str
    token_url: str
    revoke_url: str = ""
    protocol: OAuthProtocol = field(default_factory=OAuthProtocol)
    # Replaces the client secret on token requests. Called once per request, never cached.
    client_assertion: ClientAssertionFn | None = None


OAuthConfigFn = Callable[[], OAuthClientConfig]


@dataclass(frozen=True)
class IntegrationPreviewPayload:
    """Raw provider content returned to the engine preview boundary."""

    # An image is a JPEG or PNG `data:` URL the provider re-encoded itself.
    content_type: Literal["html", "text", "image"]
    content: str
    meta: dict[str, object]


@dataclass(frozen=True)
class IntegrationPreviewRequest:
    """Who asked for one preview, and the context target it was asked through."""

    ref: str
    # Set only by the conversation route, after matching an active context target.
    scope_id: str | None
    actor: "User"
    workspace: "Workspace"
    # The matched context target, with its routing metadata; set with `scope_id`.
    scope: "ResolvedContextEntry | None" = None


IntegrationPreviewFetchFn = Callable[
    ["AsyncSession", "IntegrationConnection", IntegrationPreviewRequest],
    Awaitable[IntegrationPreviewPayload],
]


@dataclass(frozen=True)
class KnowledgeSourceSearchResult:
    """Provider-neutral Knowledge Base source or container returned by search or browse."""

    reference: dict[str, Any]
    # The stable ID `preview` and `fetch` return, so a folder import can skip `preview`.
    external_id: str
    title: str
    url: str
    source_updated_at: datetime | None
    # A folder is browsable only, a file importable only, a page with subpages both.
    importable: bool = True
    browsable: bool = False
    subtitle: str | None = None


@dataclass(frozen=True)
class KnowledgeSourceSearchPage:
    """One bounded page of sources, with an opaque provider cursor for the next page."""

    items: tuple[KnowledgeSourceSearchResult, ...]
    next_cursor: str | None = None
    # Items on this page that the provider can't import, such as unsupported file types.
    hidden_count: int = 0


@dataclass(frozen=True)
class KnowledgeSourcePreview:
    """Bounded provider source preview returned to the management UI."""

    reference: dict[str, Any]
    external_id: str
    title: str
    url: str
    source_updated_at: datetime | None
    markdown_excerpt: str


@dataclass(frozen=True)
class KnowledgeSourceDocument:
    """Canonical provider document returned to the Knowledge Base pipeline."""

    external_id: str
    title: str
    url: str
    source_updated_at: datetime | None
    markdown: str
    # Changes only when the content changes; sent back to `fetch` on the next refresh.
    content_tag: str | None = None
    content_type: str | None = None
    # Set when `content_tag` still matches, so `markdown` is empty and stored content stands.
    not_modified: bool = False


class KnowledgeSourceAccessLostError(IntegrationError):
    """Raised when a provider definitively denies, protects, or cannot find a source."""

    _status_override = 409
    _title_override = "Knowledge Source Unavailable"

    def __init__(self, message: str, *, error_code: str = "access_lost", **kwargs: Any) -> None:
        super().__init__(message, error_code=error_code, **kwargs)


class KnowledgeSourceDisconnectedError(IntegrationError):
    """Raised when a source no longer has a usable connection binding."""

    _status_override = 409
    _title_override = "Knowledge Source Unavailable"


ParseKnowledgeSourceFn = Callable[[str | dict[str, Any]], dict[str, Any]]
SearchKnowledgeSourcesFn = Callable[
    [
        "AsyncSession",
        "IntegrationConnection",
        "IntegrationResource",
        str | None,
        int,
    ],
    Awaitable[KnowledgeSourceSearchPage],
]
# The parent is a container reference from an earlier page, or None for the resource's root.
BrowseKnowledgeSourcesFn = Callable[
    [
        "AsyncSession",
        "IntegrationConnection",
        "IntegrationResource",
        dict[str, Any] | None,
        str | None,
        int,
    ],
    Awaitable[KnowledgeSourceSearchPage],
]
PreviewKnowledgeSourceFn = Callable[
    [
        "AsyncSession",
        "IntegrationConnection",
        "IntegrationResource",
        dict[str, Any],
    ],
    Awaitable[KnowledgeSourcePreview],
]


class FetchKnowledgeSourceFn(Protocol):
    """Returns one complete source, or `not_modified` when `content_tag` still matches."""

    def __call__(
        self,
        db: "AsyncSession",
        connection: "IntegrationConnection",
        resource: "IntegrationResource",
        external_id: str,
        *,
        content_tag: str | None,
    ) -> Awaitable[KnowledgeSourceDocument]: ...


@dataclass(frozen=True)
class IntegrationKnowledgeSourceDefinition:
    """Provider-owned Knowledge Base source operations."""

    resource_types: frozenset[str]
    parse_source: ParseKnowledgeSourceFn
    search: SearchKnowledgeSourcesFn
    preview: PreviewKnowledgeSourceFn
    fetch: FetchKnowledgeSourceFn
    browse: BrowseKnowledgeSourcesFn | None = None


@dataclass(frozen=True)
class IntegrationPreviewDefinition:
    """One provider-owned preview kind exposed through the generic route."""

    kind: str
    operation: str
    fetch: IntegrationPreviewFetchFn
    ref_pattern: re.Pattern[str] = re.compile(r"[A-Za-z0-9_-]{1,128}")


@dataclass(frozen=True)
class IntegrationFileRequest:
    """A person's request to view or save one provider file from a conversation."""

    reference: "ScopedEntityReference"
    # The conversation's one active context target that matches the reference's scope.
    scope: "ResolvedContextEntry"
    actor: "User"
    workspace: "Workspace"


@dataclass(frozen=True)
class IntegrationFileDownload:
    """Original bytes whose type the Files contract accepts, within its size limit."""

    name: str
    content_type: str
    content: bytes


IntegrationFileDownloadFn = Callable[
    ["AsyncSession", IntegrationFileRequest],
    Awaitable[IntegrationFileDownload],
]


@dataclass(frozen=True)
class IntegrationFileSourceDefinition:
    """One provider entity kind a person can view or save into Files from a tool card."""

    entity_kind: str
    reference_model: type["ScopedEntityReference"]
    operation: str
    download: IntegrationFileDownloadFn


@dataclass(frozen=True)
class IntegrationEventRequest:
    """Provider-neutral metadata and exact bytes at the verification boundary."""

    headers: Mapping[str, str]
    raw_body: bytes
    payload_digest: str
    request_url: str


@dataclass(frozen=True)
class VerifiedIntegrationEvent:
    """Authenticated provider receipt normalized before central persistence."""

    connection_id: UUID
    external_event_id: str
    external_resource_id: str | None
    event_type: str
    dedup_key: str
    payload: dict[str, object]


@dataclass(frozen=True)
class ProcessedIntegrationEvent:
    """Bounded provider processing result persisted on the central event row."""

    payload: dict[str, object] | None = None
    discard_reason: str | None = None


VerifyIntegrationEventFn = Callable[
    ["AsyncSession", "IntegrationWebhook", IntegrationEventRequest],
    Awaitable[VerifiedIntegrationEvent],
]
ProcessIntegrationEventFn = Callable[
    ["AsyncSession", "IntegrationWebhook", "IntegrationEvent"],
    Awaitable[ProcessedIntegrationEvent],
]
CreateIntegrationWebhookFn = Callable[
    [
        "AsyncSession",
        "IntegrationConnection",
        "IntegrationResource",
    ],
    Awaitable["IntegrationWebhook"],
]
RefreshIntegrationWebhookFn = Callable[
    ["AsyncSession", "IntegrationWebhook"],
    Awaitable[None],
]
DeleteIntegrationWebhookFn = Callable[
    ["AsyncSession", "IntegrationWebhook"],
    Awaitable[None],
]


@dataclass(frozen=True)
class IntegrationEventDefinition:
    """Provider-owned verification, processing, and webhook lifecycle seams."""

    verify: VerifyIntegrationEventFn
    process: ProcessIntegrationEventFn
    create_webhook: CreateIntegrationWebhookFn
    refresh_webhook: RefreshIntegrationWebhookFn
    delete_webhook: DeleteIntegrationWebhookFn


@dataclass(frozen=True)
class MailMergeMessage:
    """One filled merge email with exactly one recipient."""

    to: str
    subject: str
    body_html: str


@dataclass(frozen=True)
class MailMergeDraft:
    """Provider IDs stored before the send, so a crash is reconciled instead of resent."""

    draft_id: str
    thread_id: str | None = None
    message_id_header: str | None = None


@dataclass(frozen=True)
class MailMergeDelivery:
    """What the provider shows about one merge draft.

    `unsent` proves the draft is still waiting, so sending it again is safe. `unknown` means
    the provider can't prove either way, and the email is never sent again automatically.
    """

    state: Literal["sent", "unsent", "unknown"]
    provider_message_id: str | None = None
    message_id_header: str | None = None


class MailMergeSender(Protocol):
    """Sends merge emails through drafts from one personal mailbox.

    Raising `IntegrationSendingLimitError` means the mailbox reached its daily limit, and a
    `REJECTED` `IntegrationRateLimitError` means the provider refused the request unsent.
    """

    async def create_draft(self, message: MailMergeMessage) -> MailMergeDraft: ...

    async def send_draft(self, draft: MailMergeDraft) -> MailMergeDelivery: ...

    async def check_draft(self, draft: MailMergeDraft) -> MailMergeDelivery: ...


OpenMailMergeSenderFn = Callable[["AsyncSession", "IntegrationConnection"], MailMergeSender]


@dataclass(frozen=True)
class IntegrationMailMergeDefinition:
    """How a mail provider sends merge emails from a personal connection."""

    # Called with no open transaction; token failures raise IntegrationAuthError later.
    open_sender: OpenMailMergeSenderFn
    # A connection granted before these scopes were requested must reconnect first.
    required_scopes: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ReadOnlyResourceLookup:
    """Verifies an address for a resource that discovery cannot enumerate."""

    resource_type: str
    required_scope: str
    verify: Callable[["AsyncSession", "IntegrationConnection", str], Awaitable[str]]


@dataclass(frozen=True)
class IntegrationProviderPlugin:
    manifest: IntegrationProviderManifest
    discover_resources: DiscoverResourcesFn | None
    resource_lookup: ReadOnlyResourceLookup | None = None
    metadata_sync_job_kind: str | None = None
    oauth_config: OAuthConfigFn | None = None
    tool_definitions: tuple["RuntimeToolDefinition", ...] = ()
    preview_definitions: tuple[IntegrationPreviewDefinition, ...] = ()
    file_source_definitions: tuple[IntegrationFileSourceDefinition, ...] = ()
    entity_resolvers: tuple["EntityResolverDefinition", ...] = ()
    event_definition: IntegrationEventDefinition | None = None
    table_scope_adapter: "TableScopeAdapter | None" = None
    knowledge_source: IntegrationKnowledgeSourceDefinition | None = None
    mail_merge: IntegrationMailMergeDefinition | None = None


PROVIDER_PLUGINS: dict[str, IntegrationProviderPlugin] = {}


def register_provider_plugin(plugin: IntegrationProviderPlugin) -> None:
    """Register the enabled provider's non-manifest contributions."""
    provider_key = plugin.manifest.provider_key
    if provider_key in PROVIDER_PLUGINS:
        raise RuntimeError(f"Duplicate integration provider plugin: {provider_key}")
    PROVIDER_PLUGINS[provider_key] = plugin
