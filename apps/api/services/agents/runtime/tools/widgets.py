# apps/api/services/agents/runtime/tools/widgets.py

"""Home widget runtime tools."""

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import ModelRetry, RunContext

from core.exceptions.general import AppValidationError, NotFoundError
from models.artifacts import Artifact, ArtifactRevision
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.entity_references.domain import ArtifactReference
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_SCOPE_INTERNAL,
    TOOL_EFFECT_WRITE,
    TOOL_EGRESS_NONE,
    TOOL_POLICY_AUTO,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.agents.runtime.tools.registry import runtime_tool
from services.agents.runtime.tools.widget_sources import (
    CHECK_TIMEOUT_SECONDS,
    WidgetSourceInput,
    authorize_widget_sources,
    read_widget_sources,
)
from services.agents.runtime.untrusted import UntrustedNode
from services.artifacts import create_artifact
from services.artifacts.schemas import WidgetDataToolResult, WidgetToolResult
from services.artifacts.widgets.describe_widget import describe_live_settings, describe_widget
from services.artifacts.widgets.schemas import (
    MAX_WIDGET_PROMPTS,
    MAX_WIDGET_SLOTS,
    MAX_WIDGET_SOURCES,
    WIDGET_KEY_PATTERN,
    WIDGET_PROMPT_MAX_LENGTH,
    ArtifactSettings,
    WidgetPrompt,
    WidgetSettings,
    WidgetSize,
    WidgetSlot,
)
from services.artifacts.widgets.set_widget_data import (
    MAX_SLOT_DATA_BYTES,
    set_widget_data as set_widget_data_service,
)
from services.artifacts.widgets.update_widget import update_widget as update_widget_service
from services.artifacts.widgets.validate_widget_content import (
    WIDGET_TITLE_MAX_LENGTH,
    validate_widget_content,
)

_LOAD_GUIDE = "First call load_capability with internal-home-widgets."
_TITLE_DESCRIPTION = (
    f"Shown above the widget by the app. 1 to {WIDGET_TITLE_MAX_LENGTH} characters."
)
_CONTENT_DESCRIPTION = (
    "An HTML fragment: markup, at most one <style>, and one <script>. No <html>, <head>, or "
    "<body>, and nothing loaded from outside."
)
_SIZE_DESCRIPTION = (
    "small: one value and its context. wide: a value with a trend, or a short row of values. "
    "large: a value with a chart and a list, or a table. Pick the smallest size the content fills."
)
_SLOTS_DESCRIPTION = (
    "Named places for data you save later with set_widget_data, such as from a schedule. The "
    "widget reads one with app.onData(key, render)."
)
_SOURCES_DESCRIPTION = (
    "Reads of connected accounts that keep the widget's figures current by themselves. Each is one "
    "of your read tools with fixed arguments. Every choice is read once before the widget is saved, "
    "and samples in the result shows the data's shape. The widget reads one with "
    "app.onData(key, render)."
)
_PROMPTS_DESCRIPTION = (
    "Messages for buttons marked data-ask with the prompt's key. A click opens a new conversation "
    "with you and the text typed in. The person decides whether to send it."
)
_REPLACES_DESCRIPTION = " The list replaces the current one, and [] removes them all."
_SIZE_FIELD = ToolFieldPresentation(
    key="size", label="Size", editable=True, options=("small", "wide", "large")
)


class WidgetPromptInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(pattern=WIDGET_KEY_PATTERN)
    text: str = Field(min_length=1, max_length=WIDGET_PROMPT_MAX_LENGTH)


def _result(
    artifact: Artifact,
    revision: ArtifactRevision,
    *,
    samples: dict[str, UntrustedNode] | None = None,
) -> WidgetToolResult:
    widget = describe_widget(WidgetSettings.model_validate(revision.live_settings))
    return WidgetToolResult(
        artifact_id=str(artifact.id),
        version_id=str(revision.id),
        title=artifact.title,
        size=widget.size,
        slots=widget.slots,
        sources=widget.sources,
        prompts=widget.prompts,
        samples=samples or {},
        reference=ArtifactReference(
            entity_id=artifact.id,
            label=artifact.title,
            description="Home widget",
            scope_label="Workspace",
        ),
    )


def declared_prompts(
    ctx: RunContext[RuntimeDeps], prompts: list[WidgetPromptInput]
) -> list[WidgetPrompt]:
    """A button opens a conversation with the agent that wrote it."""
    return [
        WidgetPrompt(key=prompt.key, text=prompt.text, agent_id=ctx.deps.agent.id)
        for prompt in prompts
    ]


