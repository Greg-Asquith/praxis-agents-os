# apps/api/services/agents/runtime/tools/contract.py

"""Runtime tool catalog value types."""

import inspect
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field as dataclass_field, replace
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Literal,
    TypeAliasType,
    get_args,
    get_origin,
    get_type_hints,
)

from pydantic import BaseModel
from pydantic_ai import Tool

from services.agents.models.domain import ModelConfigurationError
from services.agents.runtime.context import RuntimeDeps

if TYPE_CHECKING:
    from services.agents.runtime.entity_references.domain import ScopedEntityReference

ToolPolicy = Literal["auto", "approval"]
ToolEffect = Literal["read", "write"]
ToolEffectScope = Literal["internal", "external"]
ToolEgress = Literal["none", "provider_query", "arbitrary_url", "external_write"]
RunReadKind = Literal["standard", "metered"]
ToolFieldFormat = Literal[
    "text",
    "multiline",
    "markdown",
    "html",
    "bytes",
    "datetime",
    "boolean",
    "url",
    "list",
    "number",
    "keyvalue",
    "records",
    "entity",
    "entity_list",
    "structured",
]
ToolRecordCellFormat = Literal["text", "number", "list", "keyvalue", "scalar_or_list"]
# Share of an approval card row on wider screens; auto keeps the format's default.
ToolFieldWidth = Literal["auto", "full", "half", "third"]
VALID_TOOL_FIELD_WIDTHS = frozenset({"auto", "full", "half", "third"})

TOOL_POLICY_AUTO: ToolPolicy = "auto"
TOOL_POLICY_APPROVAL: ToolPolicy = "approval"
VALID_TOOL_POLICIES = frozenset({TOOL_POLICY_AUTO, TOOL_POLICY_APPROVAL})
TOOL_EFFECT_READ: ToolEffect = "read"
TOOL_EFFECT_WRITE: ToolEffect = "write"
VALID_TOOL_EFFECTS = frozenset({TOOL_EFFECT_READ, TOOL_EFFECT_WRITE})
TOOL_EFFECT_SCOPE_INTERNAL: ToolEffectScope = "internal"
TOOL_EFFECT_SCOPE_EXTERNAL: ToolEffectScope = "external"
VALID_TOOL_EFFECT_SCOPES = frozenset({TOOL_EFFECT_SCOPE_INTERNAL, TOOL_EFFECT_SCOPE_EXTERNAL})
TOOL_EGRESS_NONE: ToolEgress = "none"
TOOL_EGRESS_PROVIDER_QUERY: ToolEgress = "provider_query"
TOOL_EGRESS_ARBITRARY_URL: ToolEgress = "arbitrary_url"
TOOL_EGRESS_EXTERNAL_WRITE: ToolEgress = "external_write"
VALID_TOOL_EGRESS = frozenset(
    {
        TOOL_EGRESS_NONE,
        TOOL_EGRESS_PROVIDER_QUERY,
        TOOL_EGRESS_ARBITRARY_URL,
        TOOL_EGRESS_EXTERNAL_WRITE,
    }
)
_TOOL_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
_TOOL_PROVIDER_PATTERN = re.compile(r"^[a-z][a-z0-9_-]*$")
_CODE_MODE_MACHINERY_TOOL_NAMES = frozenset(
    {
        "delegate_to_agent",
        "list_delegate_agents",
        "load_capability",
        "report_completion",
        "run_code",
        "run_script",
        "run_subagent",
    }
)
_INTEGRATION_PARAMETER_DENYLIST = frozenset(
    {
        "account_id",
        "base_id",
        "connection_id",
        "connection_label",
        "customer_id",
        "integration_resource_id",
        "mailbox",
        "principal",
        "resource_id",
    }
)
VALID_TOOL_FIELD_FORMATS = frozenset(
    {
        "text",
        "multiline",
        "markdown",
        "html",
        "bytes",
        "datetime",
        "boolean",
        "url",
        "list",
        "number",
        "keyvalue",
        "records",
        "entity",
        "entity_list",
        "structured",
    }
)
EDITABLE_TOOL_FIELD_FORMATS = frozenset(
    {
        "text",
        "multiline",
        "markdown",
        "html",
        "number",
        "datetime",
        "boolean",
        "list",
        "keyvalue",
        "records",
        "entity",
        "entity_list",
        "structured",
    }
)
STRING_TOOL_FIELD_FORMATS = frozenset({"text", "multiline", "markdown"})
RECORDS_FIELD_MAX_ROWS = 500
# Semantic icon tokens the web client maps to concrete icons.
VALID_TOOL_ICONS = frozenset(
    {
        "tool",
        "database",
        "file",
        "file-plus",
        "files",
        "search",
        "globe",
        "list-todo",
        "sparkles",
        "bot",
        "image",
        "captions",
        "video",
        "book",
        "link",
        "mail",
        "gmail",
        "icloud_mail",
        "icloud_calendar",
        "google_ads",
        "google_analytics",
        "google_search_console",
        "airtable",
        "bigquery",
        "meta_ads",
        "microsoft_teams",
        "notion",
        "outlook_mail",
        "outlook_calendar",
        "sharepoint",
        "google_drive",
        "google_sheets",
        "chart",
        "code",
        "workflow",
        "palette",
        "layout-grid",
    }
)


