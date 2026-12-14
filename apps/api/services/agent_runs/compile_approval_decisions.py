# apps/api/services/agent_runs/compile_approval_decisions.py

"""Compiles current approval leaves into bounded, owner-scoped SDK decisions."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic_ai import DeferredToolResults, ToolApproved, ToolDenied
from pydantic_core import to_jsonable_python
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.auth import AuthorizationError
from core.exceptions.general import AppValidationError, ConflictError
from models.agent_run import AgentRun
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.agent_runs.schemas import AgentRunResumeDecision, AgentRunResumeRequest
from services.agent_runs.utils import denial_message_for_model
from services.agent_runs.validate_override_args import validate_and_canonicalize_override_args
from services.agents.delegation_approval import (
    DELEGATED_APPROVAL_CHILD_DEFERRED_TOOL_RESULTS_KEY,
)
from services.agents.runtime.approval_identity import (
    MAX_PROJECTION_LEAVES,
    approval_id,
    invalid_approval_state,
    proposal_digest,
)

if TYPE_CHECKING:
    from services.agents.runtime.approval_projection import ApprovalGraph, ApprovalLeaf

from services.agents.runtime.approval_state import load_suspended_run_state
from services.agents.runtime.approver_changes import (
    APPROVER_CHANGES_METADATA_KEY,
    describe_approver_changes,
)
from services.agents.runtime.code_mode.approval import build_code_mode_decision_metadata
from services.agents.vendor_confirmation import (
    VENDOR_CONFIRMATION_ANSWER_KEY,
    VendorConfirmationAnswer,
    saved_vendor_confirmation,
)


async def compile_approval_decisions(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    graph: ApprovalGraph,
    runs: Mapping[UUID, AgentRun],
    payload: AgentRunResumeRequest,
) -> DeferredToolResults:
    """Validates every decision before returning executable results without run mutations."""
    from services.agents.runtime.approval_projection import (
        DelegatedApprovalNode,
        WorkflowApprovalNode,
        build_approval_graph,
        project_approval_graph,
    )

    root = runs.get(graph.root_run_id)
    if (
        root is None
        or root.user_id != actor.id
        or root.workspace_id != workspace.id
        or membership.user_id != actor.id
        or membership.workspace_id != workspace.id
    ):
        raise invalid_approval_state("Approval ownership is unavailable")
    current_graph = build_approval_graph(root, runs)
    projection = project_approval_graph(current_graph)
    if project_approval_graph(graph) != projection:
        raise _refresh_required()
    leaves = tuple(
        leaf
        for node in current_graph.nodes
        for leaf in (node.leaves if isinstance(node, DelegatedApprovalNode) else (node,))
    )
    decisions = _resolve_decisions(current_graph, leaves, payload)
    # Bound edits and nested results, including duplicated workflow decision metadata.
    proposal_digest(payload.model_dump(mode="json"))
    results_by_run: dict[UUID, DeferredToolResults] = {}
    for node in leaves:
        leaf = node.leaf if isinstance(node, WorkflowApprovalNode) else node
        owner = runs[leaf.owner_run_id]
        result = results_by_run.setdefault(owner.id, DeferredToolResults())
        decision = decisions[_identity(node)]
        if decision.vendor_choice is not None or saved_vendor_confirmation(leaf.metadata):
            _add_vendor_confirmation_result(result, node, decision, actor)
            continue
        canonical = None
        if decision.decision == "approved":
            canonical = await validate_and_canonicalize_override_args(
                db,
                actor=actor,
                workspace=workspace,
                membership=membership,
                run=owner,
                tool_call=leaf.call,
                override_args=(
                    decision.override_args
                    if decision.override_args is not None
                    else leaf.metadata.get("reviewed_args")
                ),
            )
            from services.agent_runs.utils import validate_retained_review

            validate_retained_review(leaf, canonical or leaf.call.args_as_dict())
        _add_leaf_result(result, node, decision, canonical)
    root_result = results_by_run.setdefault(root.id, DeferredToolResults())
    root_state = load_suspended_run_state(root)
    for node in current_graph.nodes:
        if not isinstance(node, DelegatedApprovalNode):
            continue
        if node.child_run_id is None:
            raise invalid_approval_state("Delegated approval ownership is unavailable")
        root_result.approvals[node.parent_tool_call_id] = ToolApproved()
        root_result.metadata[node.parent_tool_call_id] = {
            **root_state.deferred_tool_requests.metadata[node.parent_tool_call_id],
            DELEGATED_APPROVAL_CHILD_DEFERRED_TOOL_RESULTS_KEY: to_jsonable_python(
                results_by_run[node.child_run_id]
            ),
        }
    proposal_digest(to_jsonable_python(root_result))
    return root_result


def _identity(node: ApprovalLeaf) -> str:
    from services.agents.runtime.approval_projection import WorkflowApprovalNode

    leaf = node.leaf if isinstance(node, WorkflowApprovalNode) else node
    return approval_id(
        owner_run_id=leaf.owner_run_id,
        batch_id=leaf.batch_id,
        tool_call_id=leaf.call.tool_call_id,
        parent_tool_call_id=node.outer_tool_call_id
        if isinstance(node, WorkflowApprovalNode)
        else None,
    )


def _resolve_decisions(
    graph: ApprovalGraph, leaves: tuple[ApprovalLeaf, ...], payload: AgentRunResumeRequest
) -> dict[str, AgentRunResumeDecision]:
    from services.agents.runtime.approval_projection import project_approval_graph

    if len(payload.decisions) != len(leaves) or len(leaves) > MAX_PROJECTION_LEAVES:
        raise _refresh_required()
    projection = project_approval_graph(graph)
    if payload.approval_revision != projection.approval_revision:
        raise _refresh_required()
    expected = {str(item.approval_id): item.tool_call_id for item in projection.approvals}
    keys = [str(decision.approval_id) for decision in payload.decisions]
    if len(set(keys)) != len(keys) or any(
        expected.get(key) != decision.tool_call_id
        for key, decision in zip(keys, payload.decisions, strict=True)
    ):
        raise _refresh_required()
    return {str(key): decision for key, decision in zip(keys, payload.decisions, strict=True)}


def _add_leaf_result(
    results: DeferredToolResults,
    node: ApprovalLeaf,
    decision: AgentRunResumeDecision,
    canonical: dict[str, object] | None,
) -> None:
    from services.agents.runtime.approval_projection import WorkflowApprovalNode
    from services.agents.runtime.dispatch import digest_args

    leaf = node.leaf if isinstance(node, WorkflowApprovalNode) else node
    changes = (
        describe_approver_changes(leaf.call.args_as_dict(), canonical)
        if canonical is not None
        else None
    )
    if isinstance(node, WorkflowApprovalNode):
        effective = canonical if canonical is not None else leaf.call.args_as_dict()
        args_sha256, _ = digest_args(effective)
        results.approvals[node.outer_tool_call_id] = ToolApproved()
        results.metadata[node.outer_tool_call_id] = build_code_mode_decision_metadata(
            approval_metadata=leaf.metadata,
            decision=decision.decision,
            effective_args=effective,
            args_sha256=args_sha256,
            message=denial_message_for_model(decision.message)
            if decision.decision == "denied"
            else None,
            reason=decision.message if decision.decision == "denied" else None,
            approver_changes=changes,
        )
    elif decision.decision == "approved":
        results.approvals[leaf.call.tool_call_id] = ToolApproved(override_args=canonical)
        if changes is not None:
            results.metadata[leaf.call.tool_call_id] = {APPROVER_CHANGES_METADATA_KEY: changes}
    else:
        results.approvals[leaf.call.tool_call_id] = ToolDenied(
            denial_message_for_model(decision.message)
        )
        results.metadata[leaf.call.tool_call_id] = {"reason": decision.message}


def _add_vendor_confirmation_result(
    results: DeferredToolResults,
    node: ApprovalLeaf,
    decision: AgentRunResumeDecision,
    actor: User,
) -> None:
    from services.agents.runtime.approval_projection import WorkflowApprovalNode

    state = (
        None if isinstance(node, WorkflowApprovalNode) else saved_vendor_confirmation(node.metadata)
    )
    if state is None:
        raise AppValidationError(
            "This request isn't a provider confirmation.", field="vendor_choice"
        )
    call_id = node.call.tool_call_id
    if decision.decision == "denied":
        # Refusing needs no provider call: the provider ran nothing and its request expires.
        _add_leaf_result(results, node, decision, None)
        return
    if decision.vendor_choice is None:
        raise AppValidationError("Choose one of the provider's answers.", field="vendor_choice")
    # The provider acts with this person's account, so only they can answer for it.
    if actor.id != state.answerer_user_id:
        raise AuthorizationError(
            "Only the person whose account this uses can answer the provider's confirmation."
        )
    try:
        answer = VendorConfirmationAnswer(state=state, choice=decision.vendor_choice)
    except ValueError as exc:
        raise AppValidationError(
            "Choose one of the provider's answers.", field="vendor_choice"
        ) from exc
    # Changes an approver made before the provider asked stay in force.
    results.approvals[call_id] = ToolApproved(override_args=node.metadata.get("reviewed_args"))
    results.metadata[call_id] = {VENDOR_CONFIRMATION_ANSWER_KEY: answer.model_dump(mode="json")}


def _refresh_required() -> ConflictError:
    return ConflictError(
        "The pending approvals changed. Refresh the conversation before reviewing them.",
        conflicting_resource="agent_run",
        details={"error_code": "approval_refresh_required"},
    )