@runtime_tool(
    name="create_widget",
    provider="core",
    label="Create widget",
    code_eligible=False,
    description=(
        "Create a Home widget: a small view the person keeps on their Home page, such as a "
        "countdown, a status, a short list, or a few figures. The result card has Add To Home; "
        "the person adds it themselves. To change an existing widget, use update_widget instead. "
        "For a full page or report, use create_artifact. " + _LOAD_GUIDE
    ),
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_INTERNAL,
    egress=TOOL_EGRESS_NONE,
    default_policy=TOOL_POLICY_AUTO,
    supports_auto=True,
    takes_ctx=True,
    timeout=CHECK_TIMEOUT_SECONDS + 30,
    output_model=WidgetToolResult,
    configurable=False,
    auto_mount=True,
    presentation=ToolPresentation(
        icon="layout-grid",
        running_label="Building widget",
        completed_label="Widget built",
        failed_label="Couldn't build the widget",
        approval_title="Create widget?",
        approval_prompt="Review this widget before it is saved.",
        approve_label="Create Widget",
        arg_fields=(
            ToolFieldPresentation(key="title", label="Title", editable=True),
            _SIZE_FIELD,
            ToolFieldPresentation(
                key="content", label="Content", format="multiline", editable=True
            ),
        ),
    ),
)
async def create_widget(
    ctx: RunContext[RuntimeDeps],
    title: Annotated[str, Field(description=_TITLE_DESCRIPTION)],
    size: Annotated[WidgetSize, Field(description=_SIZE_DESCRIPTION)],
    content: Annotated[str, Field(description=_CONTENT_DESCRIPTION)],
    slots: Annotated[
        list[WidgetSlot] | None,
        Field(description=_SLOTS_DESCRIPTION, max_length=MAX_WIDGET_SLOTS),
    ] = None,
    sources: Annotated[
        list[WidgetSourceInput] | None,
        Field(description=_SOURCES_DESCRIPTION, max_length=MAX_WIDGET_SOURCES),
    ] = None,
    prompts: Annotated[
        list[WidgetPromptInput] | None,
        Field(description=_PROMPTS_DESCRIPTION, max_length=MAX_WIDGET_PROMPTS),
    ] = None,
) -> dict[str, object]:
    try:
        allowed = await authorize_widget_sources(ctx, sources or [], artifact_id=None)
        widget = WidgetSettings(
            size=size,
            slots=slots or [],
            sources=[source for source, _read in allowed],
            prompts=declared_prompts(ctx, prompts or []),
        )
        # Before the reads, so a mistake in the markup doesn't spend them.
        validate_widget_content(title=title, content=content, widget=widget)
        samples = await read_widget_sources(allowed)
        artifact, revision = await create_artifact(
            ctx.deps.db,
            workspace=ctx.deps.workspace,
            title=title,
            artifact_type="widget",
            content=content,
            agent=ctx.deps.agent,
            conversation=ctx.deps.conversation,
            run=ctx.deps.run,
            widget=widget,
        )
    except AppValidationError as exc:
        raise ModelRetry(exc.message) from exc
    return _result(artifact, revision, samples=samples).model_dump(mode="json")


@runtime_tool(
    name="update_widget",
    provider="core",
    label="Update widget",
    code_eligible=False,
    description=(
        "Save a new version of an existing Home widget. Give only what changes: content, title, "
        "size, slots, sources, or prompts. To change only the data in a slot, use set_widget_data. "
        "Everyone who has it on Home sees the new version the next time Home loads. "
        "Find a widget with list_artifacts, and read it with read_artifact before you change its "
        "content. " + _LOAD_GUIDE
    ),
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_INTERNAL,
    egress=TOOL_EGRESS_NONE,
    default_policy=TOOL_POLICY_AUTO,
    supports_auto=True,
    takes_ctx=True,
    timeout=CHECK_TIMEOUT_SECONDS + 30,
    output_model=WidgetToolResult,
    configurable=False,
    auto_mount=True,
    presentation=ToolPresentation(
        icon="layout-grid",
        running_label="Updating widget",
        completed_label="Widget updated",
        failed_label="Couldn't update the widget",
        approval_title="Update widget?",
        approval_prompt="Review this widget version before it is saved.",
        approve_label="Update Widget",
        arg_fields=(
            ToolFieldPresentation(
                key="artifact_id", label="Widget", format="entity", entity_kind="artifact"
            ),
            ToolFieldPresentation(key="title", label="Title", editable=True, secondary=True),
            _SIZE_FIELD,
            ToolFieldPresentation(
                key="content",
                label="Content",
                format="multiline",
                editable=True,
                secondary=True,
            ),
        ),
    ),
)
async def update_widget(
    ctx: RunContext[RuntimeDeps],
    artifact_id: Annotated[
        ArtifactReference,
        Field(description="The widget's reference from create_widget or list_artifacts."),
    ],
    title: Annotated[str | None, Field(description=_TITLE_DESCRIPTION)] = None,
    size: Annotated[
        WidgetSize | None,
        Field(
            description=_SIZE_DESCRIPTION
            + " People who have it on Home keep the size they chose there."
        ),
    ] = None,
    content: Annotated[str | None, Field(description=_CONTENT_DESCRIPTION)] = None,
    slots: Annotated[
        list[WidgetSlot] | None,
        Field(description=_SLOTS_DESCRIPTION + _REPLACES_DESCRIPTION, max_length=MAX_WIDGET_SLOTS),
    ] = None,
    sources: Annotated[
        list[WidgetSourceInput] | None,
        Field(
            description=_SOURCES_DESCRIPTION + _REPLACES_DESCRIPTION,
            max_length=MAX_WIDGET_SOURCES,
        ),
    ] = None,
    prompts: Annotated[
        list[WidgetPromptInput] | None,
        Field(
            description=_PROMPTS_DESCRIPTION + _REPLACES_DESCRIPTION,
            max_length=MAX_WIDGET_PROMPTS,
        ),
    ] = None,
) -> dict[str, object]:
    try:
        allowed = await authorize_widget_sources(
            ctx, sources or [], artifact_id=artifact_id.entity_id
        )
        samples = await read_widget_sources(allowed)
        artifact, revision = await update_widget_service(
            ctx.deps.db,
            workspace=ctx.deps.workspace,
            artifact_id=artifact_id.entity_id,
            title=title,
            size=size,
            content=content,
            slots=slots,
            sources=[source for source, _read in allowed] if sources is not None else None,
            prompts=declared_prompts(ctx, prompts) if prompts is not None else None,
            agent=ctx.deps.agent,
            conversation=ctx.deps.conversation,
            run=ctx.deps.run,
        )
    except NotFoundError as exc:
        raise ModelRetry("Unknown widget id") from exc
    except AppValidationError as exc:
        raise ModelRetry(exc.message) from exc
    return _result(artifact, revision, samples=samples).model_dump(mode="json")


