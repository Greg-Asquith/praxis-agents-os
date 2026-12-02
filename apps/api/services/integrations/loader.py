# apps/api/services/integrations/loader.py

"""Load explicitly enabled integration-provider packages at process boot."""

import importlib
import re

from core.settings import settings
from services.integrations.manifest import register_provider_manifest
from services.integrations.plugin import (
    OAUTH_AUTHORIZATION_RESERVED_PARAMETERS,
    IntegrationProviderPlugin,
    OAuthClientConfig,
    register_provider_plugin,
)
from services.jobs.domain import is_valid_job_kind
from services.jobs.registry import get_job_handler

PREVIEW_KIND_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


def load_enabled_providers() -> None:
    """Import and register every provider named by the single boot allowlist."""
    oauth_client_owners: dict[str, str] = {}
    for key in settings.INTEGRATIONS_ENABLED_PROVIDERS:
        try:
            module = importlib.import_module(f"integrations.{key}")
        except ModuleNotFoundError as exc:
            if exc.name == f"integrations.{key}":
                raise RuntimeError(f"Unknown enabled integration provider: {key}") from exc
            raise
        plugin = getattr(module, "PROVIDER", None)
        if not isinstance(plugin, IntegrationProviderPlugin):
            raise TypeError(f"Integration provider package '{key}' has no valid PROVIDER")
        oauth_config = _validate_plugin(plugin, expected_key=key)
        if oauth_config is not None:
            client_id = oauth_config.client_id.strip()
            previous_owner = oauth_client_owners.get(client_id) if client_id else None
            if previous_owner is not None:
                raise RuntimeError(
                    "OAuth integration providers must use isolated client IDs: "
                    f"{previous_owner} and {key} share one"
                )
            if client_id:
                oauth_client_owners[client_id] = key
        register_provider_plugin(plugin)
        register_provider_manifest(plugin.manifest)

        if plugin.entity_resolvers:
            from services.agents.runtime.entity_references.registry import register_entity_resolver

            for resolver in plugin.entity_resolvers:
                register_entity_resolver(resolver)

        if plugin.tool_definitions:
            from services.agents.runtime.tools.registry import register_tool_definition

            for definition in plugin.tool_definitions:
                register_tool_definition(definition)


