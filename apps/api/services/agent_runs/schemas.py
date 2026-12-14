# apps/api/services/agent_runs/schemas.py

"""Pydantic contracts for agent-run routes."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from models.agent_run import AgentRun
from services.agent_runs.domain import RunOutcome
from services.agents.vendor_confirmation import VendorConfirmationChoice
from utils.validation import normalize_optional_text

ResumeDecision = Literal["approved", "denied"]


class AgentRunResumeDecision(BaseModel):
    tool_call_id: str = Field(min_length=1, max_length=256)
    approval_id: UUID
    decision: ResumeDecision
    message: str | None = Field(default=None, max_length=1000)
    override_args: dict[str, Any] | None = None
    # The allowing choice the person picked on a vendor's confirmation form.
    vendor_choice: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("tool_call_id")
    @classmethod
    def normalize_tool_call_id(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("tool_call_id must not be blank")
        return normalized

    @field_validator("message")
    @classmethod
    def normalize_message(cls, value: str | None) -> str | None:
        return normalize_optional_text(value)

    @model_validator(mode="after")
    def validate_override_args(self) -> "AgentRunResumeDecision":
        if self.decision == "denied" and self.override_args is not None:
            raise ValueError("override_args can only be provided for approved decisions")
        if self.vendor_choice is not None and (
            self.decision == "denied" or self.override_args is not None
        ):
            raise ValueError("vendor_choice can only be an approval without override_args")
        return self


class AgentRunResumeRequest(BaseModel):
    decisions: list[AgentRunResumeDecision] = Field(min_length=1)
    approval_revision: str = Field(pattern=r"^[0-9a-f]{64}$")


class AgentRunReviewApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: UUID
    approval_revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    override_args: dict[str, Any]


class PendingDelegatedApprovalRead(BaseModel):
    parent_tool_call_id: str
    parent_tool_name: str
    child_agent_id: UUID
    child_agent_name: str
    child_conversation_id: UUID
    child_run_id: UUID
    pending_approval_count: int = Field(ge=0)


class VendorConfirmationRead(BaseModel):
    """A vendor's confirmation form, with its message reduced to plain Markdown."""

    provider_key: str
    title: str
    message: str
    choices: list[VendorConfirmationChoice]


class PendingToolApprovalRead(BaseModel):
    approval_id: UUID
    owner_run_id: UUID
    root_run_id: UUID
    parent_tool_call_id: str | None = Field(default=None, exclude_if=lambda value: value is None)
    tool_call_id: str
    name: str
    args: Any
    replay_args: Any | None = None
    delegation: PendingDelegatedApprovalRead | None = None
    derived_from_untrusted: bool = False
    taint_sources: list[dict[str, str]] = Field(default_factory=list)
    vendor_confirmation: VendorConfirmationRead | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class NestedTraceEntryRead(BaseModel):
    tool_call_id: str
    tool_name: str
    summary: str
    status: Literal["succeeded", "failed", "pending", "denied"]
    result_excerpt: str | None = None
    presentation_result: Any | None = Field(default=None, exclude_if=lambda value: value is None)
    started_at: str | None = Field(default=None, exclude_if=lambda value: value is None)
    duration_ms: int | None = Field(default=None, ge=0, exclude_if=lambda value: value is None)
    position: int = Field(ge=1)


class PendingWorkflowToolApprovalRead(PendingToolApprovalRead):
    parent_tool_call_id: str


class PendingWorkflowStateRead(BaseModel):
    owner_run_id: UUID
    root_run_id: UUID
    delegation: PendingDelegatedApprovalRead | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    outer_tool_call_id: str
    code: str
    reason: str | None = None
    status: Literal["suspended"] = "suspended"
    nested_trace: list[NestedTraceEntryRead]
    trace_truncated: bool
    pending: PendingWorkflowToolApprovalRead
    recovery: None = None


class AgentRunApprovalStateResponse(BaseModel):
    approval_revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    workflows: list[PendingWorkflowStateRead] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )
    run_id: UUID
    conversation_id: UUID
    approvals: list[PendingToolApprovalRead]
    delegations: list[PendingDelegatedApprovalRead] = Field(default_factory=list)


class PendingApprovalRunRead(BaseModel):
    run_id: UUID
    conversation_id: UUID
    conversation_title: str | None
    agent_id: UUID | None
    agent_name: str | None
    awaiting_since: datetime
    pending_tool_names: list[str]
    delegated_agent_names: list[str]


class PendingApprovalsListResponse(BaseModel):
    items: list[PendingApprovalRunRead]
    total: int


class AgentRunRead(BaseModel):
    id: UUID
    conversation_id: UUID
    agent_id: UUID
    workspace_id: UUID
    user_id: UUID
    parent_run_id: UUID | None = None
    delegation_depth: int
    trigger: str
    status: str
    model_name: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    failed_at: datetime | None = None
    lease_expires_at: datetime | None = None
    error_code: str | None = None
    error_message: str | None = None
    outcome: RunOutcome | None = None
    completion_json: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_run(cls, run: AgentRun) -> "AgentRunRead":
        return cls.model_validate(run)


class AgentRunCancelResponse(BaseModel):
    run: AgentRunRead
    local_cancel_delivered: bool