@dataclass(frozen=True)
class ToolFieldColumn:
    """One declared scalar column in a records argument field."""

    key: str
    label: str
    format: ToolRecordCellFormat = "text"
    options: tuple[str, ...] = ()
    placeholder: str = ""
    required: bool = False
    secondary: bool = False
    default_value: str | int | float | bool | None = None
    max_entries: int | None = None


@dataclass(frozen=True)
class ToolFieldPresentation:
    """One argument or result key rendered as a labelled field in the web client."""

    key: str
    label: str
    format: ToolFieldFormat = "text"
    editable: bool = False
    placeholder: str = ""
    options: tuple[str, ...] = ()
    secondary: bool = False
    options_by_field: str | None = None
    options_by_value: dict[str, tuple[str, ...]] = dataclass_field(default_factory=dict)
    # Display text for options whose value isn't readable, such as model IDs.
    option_labels: dict[str, str] = dataclass_field(default_factory=dict)
    entity_kind: str | None = None
    # Entity kinds a structured field holds, so its card can search and pick them.
    entity_kinds: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    columns: tuple[ToolFieldColumn, ...] = ()
    min_rows: int = 0
    width: ToolFieldWidth = "auto"
    # Shows an empty optional field's editor instead of an "Add" button.
    show_empty: bool = False


@dataclass(frozen=True)
class ToolPresentation:
    """Declarative display config for one tool; `{key}` templates resolve client-side."""

    icon: str = "tool"
    running_label: str = ""
    completed_label: str = ""
    failed_label: str = ""
    approval_title: str = ""
    approval_prompt: str = ""
    approve_label: str = ""
    arg_fields: tuple[ToolFieldPresentation, ...] = ()
    result_fields: tuple[ToolFieldPresentation, ...] = ()
    form_schema: dict[str, Any] | None = None


@dataclass(frozen=True)
class IntegrationToolBinding:
    """Provider/resource compatibility declared by one integration tool."""

    provider_keys: frozenset[str]
    resource_types: frozenset[str]
    requires_write: bool = False