@runtime_tool(
    name="set_widget_data",
    provider="core",
    label="Update widget data",
    code_eligible=True,
    description=(
        "Save new data to one slot of a Home widget, or of an html artifact that declares slots. "
        "Everyone who opens it sees the data the next time it loads, and it keeps its version. "
        "Use this to keep one current, such as from a schedule. Everyone in the workspace can "
        "read what you save. Find it with list_artifacts, and its slots and the shape its script "
        "expects with read_artifact."
    ),
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_INTERNAL,
    egress=TOOL_EGRESS_NONE,
    default_policy=TOOL_POLICY_AUTO,
    supports_auto=True,
    takes_ctx=True,
    timeout=30,
    output_model=WidgetDataToolResult,
    configurable=False,
    auto_mount=True,
    presentation=ToolPresentation(
        icon="layout-grid",
        running_label="Updating widget data",
        completed_label="Widget data updated",
        failed_label="Couldn't update the widget's data",
        approval_title="Update widget data?",
        approval_prompt="Review this data before the widget shows it.",
        approve_label="Update Data",
        arg_fields=(
            ToolFieldPresentation(
                key="artifact_id", label="Widget", format="entity", entity_kind="artifact"
            ),
            ToolFieldPresentation(key="key", label="Slot", secondary=True),
            ToolFieldPresentation(key="data", label="Data", format="structured", secondary=True),
        ),
    ),
)
async def set_widget_data(
    ctx: RunContext[RuntimeDeps],
    artifact_id: Annotated[
        ArtifactReference,
        Field(description="The reference of the widget or artifact, from list_artifacts."),
    ],
    key: Annotated[str, Field(description="The slot's key.")],
    data: Annotated[
        dict[str, Any] | list[Any],
        Field(
            description="Replaces everything in the slot. A JSON object or list, up to "
            f"{MAX_SLOT_DATA_BYTES // 1024} KB."
        ),
    ],
) -> dict[str, object]:
    try:
        artifact, revision, saved_at = await set_widget_data_service(
            ctx.deps.db,
            workspace=ctx.deps.workspace,
            artifact_id=artifact_id.entity_id,
            key=key,
            data=data,
            agent=ctx.deps.agent,
            run=ctx.deps.run,
        )
    except NotFoundError as exc:
        raise ModelRetry("Unknown widget id") from exc
    except AppValidationError as exc:
        raise ModelRetry(exc.message) from exc
    if artifact.artifact_type == "widget":
        saved = dict(_result(artifact, revision))
    else:
        settings = ArtifactSettings.model_validate(revision.live_settings)
        saved = {
            "artifact_id": str(artifact.id),
            "version_id": str(revision.id),
            "title": artifact.title,
            **dict(describe_live_settings(settings)),
            "reference": ArtifactReference(
                entity_id=artifact.id,
                label=artifact.title,
                description="Html artifact",
                scope_label="Workspace",
            ),
        }
    return WidgetDataToolResult(**saved, key=key, saved_at=saved_at).model_dump(mode="json")
