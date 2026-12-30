# apps/api/services/agents/runtime/artifact_call.py

"""The one tool call an Artifact run makes, and the scripted model that makes it.

Implements "Artifact runs" in docs/architecture/artifacts-that-use-tools.md. The run goes
through tool dispatch as any agent run does, so the tool's role check, policy, and audit apply
unchanged. No language model takes part: the server fixes the call when it creates the run.
"""

import json
from collections.abc import AsyncIterator
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from models.agent_run import AgentRun

ARTIFACT_CALL_KEY = "artifact_call"


class ArtifactCall(BaseModel):
    """Saved in the run's metadata by the server. An Artifact's script never supplies it."""

    model_config = ConfigDict(extra="forbid")

    # Null for the check an agent's tool makes before the Artifact or widget is first saved.
    artifact_id: str | None
    version_id: str | None
    key: str
    tool_name: str
    args: dict[str, Any]
    tool_call_id: str
    kind: Literal["read", "action"] = "read"
    # Made by the app for one click on an action. A repeat finds this run and starts no other.
    request_id: str | None = None


def artifact_call_for_run(run: AgentRun) -> ArtifactCall:
    """Returns the call that an Artifact run was created to make."""
    return ArtifactCall.model_validate((run.metadata_json or {}).get(ARTIFACT_CALL_KEY))


def artifact_call_model(run: AgentRun) -> Model:
    """Returns a model that asks for the run's one call, then ends the run."""
    call = artifact_call_for_run(run)

    async def stream(
        messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        asked = any(
            isinstance(part, ToolCallPart) and part.tool_call_id == call.tool_call_id
            for message in messages
            if isinstance(message, ModelResponse)
            for part in message.parts
        )
        # Asked once only, so a call that is refused or fails ends the run.
        if asked:
            yield "Done."
            return
        yield {
            0: DeltaToolCall(
                name=call.tool_name,
                json_args=json.dumps(call.args),
                tool_call_id=call.tool_call_id,
            )
        }

    return FunctionModel(stream_function=stream, model_name="artifact-call")