@dataclass(frozen=True)
class RuntimeToolDefinition:
    """One Python-owned runtime tool entry."""

    name: str
    function: Callable[..., Any]
    description: str
    version: int = 1
    provider: str = "core"
    label: str = ""
    effect: ToolEffect = TOOL_EFFECT_READ
    effect_scope: ToolEffectScope = TOOL_EFFECT_SCOPE_INTERNAL
    egress: ToolEgress = TOOL_EGRESS_NONE
    code_eligible: bool = False
    takes_ctx: bool = False
    default_policy: ToolPolicy = TOOL_POLICY_AUTO
    supports_auto: bool = True
    supports_approval: bool = True
    timeout: float | None = None
    max_retries: int | None = None
    args_validator: Callable[..., Any] | None = None
    defer_loading: bool = True
    """Hide the schema until tool search finds it; core tools the model always needs opt out."""
    effect_scope_resolver: Callable[[dict[str, Any]], ToolEffectScope] | None = None
    output_model: type[BaseModel] | None = None
    """Declared output contract, enforced by the tool dispatch layer."""
    max_result_chars: int | None = None
    """Optional result bound overriding the runtime default for its value type."""
    max_public_result_chars: int | None = None
    """Maximum serialized characters allowed in explicit transcript-only output."""
    preview_list_path: str | None = None
    """Dot-separated list path, with * for fan-out entries, to preview on overflow."""
    configurable: bool = True
    auto_mount: bool = False
    always_allowed_when_mounted: bool = False
    integration_binding: IntegrationToolBinding | None = None
    run_read: RunReadKind | None = None
    """Lets a widget or an Artifact read with this tool through a run of its own.

    Set it only on a read that works in a conversation with no history and no files, and
    that changes nothing. "metered" marks a tool that costs the workspace on each call.
    """
    availability_check: Callable[[], bool] | None = None
    approval_display_args: (
        Callable[
            [RuntimeDeps, dict[str, Any]],
            dict[str, Any] | Awaitable[dict[str, Any]],
        ]
        | None
    ) = None
    """Read-only approval preview; may read providers at length but must not write via deps.db."""
    approval_review_fields: tuple[str, ...] = ()
    approval_review_action: (
        Callable[[RuntimeDeps, str, dict[str, Any]], Awaitable[dict[str, Any]]] | None
    ) = None
    """A person's card action, such as a test send, that replaces the display projection on review.

    Called with the pending tool call's ID and the reviewed arguments. Approval then needs a
    review of the current review fields, even when nothing was edited.
    """
    approval_input_model: type[BaseModel] | None = None
    presentation: ToolPresentation = ToolPresentation()
    _serialized_input_schema: dict[str, Any] | None = dataclass_field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    _input_schema_cached: bool = dataclass_field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )

    @property
    def readable_without_run(self) -> bool:
        """Whether a Home widget or an Artifact can read with this tool, with no run.

        Every automatic read of a connected account can. Such a tool gets `AccountReadDeps`,
        so it must not reach for the run, the agent, or the conversation.
        """
        binding = self.integration_binding
        return (
            self.effect == TOOL_EFFECT_READ
            and binding is not None
            and not binding.requires_write
            and self.supports_auto
            and self.takes_ctx
            and self.args_validator is None
        )

    @property
    def can_act_from_artifact(self) -> bool:
        """Whether an Artifact can declare this tool as an action.

        Any change that can wait for the person's approval can. Implements "Actions" in
        docs/architecture/artifacts-that-use-tools.md.
        """
        return (
            self.effect == TOOL_EFFECT_WRITE
            and self.supports_approval
            and self.name not in _CODE_MODE_MACHINERY_TOOL_NAMES
        )

    def allowed_policies(self) -> frozenset[ToolPolicy]:
        """Return the policies this tool can run under."""
        allowed: set[ToolPolicy] = set()
        if self.supports_auto:
            allowed.add(TOOL_POLICY_AUTO)
        if self.supports_approval:
            allowed.add(TOOL_POLICY_APPROVAL)
        return frozenset(allowed)

    def serialized_input_schema(self) -> dict[str, Any] | None:
        """Return the registration-cached JSON schema for function arguments."""
        if not self._input_schema_cached:
            schema = self.to_pydantic_tool().tool_def.parameters_json_schema
            object.__setattr__(self, "_serialized_input_schema", schema)
            object.__setattr__(self, "_input_schema_cached", True)
        return self._serialized_input_schema

    def to_pydantic_tool(
        self,
        *,
        policy: ToolPolicy | None = None,
        defer_loading: bool | None = None,
    ) -> Tool[RuntimeDeps]:
        """Build the Pydantic AI tool instance for one turn."""
        resolved_policy = policy or self.default_policy
        if resolved_policy not in VALID_TOOL_POLICIES:
            raise ModelConfigurationError(
                "Unknown runtime tool policy",
                details={
                    "tool_name": self.name,
                    "tool_policy": resolved_policy,
                    "valid_tool_policies": sorted(VALID_TOOL_POLICIES),
                },
            )
        allowed_policies = self.allowed_policies()
        if resolved_policy not in allowed_policies:
            raise ModelConfigurationError(
                "Runtime tool policy is not supported by this tool",
                details={
                    "tool_name": self.name,
                    "tool_policy": resolved_policy,
                    "allowed_tool_policies": sorted(allowed_policies),
                },
            )

        tool = Tool(
            self.function,
            takes_ctx=self.takes_ctx,
            name=self.name,
            description=self.description,
            max_retries=self.max_retries,
            requires_approval=resolved_policy == TOOL_POLICY_APPROVAL,
            args_validator=self.args_validator,
            timeout=self.timeout,
            defer_loading=self.defer_loading if defer_loading is None else defer_loading,
            include_return_schema=self.code_eligible and self.output_model is not None,
        )
        if self.code_eligible and self.output_model is not None:
            # Workflows use the declared result shape, not the handler's return annotation.
            tool.function_schema = replace(
                tool.function_schema,
                return_schema=_acyclic_return_schema(
                    self.output_model.model_json_schema(mode="serialization")
                ),
            )
        return tool


