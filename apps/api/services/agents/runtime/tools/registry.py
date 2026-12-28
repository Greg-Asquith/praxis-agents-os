# apps/api/services/agents/runtime/tools/registry.py
"""Python-owned catalog of built-in runtime tools."""

import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from models.agent import Agent
from services.agents.models.domain import ModelConfigurationError
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.delegation.build_delegation_tools import (
    DELEGATION_TOOL_DEFINITIONS,
    build_delegation_tools,
)
from services.agents.runtime.subagents.build_subagent import is_subagent
from services.agents.runtime.subagents.constants import SUBAGENT_BLOCKED_TOOL_NAMES
from services.agents.runtime.subagents.definition import RUN_SUBAGENT_DEFINITION
from services.agents.runtime.tools import permissions
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_POLICY_APPROVAL,
    TOOL_POLICY_AUTO,
    IntegrationToolBinding,
    RunReadKind,
    RuntimeToolDefinition,
    ToolEffect,
    ToolEffectScope,
    ToolEgress,
    ToolPolicy,
    ToolPresentation,
    validate_definition,
)
from services.agents.runtime.tools.workspace_tools import RESERVED_WORKSPACE_TOOL_PREFIXES

if TYPE_CHECKING:
    from services.integrations.context.domain import ResolvedActiveContext

logger = logging.getLogger(__name__)

RUNTIME_TOOL_CATALOG: dict[str, RuntimeToolDefinition] = {}
# Mounted by runtime policy rather than agent tool selection.
RUNTIME_OWNED_TOOL_DEFINITIONS = (*DELEGATION_TOOL_DEFINITIONS, RUN_SUBAGENT_DEFINITION)


def register_tool_definition(definition: RuntimeToolDefinition) -> None:
    """Register a provider-contributed definition in the singular catalog."""
    if definition.name.startswith(RESERVED_WORKSPACE_TOOL_PREFIXES):
        raise RuntimeError(
            f"Runtime tool name uses a reserved workspace-defined prefix: {definition.name}"
        )
    validate_definition(definition)
    definition.serialized_input_schema()
    if definition.name in RUNTIME_TOOL_CATALOG:
        raise RuntimeError(f"Duplicate runtime tool name: {definition.name}")
    RUNTIME_TOOL_CATALOG[definition.name] = definition


def get_runtime_tool_definition(name: str) -> RuntimeToolDefinition | None:
    """Return a registered or runtime-owned tool definition."""
    definition = RUNTIME_TOOL_CATALOG.get(name)
    if definition is not None:
        return definition

    return next(
        (definition for definition in RUNTIME_OWNED_TOOL_DEFINITIONS if definition.name == name),
        None,
    )


def resolve_runtime_tool_definition(
    name: str,
    workspace_definitions: Sequence[RuntimeToolDefinition] = (),
) -> RuntimeToolDefinition | None:
    """Resolve a per-run workspace definition before the immutable static catalog."""
    workspace_definition = next(
        (definition for definition in workspace_definitions if definition.name == name),
        None,
    )
    return workspace_definition or get_runtime_tool_definition(name)


