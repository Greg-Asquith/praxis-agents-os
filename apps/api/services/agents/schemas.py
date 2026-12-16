# apps/api/services/agents/schemas.py

"""Pydantic contracts for agent configuration routes."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from models.agent import Agent
from services.agents.builtin.identity import BUILTIN_AGENT_INSTRUCTIONS
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG
from services.agents.runtime.tools.workspace_tools import RESERVED_WORKSPACE_TOOL_PREFIXES
from services.integrations.context.schemas import DefaultContextTargets
from utils.pagination import OffsetPage
from utils.validation import normalize_optional_text

ToolPolicyValue = Literal["auto", "approval"]
VALID_THINKING_VALUES = {"minimal", "low", "medium", "high", "xhigh"}


class AgentRead(BaseModel):
    id: UUID
    name: str
    slug: str
    description: str | None = None
    # For the built-in agent, the workspace instructions that follow base_instructions.
    instructions: str
    # The built-in agent's code-owned instructions; null for other agents.
    base_instructions: str | None = None
    is_builtin: bool
    workspace_id: UUID
    created_by: UUID
    # For an all-tools agent, the resolved selection rather than the stored list.
    tool_names: list[str]
    all_tools: bool
    excluded_tool_names: list[str]
    tool_policies: dict[str, str] | None = None
    allowed_agent_ids: list[UUID]
    subagents_enabled: bool
    model_provider: str | None = None
    model: str | None = None
    model_settings: dict[str, Any] | None = None
    azure_deployment: str | None = None
    max_steps: int | None = None
    progress_reviews_enabled: bool
    default_active_context: DefaultContextTargets | None = None
    is_active: bool
    is_favorite: bool
    last_used_at: datetime | None = None
    metadata_json: dict[str, Any] | None = Field(default=None, serialization_alias="metadata")
    created_at: datetime
    updated_at: datetime
    deleted: bool
    deleted_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @classmethod
    def from_agent(
        cls,
        agent: Agent,
        *,
        extra_tool_names: frozenset[str] = frozenset(),
    ) -> "AgentRead":
        schema = cls.model_validate(agent)
        if schema.is_builtin:
            schema.base_instructions = BUILTIN_AGENT_INSTRUCTIONS
        schema.excluded_tool_names = _configurable_tool_names(
            schema.excluded_tool_names,
            extra_tool_names=extra_tool_names,
        )
        excluded = set(schema.excluded_tool_names)
        schema.tool_names = _configurable_tool_names(
            sorted(set(RUNTIME_TOOL_CATALOG).union(extra_tool_names) - excluded)
            if schema.all_tools
            else schema.tool_names,
            extra_tool_names=extra_tool_names,
        )
        if schema.tool_policies is not None:
            schema.tool_policies = {
                name: policy
                for name, policy in schema.tool_policies.items()
                if name in set(schema.tool_names)
            } or None
        return schema


class AgentsListResponse(OffsetPage):
    agents: list[AgentRead]


class AgentCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    slug: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    instructions: str = Field(min_length=1, max_length=20000)
    tool_names: list[str] = Field(default_factory=list, max_length=100)
    all_tools: bool = False
    excluded_tool_names: list[str] = Field(default_factory=list, max_length=500)
    tool_policies: dict[str, ToolPolicyValue] | None = None
    allowed_agent_ids: list[UUID] = Field(default_factory=list, max_length=100)
    subagents_enabled: bool = False
    model_provider: str | None = Field(default=None, max_length=50)
    model: str | None = Field(default=None, max_length=100)
    model_settings: dict[str, Any] | None = None
    azure_deployment: str | None = Field(default=None, max_length=100)
    max_steps: int | None = Field(default=20, ge=1, le=100)
    progress_reviews_enabled: bool = True
    default_active_context: DefaultContextTargets | None = None
    is_active: bool = True
    is_favorite: bool = False
    metadata_json: dict[str, Any] | None = Field(default=None, alias="metadata")

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("name", "instructions")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("must not be blank")
        return normalized

    @field_validator(
        "slug",
        "description",
        "model_provider",
        "model",
        "azure_deployment",
    )
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return normalize_optional_text(value)

    @field_validator("tool_names", "excluded_tool_names")
    @classmethod
    def normalize_tool_names(cls, value: list[str], info: ValidationInfo) -> list[str]:
        return _normalize_text_list(value, field_name=info.field_name or "tool_names")

    @field_validator("tool_policies")
    @classmethod
    def normalize_tool_policies(
        cls,
        value: dict[str, ToolPolicyValue] | None,
    ) -> dict[str, ToolPolicyValue] | None:
        return _normalize_tool_policy_keys(value)

    @field_validator("model_settings")
    @classmethod
    def validate_model_settings(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _validate_model_settings(value)


class AgentUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    slug: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    instructions: str | None = Field(default=None, max_length=20000)
    tool_names: list[str] | None = Field(default=None, max_length=100)
    all_tools: bool | None = None
    excluded_tool_names: list[str] | None = Field(default=None, max_length=500)
    tool_policies: dict[str, ToolPolicyValue] | None = None
    allowed_agent_ids: list[UUID] | None = Field(default=None, max_length=100)
    subagents_enabled: bool | None = None
    model_provider: str | None = Field(default=None, max_length=50)
    model: str | None = Field(default=None, max_length=100)
    model_settings: dict[str, Any] | None = None
    azure_deployment: str | None = Field(default=None, max_length=100)
    max_steps: int | None = Field(default=None, ge=1, le=100)
    progress_reviews_enabled: bool | None = None
    # Null or no targets clears it.
    default_active_context: DefaultContextTargets | None = None
    is_active: bool | None = None
    is_favorite: bool | None = None
    metadata_json: dict[str, Any] | None = Field(default=None, alias="metadata")

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("name")
    @classmethod
    def normalize_required_when_present(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("must not be blank")
        return normalized

    @field_validator("instructions")
    @classmethod
    def normalize_instructions(cls, value: str | None) -> str | None:
        # Blank is valid only for the built-in agent; the service enforces that.
        return value.strip() if value is not None else None

    @field_validator(
        "slug",
        "description",
        "model_provider",
        "model",
        "azure_deployment",
    )
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return normalize_optional_text(value)

    @field_validator("tool_names", "excluded_tool_names")
    @classmethod
    def normalize_tool_names(
        cls, value: list[str] | None, info: ValidationInfo
    ) -> list[str] | None:
        if value is None:
            return None
        return _normalize_text_list(value, field_name=info.field_name or "tool_names")

    @field_validator("tool_policies")
    @classmethod
    def normalize_tool_policies(
        cls,
        value: dict[str, ToolPolicyValue] | None,
    ) -> dict[str, ToolPolicyValue] | None:
        return _normalize_tool_policy_keys(value)

    @field_validator("model_settings")
    @classmethod
    def validate_model_settings(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _validate_model_settings(value)


def _normalize_text_list(value: list[str], *, field_name: str) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for item in value:
        clean = item.strip()
        if not clean:
            raise ValueError(f"{field_name} must not contain blank values")
        if clean not in seen:
            normalized.append(clean)
            seen.add(clean)
    return normalized


def _configurable_tool_names(
    value: list[str],
    *,
    extra_tool_names: frozenset[str] = frozenset(),
) -> list[str]:
    return [
        name
        for name in value
        if name in extra_tool_names
        or name.startswith(RESERVED_WORKSPACE_TOOL_PREFIXES)
        or (name in RUNTIME_TOOL_CATALOG and RUNTIME_TOOL_CATALOG[name].configurable)
    ]


def _normalize_tool_policy_keys(
    value: dict[str, ToolPolicyValue] | None,
) -> dict[str, ToolPolicyValue] | None:
    if value is None:
        return None
    normalized: dict[str, ToolPolicyValue] = {}
    for raw_name, policy in value.items():
        name = raw_name.strip()
        if not name:
            raise ValueError("tool_policies must not contain blank tool names")
        if name in normalized:
            raise ValueError("tool_policies contains duplicate tool names")
        normalized[name] = policy
    return normalized


def _validate_model_settings(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return None

    thinking = value.get("thinking")
    if (
        thinking is not None
        and not isinstance(thinking, bool)
        and (not isinstance(thinking, str) or thinking not in VALID_THINKING_VALUES)
    ):
        raise ValueError(
            "model_settings.thinking must be true, false, or one of: "
            f"{', '.join(sorted(VALID_THINKING_VALUES))}"
        )

    return dict(value) or None
