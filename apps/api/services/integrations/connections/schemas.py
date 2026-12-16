# apps/api/services/integrations/connections/schemas.py

"""Typed request and response contracts for integration connections."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from utils.pagination import OffsetPage


class SecretReferenceInput(BaseModel):
    provider: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=255)
    version: str = Field(min_length=1, max_length=64)


class OAuthConnectRequest(BaseModel):
    provider_key: str = Field(min_length=1, max_length=64)
    owner_scope: Literal["user", "workspace"]
    label: str = Field(min_length=1, max_length=120)
    next_path: str | None = Field(default=None, max_length=2048)
    connection_id: UUID | None = None


class OAuthConnectResponse(BaseModel):
    authorization_url: str
    state: str
    connection_id: UUID


class OAuthCallbackRequest(BaseModel):
    state: str = Field(min_length=1, max_length=4096)
    code: str | None = Field(default=None, max_length=4096)
    error: str | None = Field(default=None, max_length=255)


class ApiKeyConnectRequest(BaseModel):
    provider_key: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=120)
    # The sign-in name for providers that declare an account field, such as an email address.
    account: str | None = Field(default=None, max_length=254)
    api_key: SecretStr | None = None
    secret_reference: SecretReferenceInput | None = None

    @model_validator(mode="after")
    def exactly_one_secret_source(self) -> Self:
        if (self.api_key is None) == (self.secret_reference is None):
            raise ValueError("Exactly one of api_key or secret_reference is required")
        if self.api_key is not None and not self.api_key.get_secret_value().strip():
            raise ValueError("api_key cannot be blank")
        if self.account is not None:
            self.account = self.account.strip() or None
        return self


class ServiceAccountConnectRequest(BaseModel):
    provider_key: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=120)
    service_account_json: SecretStr | None = None
    secret_reference: SecretReferenceInput | None = None

    @model_validator(mode="after")
    def exactly_one_secret_source(self) -> Self:
        if (self.service_account_json is None) == (self.secret_reference is None):
            raise ValueError("Exactly one of service_account_json or secret_reference is required")
        if (
            self.service_account_json is not None
            and not self.service_account_json.get_secret_value().strip()
        ):
            raise ValueError("service_account_json cannot be blank")
        return self


class CredentialReplacementRequest(BaseModel):
    api_key: SecretStr | None = None
    service_account_json: SecretStr | None = None
    secret_reference: SecretReferenceInput | None = None
    update_copies: bool = False

    @model_validator(mode="after")
    def exactly_one_secret_source(self) -> Self:
        supplied = (
            self.api_key is not None,
            self.service_account_json is not None,
            self.secret_reference is not None,
        )
        if sum(supplied) != 1:
            raise ValueError(
                "Exactly one of api_key, service_account_json, or secret_reference is required"
            )
        for field_name in ("api_key", "service_account_json"):
            value = getattr(self, field_name)
            if value is not None and not value.get_secret_value().strip():
                raise ValueError(f"{field_name} cannot be blank")
        # Copies get the value itself; another workspace can't use this one's reference.
        if self.update_copies and self.secret_reference is not None:
            raise ValueError("update_copies requires api_key or service_account_json")
        return self


class ConnectionCopyRead(BaseModel):
    """Another workspace the actor manages that holds a copy of the same key."""

    workspace_id: UUID
    workspace_name: str


class ReuseKeyRequest(BaseModel):
    source_connection_id: UUID


class ReusableKeyRead(BaseModel):
    """A pasted key from another workspace the actor manages, without its value."""

    source_connection_id: UUID
    label: str
    principal_label: str | None
    workspace_name: str


class RenameConnectionRequest(BaseModel):
    label: str = Field(min_length=1, max_length=120)


class ProviderRead(BaseModel):
    provider_key: str
    display_name: str
    auth_modes: tuple[str, ...]
    owner_scope: Literal["user", "workspace"]
    oauth_scopes: tuple[str, ...]
    oauth_account_name: str
    oauth_access_url: str
    resource_types: tuple[str, ...]
    required_form_fields: tuple[str, ...]
    connect_help: str
    capability_flags: frozenset[str]
    requires_discovery: bool
    table_scopes_supported: bool
    knowledge_source_supported: bool
    knowledge_source_resource_types: tuple[str, ...]
    knowledge_source_browse_supported: bool
    configured: bool
    configured_auth_modes: dict[str, bool]


class CredentialMetadataRead(BaseModel):
    auth_mode: str
    secret_reference: str | None
    token_expires_at: datetime | None
    granted_scopes: list[str] | None
    principal_fingerprint: str
    external_principal_label: str | None
    last_refreshed_at: datetime | None
    last_refresh_error_code: str | None


class DiscoveryRunRead(BaseModel):
    status: Literal["running", "succeeded", "failed"]
    resources_found: int
    error_code: str | None
    started_at: datetime
    finished_at: datetime | None


class ConnectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider_key: str
    label: str
    owner_scope: Literal["user", "workspace"]
    owner_user_id: UUID | None
    owner_workspace_id: UUID | None
    status: str
    status_reason: str | None
    connected_by_user_id: UUID
    created_at: datetime
    updated_at: datetime
    duplicate_of_connection_ids: list[UUID] = Field(default_factory=list)
    credential: CredentialMetadataRead | None = None
    latest_discovery_run: DiscoveryRunRead | None = None
    discovery_in_flight: bool = False


class ReusedKeysRead(BaseModel):
    """The labels of the connections copied into a new workspace, and of any that weren't."""

    copied: list[str] = Field(default_factory=list)
    not_copied: list[str] = Field(default_factory=list)


class CredentialReplacementRead(ConnectionRead):
    """The replaced connection and, when asked, the copies replaced with it."""

    copies_updated: list[ConnectionCopyRead] = Field(default_factory=list)
    copies_not_updated: list[ConnectionCopyRead] = Field(default_factory=list)


class OAuthCallbackResponse(BaseModel):
    connection: ConnectionRead
    next_path: str | None = None


class ConnectionListResponse(OffsetPage):
    items: list[ConnectionRead]


class ConnectionTestResponse(BaseModel):
    connection_id: UUID
    status: str
    external_principal_label: str | None = None
    verification_scope: Literal["provider_identity", "credential_resolution"]


class ConnectionRefreshResponse(BaseModel):
    connection_id: UUID
    status: str
    token_expires_at: datetime | None


class IntegrationResourceRead(BaseModel):
    id: UUID
    connection_id: UUID
    resource_type: str
    external_id: str
    display_name: str
    parent_external_id: str | None
    enabled: bool
    availability: str
    writable: bool
    metadata: dict[str, object]
    first_seen_at: datetime
    last_seen_at: datetime
    removed_at: datetime | None


class ResourceSelectionRequest(BaseModel):
    enabled_resource_ids: list[UUID]
    resource_address: str | None = Field(default=None, min_length=1, max_length=254)


class ResourceSelectionResponse(BaseModel):
    connection_id: UUID
    enabled_resource_ids: list[UUID]
    status: str


class DiscoveryTriggerResponse(BaseModel):
    job_id: UUID