def _acyclic_return_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Unconstrains references back into a loop; Vertex AI rejects self-referencing schemas.

    Each looping definition keeps its own union, so Code Mode stubs still name its value types.
    """
    definitions: dict[str, Any] = schema.get("$defs", {})
    references = {
        name: set(re.findall(r'"#/\$defs/([^"]+)"', json.dumps(body)))
        for name, body in definitions.items()
    }

    def reaches(start: str, target: str) -> bool:
        seen: set[str] = set()
        pending = list(references.get(start, ()))
        while pending:
            name = pending.pop()
            if name == target:
                return True
            if name not in seen:
                seen.add(name)
                pending.extend(references.get(name, ()))
        return False

    cyclic = {name for name in definitions if reaches(name, name)}
    if not cyclic:
        return schema
    cyclic_refs = {f"#/$defs/{name}" for name in cyclic}

    def cut(node: Any) -> Any:
        if isinstance(node, dict):
            if node.get("$ref") in cyclic_refs:
                return {}
            return {key: cut(value) for key, value in node.items()}
        if isinstance(node, list):
            return [cut(item) for item in node]
        return node

    return {
        **schema,
        "$defs": {
            name: cut(body) if name in cyclic else body for name, body in definitions.items()
        },
    }


def validate_definition(definition: RuntimeToolDefinition) -> None:
    """Validate import-time invariants for one runtime tool definition."""
    if not _TOOL_NAME_PATTERN.fullmatch(definition.name):
        raise RuntimeError("Runtime tool name must be non-blank snake_case starting with a letter")
    if not _TOOL_PROVIDER_PATTERN.fullmatch(definition.provider):
        raise RuntimeError("Runtime tool provider must be a lowercase token starting with a letter")
    if not definition.description.strip():
        raise RuntimeError("Runtime tool description must not be blank")
    if definition.version < 1:
        raise RuntimeError("Runtime tool version must be greater than or equal to one")
    if definition.effect not in VALID_TOOL_EFFECTS:
        raise RuntimeError("Runtime tool effect must be read or write")
    if definition.effect_scope not in VALID_TOOL_EFFECT_SCOPES:
        raise RuntimeError("Runtime tool effect scope must be internal or external")
    if definition.egress not in VALID_TOOL_EGRESS:
        raise RuntimeError("Runtime tool egress must be a known classification")
    if definition.code_eligible and (
        definition.name in _CODE_MODE_MACHINERY_TOOL_NAMES or definition.always_allowed_when_mounted
    ):
        raise RuntimeError("Runtime machinery tools cannot be code eligible")
    if definition.max_result_chars is not None and definition.max_result_chars < 1:
        raise RuntimeError("Runtime tool max_result_chars must be greater than zero")
    if definition.max_public_result_chars is not None and definition.max_public_result_chars < 1:
        raise RuntimeError("Runtime tool max_public_result_chars must be greater than zero")
    if definition.preview_list_path is not None and not re.fullmatch(
        r"[A-Za-z_][A-Za-z0-9_]*(?:\.(?:[A-Za-z_][A-Za-z0-9_]*|\*))*",
        definition.preview_list_path,
    ):
        raise RuntimeError(
            "Runtime tool preview_list_path must be a dotted path with optional * segments"
        )
    if (
        definition.effect == TOOL_EFFECT_READ
        and definition.effect_scope != TOOL_EFFECT_SCOPE_INTERNAL
    ):
        raise RuntimeError("Read runtime tools must use internal effect scope")
    if definition.effect == TOOL_EFFECT_READ and definition.effect_scope_resolver is not None:
        raise RuntimeError("Read runtime tools cannot provide an effect scope resolver")
    is_external_write = definition.effect == TOOL_EFFECT_WRITE and (
        definition.effect_scope == TOOL_EFFECT_SCOPE_EXTERNAL
        or definition.effect_scope_resolver is not None
    )
    if (definition.egress == TOOL_EGRESS_EXTERNAL_WRITE) != is_external_write:
        raise RuntimeError(
            "External-effect write runtime tools must use external_write egress, and only those tools may use it"
        )
    if (
        definition.effect == TOOL_EFFECT_WRITE
        and not is_external_write
        and definition.egress != TOOL_EGRESS_NONE
        and not (
            definition.egress == TOOL_EGRESS_PROVIDER_QUERY
            and definition.integration_binding is not None
            and not definition.integration_binding.requires_write
        )
    ):
        raise RuntimeError(
            "Internal-only write runtime tools require none egress or a read-only integration query"
        )
    if definition.run_read is not None and (
        definition.effect != TOOL_EFFECT_READ
        or definition.integration_binding is not None
        or not definition.supports_auto
        or definition.name in _CODE_MODE_MACHINERY_TOOL_NAMES
    ):
        raise RuntimeError(
            "Only an automatic read with no connected account can be read through a run"
        )
    _validate_integration_binding(definition)
    _validate_presentation(definition)

    allowed_policies = definition.allowed_policies()
    if not allowed_policies:
        raise RuntimeError("Runtime tool must support at least one policy")
    if definition.default_policy not in allowed_policies:
        raise RuntimeError("Runtime tool default policy must be supported by the tool")
    if definition.auto_mount and definition.configurable:
        raise RuntimeError("Auto-mounted runtime tools cannot be configurable")
    if definition.always_allowed_when_mounted and (
        definition.configurable
        or definition.effect_scope != TOOL_EFFECT_SCOPE_INTERNAL
        or definition.default_policy != TOOL_POLICY_AUTO
        or not definition.supports_auto
        or definition.supports_approval
    ):
        raise RuntimeError(
            "Always-allowed runtime tools must be non-configurable, internal, and auto-only"
        )
    if (
        definition.effect == TOOL_EFFECT_WRITE
        and not definition.supports_approval
        and not definition.auto_mount
        and not definition.always_allowed_when_mounted
    ):
        raise RuntimeError("Write runtime tools must support approval policy")


def _validate_integration_binding(definition: RuntimeToolDefinition) -> None:
    binding = definition.integration_binding
    if binding is None:
        return
    if not binding.provider_keys or not binding.resource_types:
        raise RuntimeError("Integration bindings require provider keys and resource types")

    from services.integrations.manifest import PROVIDER_KEY_PATTERN, PROVIDER_MANIFESTS

    if any(not PROVIDER_KEY_PATTERN.fullmatch(key) for key in binding.provider_keys):
        raise RuntimeError("Integration binding provider keys must be lowercase snake_case")
    if any(not _TOOL_PROVIDER_PATTERN.fullmatch(kind) for kind in binding.resource_types):
        raise RuntimeError("Integration binding resource types must be lowercase tokens")
    unknown_providers = binding.provider_keys.difference(PROVIDER_MANIFESTS)
    if unknown_providers:
        raise RuntimeError(
            f"Integration binding has unknown provider keys: {', '.join(sorted(unknown_providers))}"
        )
    declared_resource_types = {
        resource_type
        for provider_key in binding.provider_keys
        for resource_type in PROVIDER_MANIFESTS[provider_key].resource_types
    }
    unknown_resource_types = binding.resource_types.difference(declared_resource_types)
    if unknown_resource_types:
        raise RuntimeError(
            "Integration binding has undeclared resource types: "
            f"{', '.join(sorted(unknown_resource_types))}"
        )
    if binding.requires_write and definition.effect != TOOL_EFFECT_WRITE:
        raise RuntimeError("Write-required integration bindings require a write tool")
    if definition.egress == TOOL_EGRESS_EXTERNAL_WRITE and not binding.requires_write:
        raise RuntimeError("External-write integration tools require a write-required binding")
    parameter_names = set(inspect.signature(definition.function).parameters)
    if parameter_names.intersection(_INTEGRATION_PARAMETER_DENYLIST):
        raise RuntimeError(
            "Integration tools must not take connection/account parameters; context is server-resolved"
        )
    integration_reference_types(definition)


def integration_reference_types(
    definition: RuntimeToolDefinition,
) -> frozenset[type["ScopedEntityReference"]]:
    """Return scoped reference types nested anywhere in a tool's input contract."""
    from services.agents.runtime.entity_references.domain import ScopedEntityReference

    reference_types: set[type[ScopedEntityReference]] = set()
    type_hints = get_type_hints(definition.function, include_extras=True)
    for parameter in inspect.signature(definition.function).parameters.values():
        _validate_nested_integration_parameter(
            type_hints.get(parameter.name, parameter.annotation),
            reference_types=reference_types,
        )
    return frozenset(reference_types)