def _validate_plugin(
    plugin: IntegrationProviderPlugin,
    *,
    expected_key: str,
) -> OAuthClientConfig | None:
    manifest = plugin.manifest
    if manifest.provider_key != expected_key:
        raise RuntimeError(
            f"Integration provider key mismatch: package={expected_key}, "
            f"manifest={manifest.provider_key}"
        )
    if manifest.requires_discovery and plugin.discover_resources is None:
        raise RuntimeError(
            f"Discoverable integration provider '{expected_key}' must implement discovery"
        )
    if "oauth" in manifest.auth_modes and plugin.oauth_config is None:
        raise RuntimeError(
            f"OAuth integration provider '{expected_key}' must own its OAuth configuration"
        )
    oauth_config = plugin.oauth_config() if plugin.oauth_config is not None else None
    if oauth_config is not None:
        authorization_params = dict(oauth_config.protocol.authorization_params)
        collisions = OAUTH_AUTHORIZATION_RESERVED_PARAMETERS.intersection(authorization_params)
        if collisions:
            names = ", ".join(sorted(collisions))
            raise RuntimeError(
                f"OAuth integration provider '{expected_key}' overrides reserved "
                f"authorization parameters: {names}"
            )
        if oauth_config.client_assertion is not None:
            if oauth_config.client_secret.get_secret_value():
                raise RuntimeError(
                    f"OAuth integration provider '{expected_key}' must not set both a "
                    "client secret and a client assertion"
                )
            if oauth_config.protocol.token_auth != "client_secret_post":
                raise RuntimeError(
                    f"OAuth integration provider '{expected_key}' can send a client "
                    "assertion only in the token request body"
                )
        if "oauth" in manifest.auth_modes:
            protocol = oauth_config.protocol
            revoke_url = oauth_config.revoke_url.strip()
            if protocol.revoke_token == "none" and revoke_url:
                raise RuntimeError(
                    f"OAuth integration provider '{expected_key}' must not declare a "
                    "revocation URL when remote revocation is disabled"
                )
            if protocol.revoke_token != "none" and not revoke_url:
                raise RuntimeError(
                    f"OAuth integration provider '{expected_key}' must declare a revocation URL"
                )
            if protocol.scope_parameter and not manifest.oauth_scopes:
                raise RuntimeError(
                    f"OAuth integration provider '{expected_key}' must declare scopes "
                    "when its protocol sends the scope parameter"
                )
            if not protocol.scope_parameter and manifest.oauth_scopes:
                raise RuntimeError(
                    f"OAuth integration provider '{expected_key}' must not declare scopes "
                    "when its protocol omits the scope parameter"
                )
            if protocol.identity_source == "provider" and protocol.fetch_identity is None:
                raise RuntimeError(
                    f"OAuth integration provider '{expected_key}' must implement "
                    "access-token identity fetching"
                )
            if protocol.identity_source == "google_userinfo" and (
                protocol.extract_identity is not None or protocol.fetch_identity is not None
            ):
                raise RuntimeError(
                    f"OAuth integration provider '{expected_key}' must not declare provider "
                    "identity callables for the Google userinfo source"
                )
    if plugin.event_definition is not None and manifest.event_delivery == "none":
        raise RuntimeError(
            f"Integration provider '{expected_key}' contributes events but declares no delivery"
        )
    if plugin.knowledge_source is not None:
        if not plugin.knowledge_source.resource_types:
            raise RuntimeError(
                f"Integration provider '{expected_key}' contributes a Knowledge Base source "
                "without any resource types"
            )
        undeclared_resource_types = plugin.knowledge_source.resource_types.difference(
            manifest.resource_types
        )
        if undeclared_resource_types:
            raise RuntimeError(
                f"Integration provider '{expected_key}' contributes Knowledge Base source "
                "resource types not declared by its manifest: "
                f"{', '.join(sorted(undeclared_resource_types))}"
            )
    if plugin.metadata_sync_job_kind is not None:
        if not is_valid_job_kind(plugin.metadata_sync_job_kind):
            raise RuntimeError(
                f"Integration provider '{expected_key}' declares an invalid metadata sync job kind"
            )
        if get_job_handler(plugin.metadata_sync_job_kind) is None:
            raise RuntimeError(
                f"Integration provider '{expected_key}' metadata sync handler is not registered"
            )
    for definition in plugin.tool_definitions:
        if definition.provider != expected_key:
            raise RuntimeError("Integration tool provider must match its package")
        if not definition.name.startswith(f"{expected_key}_"):
            raise RuntimeError("Integration tool name must be prefixed by its provider key")
    resolver_kinds: set[str] = set()
    for resolver in plugin.entity_resolvers:
        from services.agents.runtime.entity_references.domain import ScopedEntityReference

        if resolver.provider_key != expected_key:
            raise RuntimeError("Integration entity resolver provider must match its package")
        if not issubclass(resolver.reference_type, ScopedEntityReference):
            raise TypeError(
                "Integration entity resolvers require scoped structured reference types"
            )
        if resolver.entity_kind in resolver_kinds:
            raise RuntimeError(
                f"Duplicate integration entity resolver kind for provider '{expected_key}': "
                f"{resolver.entity_kind}"
            )
        resolver_kinds.add(resolver.entity_kind)
    from services.agents.runtime.entity_references.registry import get_entity_resolver

    file_resolver = get_entity_resolver("file")
    # A structured field's card also searches its `entity_kinds`, which its arguments don't nest.
    declared_entity_kinds = {
        kind
        for definition in plugin.tool_definitions
        for field in definition.presentation.arg_fields
        for kind in (field.entity_kind, *field.entity_kinds)
        if kind is not None
        and not (
            kind == "file" and file_resolver is not None and file_resolver.provider_key is None
        )
    }
    from services.agents.runtime.tools.contract import integration_reference_types

    declared_entity_kinds.update(
        str(reference_type.model_fields["entity_kind"].default)
        for definition in plugin.tool_definitions
        for reference_type in integration_reference_types(definition)
    )
    undeclared_resolvers = resolver_kinds.difference(declared_entity_kinds)
    if undeclared_resolvers:
        raise RuntimeError(
            "Integration provider contributes entity resolvers not declared by its tools: "
            f"{', '.join(sorted(undeclared_resolvers))}"
        )
    missing_resolvers = declared_entity_kinds.difference(resolver_kinds)
    if missing_resolvers:
        raise RuntimeError(
            "Integration provider tool entity fields require provider-owned resolvers: "
            f"{', '.join(sorted(missing_resolvers))}"
        )
    preview_kinds: set[str] = set()
    for definition in plugin.preview_definitions:
        if not PREVIEW_KIND_PATTERN.fullmatch(definition.kind):
            raise RuntimeError("Integration preview kind must be lowercase snake_case")
        if definition.kind in preview_kinds:
            raise RuntimeError(
                f"Duplicate integration preview kind for provider '{expected_key}': "
                f"{definition.kind}"
            )
        if not definition.operation.strip():
            raise RuntimeError("Integration preview operation must not be blank")
        preview_kinds.add(definition.kind)
    return oauth_config
