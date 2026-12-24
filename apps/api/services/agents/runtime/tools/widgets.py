# apps/api/services/agents/runtime/tools/widgets.py

"""Home widget runtime tools."""

from typing import Annotated

from pydantic import Field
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
from services.artifacts import create_artifact
from services.artifacts.schemas import WidgetToolResult
from services.artifacts.widgets.schemas import WidgetSettings, WidgetSize
from services.artifacts.widgets.update_widget import update_widget as update_widget_service
from services.artifacts.widgets.validate_widget_content import WIDGET_TITLE_MAX_LENGTH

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
_SIZE_FIELD = ToolFieldPresentation(
    key="size", label="Size", editable=True, options=("small", "wide", "large")
)


def _result(artifact: Artifact, revision: ArtifactRevision) -> dict[str, object]:
    return WidgetToolResult(
        artifact_id=str(artifact.id),
        version_id=str(revision.id),
        title=artifact.title,
        size=WidgetSettings.model_validate(revision.live_settings).size,
        reference=ArtifactReference(
            entity_id=artifact.id,
            label=artifact.title,
            description="Home widget",
            scope_label="Workspace",
        ),
    ).model_dump(mode="json")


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
    timeout=30,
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
) -> dict[str, object]:
    try:
        artifact, revision = await create_artifact(
            ctx.deps.db,
            workspace=ctx.deps.workspace,
            title=title,
            artifact_type="widget",
            content=content,
            agent=ctx.deps.agent,
            conversation=ctx.deps.conversation,
            run=ctx.deps.run,
            widget=WidgetSettings(size=size),
        )
    except AppValidationError as exc:
        raise ModelRetry(exc.message) from exc
    return _result(artifact, revision)


@runtime_tool(
    name="update_widget",
    provider="core",
    label="Update widget",
    code_eligible=False,
    description=(
        "Save a new version of an existing Home widget. Give only what changes: content, title, "
        "or size. Everyone who has it on Home sees the new version the next time Home loads. "
        "Find a widget with list_artifacts, and read it with read_artifact before you change its "
        "content. " + _LOAD_GUIDE
    ),
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_INTERNAL,
    egress=TOOL_EGRESS_NONE,
    default_policy=TOOL_POLICY_AUTO,
    supports_auto=True,
    takes_ctx=True,
    timeout=30,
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
) -> dict[str, object]:
    try:
        artifact, revision = await update_widget_service(
            ctx.deps.db,
            workspace=ctx.deps.workspace,
            artifact_id=artifact_id.entity_id,
            title=title,
            size=size,
            content=content,
            agent=ctx.deps.agent,
            conversation=ctx.deps.conversation,
            run=ctx.deps.run,
        )
    except NotFoundError as exc:
        raise ModelRetry("Unknown widget id") from exc
    except AppValidationError as exc:
        raise ModelRetry(exc.message) from exc
    return _result(artifact, revision)