def _validate_nested_integration_parameter(
    annotation: Any,
    seen_models: set[type[BaseModel]] | None = None,
    reference_types: set[type["ScopedEntityReference"]] | None = None,
) -> None:
    """Permit scope keys only inside the registered scoped-reference base type."""
    from services.agents.runtime.entity_references.domain import ScopedEntityReference

    if seen_models is None:
        seen_models = set()
    if reference_types is None:
        reference_types = set()
    # A `type` alias hides its value from get_origin, so walk the value it names.
    if isinstance(annotation, TypeAliasType):
        _validate_nested_integration_parameter(annotation.__value__, seen_models, reference_types)
        return
    origin = get_origin(annotation)
    if origin is Annotated:
        args = get_args(annotation)
        if args:
            _validate_nested_integration_parameter(args[0], seen_models, reference_types)
        return
    if origin is not None:
        for argument in get_args(annotation):
            _validate_nested_integration_parameter(argument, seen_models, reference_types)
        return
    if not inspect.isclass(annotation) or not issubclass(annotation, BaseModel):
        return
    if annotation in seen_models:
        return
    seen_models.add(annotation)
    if issubclass(annotation, ScopedEntityReference):
        reference_types.add(annotation)
    nested_names = set(annotation.model_fields)
    forbidden = nested_names.intersection(_INTEGRATION_PARAMETER_DENYLIST)
    if forbidden and not issubclass(annotation, ScopedEntityReference):
        raise RuntimeError(
            "Integration scope fields are allowed only inside registered scoped references"
        )
    for field in annotation.model_fields.values():
        _validate_nested_integration_parameter(field.annotation, seen_models, reference_types)