def runtime_tool(
    *,
    name: str,
    description: str,
    version: int = 1,
    provider: str = "core",
    label: str | None = None,
    effect: ToolEffect = TOOL_EFFECT_READ,
    effect_scope: ToolEffectScope = "internal",
    egress: ToolEgress = "none",
    code_eligible: bool = False,
    default_policy: ToolPolicy = TOOL_POLICY_AUTO,
    supports_auto: bool = True,
    supports_approval: bool = True,
    takes_ctx: bool = False,
    timeout: float | None = None,
    max_retries: int | None = None,
    args_validator: Callable[..., Any] | None = None,
    defer_loading: bool = True,
    effect_scope_resolver: Callable[[dict[str, Any]], ToolEffectScope] | None = None,
    output_model: type[BaseModel] | None = None,
    max_result_chars: int | None = None,
    max_public_result_chars: int | None = None,
    preview_list_path: str | None = None,
    configurable: bool = True,
    auto_mount: bool = False,
    always_allowed_when_mounted: bool = False,
    integration_binding: IntegrationToolBinding | None = None,
    run_read: RunReadKind | None = None,
    availability_check: Callable[[], bool] | None = None,
    approval_display_args: (
        Callable[[RuntimeDeps, dict[str, Any]], dict[str, Any] | Awaitable[dict[str, Any]]] | None
    ) = None,
    presentation: ToolPresentation | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register a Python function as a runtime tool."""

    def decorator(function: Callable[..., Any]) -> Callable[..., Any]:
        definition = RuntimeToolDefinition(
            name=name,
            function=function,
            description=description,
            version=version,
            provider=provider,
            label=label or _derive_label(name),
            effect=effect,
            effect_scope=effect_scope,
            egress=egress,
            code_eligible=code_eligible,
            takes_ctx=takes_ctx,
            default_policy=default_policy,
            supports_auto=supports_auto,
            supports_approval=supports_approval,
            timeout=timeout,
            max_retries=max_retries,
            args_validator=args_validator,
            defer_loading=defer_loading,
            effect_scope_resolver=effect_scope_resolver,
            output_model=output_model,
            max_result_chars=max_result_chars,
            max_public_result_chars=max_public_result_chars,
            preview_list_path=preview_list_path,
            configurable=configurable,
            auto_mount=auto_mount,
            always_allowed_when_mounted=always_allowed_when_mounted,
            integration_binding=integration_binding,
            run_read=run_read,
            availability_check=availability_check,
            approval_display_args=approval_display_args,
            presentation=presentation or ToolPresentation(),
        )
        register_tool_definition(definition)
        return function

    return decorator


def build_runtime_tools(
    agent: Agent,
    *,
    include_delegation: bool = False,
    include_subagents: bool = False,
    active_context: "ResolvedActiveContext | None" = None,
    skipped_tool_names: list[str] | None = None,
    workspace: object | None = None,
    disabled_tool_names: frozenset[str] = frozenset(),
    workspace_policies: Mapping[str, ToolPolicy] | None = None,
    additional_tool_names: Sequence[str] = (),
    workspace_definitions: Sequence[RuntimeToolDefinition] = (),
    only_tool_name: str | None = None,
):
    """Resolve an agent row's configured tools into Pydantic AI tools.

    With `only_tool_name`, mounts that one tool if the agent has it, callable with no tool
    search first, and nothing else.
    """
    # Importing the Code Mode package while this registry initializes reaches dispatch.
    from services.agents.runtime.tools.code_mode import (
        RUN_CODE_TOOL_NAME,
        build_run_code_tool,
    )

    definition_lookup = {
        **RUNTIME_TOOL_CATALOG,
        **{definition.name: definition for definition in workspace_definitions},
    }
    tool_names = [
        *(
            definition.name
            for definition in sorted(
                RUNTIME_TOOL_CATALOG.values(),
                key=lambda tool_definition: tool_definition.name,
            )
            if definition.auto_mount
        ),
        *additional_tool_names,
        *resolve_selected_tool_names(agent, workspace_definitions),
    ]
    if only_tool_name is not None:
        tool_names = [name for name in tool_names if name == only_tool_name]
    policies = _normalize_tool_policies(agent.tool_policies or {})
    # An agent that can select accounts keeps the tools it may unlock; each step hides them.
    keep_unselected = active_context is not None and active_context.agent_can_select
    unselected_tool_names: set[str] = set()
    tools = []
    workflow_entries: list[tuple[RuntimeToolDefinition, ToolPolicy]] = []
    mounted_tool_names: set[str] = {RUN_CODE_TOOL_NAME}
    blocked_tool_names = SUBAGENT_BLOCKED_TOOL_NAMES if is_subagent(agent) else frozenset()

    for name in tool_names:
        if name in mounted_tool_names or name in blocked_tool_names:
            continue
        mounted_tool_names.add(name)
        definition = definition_lookup.get(name)
        if definition is None:
            if skipped_tool_names is not None:
                skipped_tool_names.append(name)
            logger.warning(
                "Skipping unavailable saved runtime tool %s for agent %s",
                name,
                agent.id,
                extra={"agent_id": str(agent.id), "skipped_tool_names": [name]},
            )
            continue
        if definition.integration_binding is not None and (
            active_context is None
            or not active_context.compatible_entries(definition.integration_binding)
        ):
            if not keep_unselected:
                continue
            unselected_tool_names.add(name)
        if not permissions.is_tool_allowed(
            definition,
            workspace=workspace,
            agent=agent,
            disabled_tool_names=disabled_tool_names,
        ):
            continue
        effective_policy = permissions.resolve_tool_policy(
            definition,
            agent_policies=policies,
            workspace_policies=workspace_policies or {},
        )
        if only_tool_name is not None:
            return [definition.to_pydantic_tool(policy=effective_policy, defer_loading=False)]
        tools.append(definition.to_pydantic_tool(policy=effective_policy))
        if definition.code_eligible:
            workflow_entries.append((definition, effective_policy))

    if only_tool_name is not None:
        return []
    if workflow_entries:
        tools.append(
            build_run_code_tool(workflow_entries, unselected_tool_names=unselected_tool_names)
        )

    if include_delegation:
        tools.extend(build_delegation_tools())
    if include_subagents:
        tools.append(RUN_SUBAGENT_DEFINITION.to_pydantic_tool())

    return tools


def resolve_selected_tool_names(
    agent: Agent,
    workspace_definitions: Sequence[RuntimeToolDefinition] = (),
) -> list[str]:
    """Return the tools an agent selects, before workspace and context filters."""
    if not agent.all_tools:
        return _normalize_tool_names(agent.tool_names or [])
    excluded = set(_normalize_tool_names(agent.excluded_tool_names or []))
    return sorted(
        definition.name
        for definition in (*RUNTIME_TOOL_CATALOG.values(), *workspace_definitions)
        if definition.configurable and definition.name not in excluded
    )


def has_selected_account(deps: RuntimeDeps | None, tool_name: str) -> bool:
    """Checks whether the run can use the tool with the accounts selected so far.

    True for every tool that doesn't bind to an integration account.
    """
    definition = resolve_runtime_tool_definition(
        tool_name, getattr(deps, "workspace_tool_definitions", ())
    )
    if definition is None or definition.integration_binding is None:
        return True
    active_context = getattr(deps, "active_context", None)
    return active_context is not None and bool(
        active_context.compatible_entries(definition.integration_binding)
    )


def list_selected_bindings(
    agent: Agent,
    *,
    workspace: object | None,
    disabled_tool_names: frozenset[str] = frozenset(),
    workspace_definitions: Sequence[RuntimeToolDefinition] = (),
) -> frozenset[IntegrationToolBinding]:
    """Returns the account bindings of the agent's selected, allowed integration tools."""
    bindings: set[IntegrationToolBinding] = set()
    for name in resolve_selected_tool_names(agent, workspace_definitions):
        definition = resolve_runtime_tool_definition(name, workspace_definitions)
        if (
            definition is not None
            and definition.integration_binding is not None
            and permissions.is_tool_allowed(
                definition,
                workspace=workspace,
                agent=agent,
                disabled_tool_names=disabled_tool_names,
            )
        ):
            bindings.add(definition.integration_binding)
    return frozenset(bindings)


def list_selected_provider_keys(
    agent: Agent,
    *,
    workspace: object | None,
    disabled_tool_names: frozenset[str] = frozenset(),
    workspace_definitions: Sequence[RuntimeToolDefinition] = (),
) -> frozenset[str]:
    """Returns the integration providers that the agent's selected, allowed tools bind to."""
    bindings = list_selected_bindings(
        agent,
        workspace=workspace,
        disabled_tool_names=disabled_tool_names,
        workspace_definitions=workspace_definitions,
    )
    return frozenset(key for binding in bindings for key in binding.provider_keys)


def list_allowed_tool_definitions(
    *,
    workspace: object | None,
    agent: Agent | None = None,
    disabled_tool_names: frozenset[str] = frozenset(),
    workspace_definitions: Sequence[RuntimeToolDefinition] = (),
) -> list[RuntimeToolDefinition]:
    """Return registry entries visible in the supplied workspace context."""
    return sorted(
        (
            definition
            for definition in (*RUNTIME_TOOL_CATALOG.values(), *workspace_definitions)
            if definition.configurable
            and permissions.is_tool_allowed(
                definition,
                workspace=workspace,
                agent=agent,
                disabled_tool_names=disabled_tool_names,
            )
        ),
        key=lambda definition: (definition.provider, definition.name),
    )


def list_tool_presentations(
    workspace_definitions: Sequence[RuntimeToolDefinition] = (),
) -> list[RuntimeToolDefinition]:
    """Return every first-party runtime entry's display metadata."""
    return sorted(
        (
            *RUNTIME_TOOL_CATALOG.values(),
            *RUNTIME_OWNED_TOOL_DEFINITIONS,
            *workspace_definitions,
        ),
        key=lambda definition: definition.name,
    )


def _normalize_tool_names(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        raise ModelConfigurationError(
            "Agent tool names must be a list",
            details={"tool_names_type": type(raw).__name__},
        )
    normalized = []
    for value in raw:
        if not isinstance(value, str) or not value.strip():
            raise ModelConfigurationError(
                "Agent tool_names contains an invalid tool name",
                details={"tool_name": value},
            )
        normalized.append(value.strip())
    return normalized


def _normalize_tool_policies(raw: Any) -> dict[str, ToolPolicy]:
    if not isinstance(raw, dict):
        raise ModelConfigurationError(
            "Agent tool_policies must be an object",
            details={"tool_policies_type": type(raw).__name__},
        )

    policies: dict[str, ToolPolicy] = {}
    for name, policy in raw.items():
        if not isinstance(name, str) or not name.strip():
            raise ModelConfigurationError(
                "Agent tool_policies contains an invalid tool name",
                details={"tool_name": name},
            )
        if policy not in {TOOL_POLICY_AUTO, TOOL_POLICY_APPROVAL}:
            raise ModelConfigurationError(
                "Agent tool_policies contains an invalid policy",
                details={
                    "tool_name": name,
                    "tool_policy": policy,
                    "valid_tool_policies": [TOOL_POLICY_AUTO, TOOL_POLICY_APPROVAL],
                },
            )
        policies[name.strip()] = policy
    return policies


def _derive_label(name: str) -> str:
    return name.replace("_", " ").capitalize()