def _validate_presentation(definition: RuntimeToolDefinition) -> None:
    presentation = definition.presentation
    review_fields = set(definition.approval_review_fields)
    editable_fields = {field.key for field in presentation.arg_fields if field.editable}
    entity_fields = {
        field.key
        for field in presentation.arg_fields
        if field.editable
        and (
            (field.format in {"entity", "entity_list"} and field.entity_kind)
            or (field.format == "structured" and field.entity_kinds)
        )
    }
    # The review action, or else the first review field's entity references, authorises it.
    if review_fields and (
        len(review_fields) != len(definition.approval_review_fields)
        or not review_fields.issubset(editable_fields)
        or (
            definition.approval_review_action is None
            and definition.approval_review_fields[0] not in entity_fields
        )
        or definition.approval_display_args is None
    ):
        raise RuntimeError(
            "Approval review fields require unique editable arguments, led by a field that "
            "holds entity references unless the tool has a review action, and display projection"
        )
    if definition.approval_review_action is not None and not review_fields:
        raise RuntimeError("An approval review action requires approval review fields")
    # Nothing else checks a nested edit's shape, so the tool's own model must.
    if definition.approval_input_model is None and any(
        field.editable and field.format == "structured" for field in presentation.arg_fields
    ):
        raise RuntimeError("Editable structured fields require an approval input model")
    if presentation.icon not in VALID_TOOL_ICONS:
        raise RuntimeError(
            f"Runtime tool presentation icon must be one of the known tokens, got {presentation.icon!r}"
        )
    if presentation.approve_label and not presentation.approve_label.strip():
        raise RuntimeError("Runtime tool presentation approve label must not be blank")
    for field in (*presentation.arg_fields, *presentation.result_fields):
        _validate_presentation_field_shape(field)
        _validate_record_columns(field)
        _validate_presentation_entity(field)
    for field in presentation.result_fields:
        if field.editable:
            raise RuntimeError("Runtime tool result presentation fields cannot be editable")
        if field.secondary:
            raise RuntimeError("Runtime tool result presentation fields cannot be secondary")
    schema = definition.serialized_input_schema()
    properties = set(schema.get("properties", {})) if isinstance(schema, dict) else set()
    # Pydantic AI unwraps a lone model-typed parameter, which silently drops its wrapper key.
    missing_keys = sorted(
        field.key for field in presentation.arg_fields if field.key not in properties
    )
    if missing_keys:
        raise RuntimeError(
            "Runtime tool presentation arg fields must name input arguments: "
            f"{', '.join(missing_keys)}"
        )
    # The card refuses an edit that adds a value the agent left out of any other field.
    required = set(schema.get("required", [])) if isinstance(schema, dict) else set()
    unmarked_optional = sorted(
        field.key
        for field in presentation.arg_fields
        if field.editable
        and field.key not in required
        and not field.secondary
        and not field.options
    )
    if unmarked_optional:
        raise RuntimeError(
            "Editable fields for optional input arguments must be secondary or declare options: "
            f"{', '.join(unmarked_optional)}"
        )
    _validate_structured_review_fields(definition, required)
    for field in presentation.arg_fields:
        dependencies = set(field.depends_on)
        if field.options_by_field is not None:
            dependencies.add(field.options_by_field)
        unknown_dependencies = dependencies.difference(properties)
        if unknown_dependencies:
            raise RuntimeError(
                "Runtime tool presentation field dependencies must name input arguments: "
                f"{', '.join(sorted(unknown_dependencies))}"
            )


def _validate_structured_review_fields(
    definition: RuntimeToolDefinition, required: set[str]
) -> None:
    # The review check reads each structured key from the approval model, with or without it.
    model = definition.approval_input_model
    model_fields = model.model_fields if model is not None else {}
    review_fields = set(definition.approval_review_fields)
    mismatched = sorted(
        field.key
        for field in definition.presentation.arg_fields
        if field.key in review_fields
        and field.format == "structured"
        and (
            field.key not in model_fields
            or (field.key not in required and model_fields[field.key].is_required())
        )
    )
    if mismatched:
        raise RuntimeError(
            "Structured review fields must be approval input model fields, optional there "
            f"when the input is optional: {', '.join(mismatched)}"
        )


def _validate_presentation_field_shape(field: ToolFieldPresentation) -> None:
    if not field.key.strip():
        raise RuntimeError("Runtime tool presentation field keys must not be blank")
    if not field.label.strip():
        raise RuntimeError("Runtime tool presentation field labels must not be blank")
    if field.format not in VALID_TOOL_FIELD_FORMATS:
        raise RuntimeError(
            f"Runtime tool presentation field format must be one of the known formats, got {field.format!r}"
        )
    if field.editable and field.format not in EDITABLE_TOOL_FIELD_FORMATS:
        raise RuntimeError("Editable runtime tool presentation fields must use an editable format")
    if field.width not in VALID_TOOL_FIELD_WIDTHS:
        raise RuntimeError(f"Runtime tool presentation field width is unknown, got {field.width!r}")
    if field.show_empty and not (field.editable and field.secondary):
        raise RuntimeError("Only editable secondary fields can show their empty editor")
    _validate_presentation_field_options(field)
    _validate_presentation_record_shape(field)


def _validate_presentation_field_options(field: ToolFieldPresentation) -> None:
    if (field.options or field.placeholder) and not field.editable:
        raise RuntimeError(
            "Runtime tool presentation field options and placeholders require editable fields"
        )
    if field.options and field.format not in STRING_TOOL_FIELD_FORMATS:
        raise RuntimeError("Runtime tool presentation field options require a string-shaped format")
    normalized_options = [option.strip() for option in field.options]
    if any(not option for option in normalized_options):
        raise RuntimeError("Runtime tool presentation field options must not be blank")
    if len(normalized_options) != len(set(normalized_options)):
        raise RuntimeError("Runtime tool presentation field options must be unique")

    if bool(field.options_by_field) != bool(field.options_by_value):
        raise RuntimeError("Conditional field options require a controlling field and values")
    if field.options_by_value and not field.options:
        raise RuntimeError("Conditional field options require declared options")
    for value, options in field.options_by_value.items():
        if not value.strip() or not options or len(options) != len(set(options)):
            raise RuntimeError(
                "Conditional field options require non-blank keys and unique options"
            )
        if not set(options).issubset(field.options):
            raise RuntimeError("Conditional field options must be a subset of declared options")
    if not set(field.option_labels).issubset(field.options) or any(
        not label.strip() for label in field.option_labels.values()
    ):
        raise RuntimeError("Option labels must name declared options and must not be blank")


def _validate_presentation_record_shape(field: ToolFieldPresentation) -> None:
    if field.columns and field.format != "records":
        raise RuntimeError("Runtime tool presentation field columns require the records format")
    if field.format == "records" and not field.columns:
        raise RuntimeError("Records runtime tool presentation fields require columns")
    if type(field.min_rows) is not int or field.min_rows < 0:
        raise RuntimeError(
            "Runtime tool presentation field min_rows must be a non-negative integer"
        )
    if field.format != "records" and field.min_rows != 0:
        raise RuntimeError("Runtime tool presentation field min_rows requires the records format")
    if field.min_rows > RECORDS_FIELD_MAX_ROWS:
        raise RuntimeError(
            f"Runtime tool presentation field min_rows cannot exceed {RECORDS_FIELD_MAX_ROWS}"
        )


def _validate_presentation_entity(field: ToolFieldPresentation) -> None:
    is_entity = field.format in {"entity", "entity_list"}
    if is_entity and field.entity_kind is None:
        raise RuntimeError("Entity runtime tool presentation fields require an entity kind")
    if not is_entity and field.entity_kind is not None:
        raise RuntimeError("Non-entity runtime tool presentation fields cannot set entity kind")
    if field.entity_kinds and field.format != "structured":
        raise RuntimeError("Only structured runtime tool presentation fields list entity kinds")
    if len(field.entity_kinds) != len(set(field.entity_kinds)):
        raise RuntimeError("Runtime tool presentation field entity kinds must be unique")
    for kind in (field.entity_kind, *field.entity_kinds):
        if kind is not None and not _TOOL_NAME_PATTERN.fullmatch(kind):
            raise RuntimeError("Runtime tool presentation entity kind must be lowercase snake_case")
    if field.depends_on and not is_entity:
        raise RuntimeError("Only entity runtime tool presentation fields can declare dependencies")
    if len(field.depends_on) != len(set(field.depends_on)):
        raise RuntimeError("Runtime tool presentation field dependencies must be unique")
    if field.key in field.depends_on:
        raise RuntimeError("Runtime tool presentation fields cannot depend on themselves")


def _validate_record_columns(field: ToolFieldPresentation) -> None:
    column_keys = [column.key for column in field.columns]
    if len(column_keys) != len(set(column_keys)):
        raise RuntimeError("Runtime tool presentation record column keys must be unique")
    for column in field.columns:
        _validate_record_column(column)


def _validate_record_column(column: ToolFieldColumn) -> None:
    if type(column.required) is not bool:
        raise RuntimeError("Runtime tool presentation record column required must be a boolean")
    if type(column.secondary) is not bool:
        raise RuntimeError("Runtime tool presentation record column secondary must be a boolean")
    if column.format not in {"text", "number", "list", "keyvalue", "scalar_or_list"}:
        raise RuntimeError("Runtime tool presentation record columns must use a supported format")
    if column.options and column.format != "text":
        raise RuntimeError("Runtime tool presentation record column options require text format")
    if not _TOOL_NAME_PATTERN.fullmatch(column.key):
        raise RuntimeError(
            "Runtime tool presentation record column keys must be lowercase snake_case"
        )
    if not column.label.strip():
        raise RuntimeError("Runtime tool presentation record column labels must not be blank")
    normalized_options = [option.strip() for option in column.options]
    if any(not option for option in normalized_options):
        raise RuntimeError("Runtime tool presentation record column options must not be blank")
    if len(normalized_options) != len(set(normalized_options)):
        raise RuntimeError("Runtime tool presentation record column options must be unique")
    _validate_record_column_metadata(column)


def _validate_record_column_metadata(column: ToolFieldColumn) -> None:
    if column.default_value is not None:
        valid_default = (column.format == "text" and isinstance(column.default_value, str)) or (
            column.format == "number"
            and not isinstance(column.default_value, bool)
            and isinstance(column.default_value, int | float)
        )
        if not valid_default:
            raise RuntimeError(
                "Runtime tool presentation record column defaults must match the column format"
            )
        if column.options and column.default_value not in column.options:
            raise RuntimeError(
                "Runtime tool presentation record column defaults must use an allowed option"
            )
    if column.max_entries is not None and (
        column.format != "keyvalue" or type(column.max_entries) is not int or column.max_entries < 1
    ):
        raise RuntimeError(
            "Runtime tool presentation record column max_entries requires a positive keyvalue limit"
        )
