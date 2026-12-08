# apps/api/services/agents/runtime/tools/brand_kits.py

"""Brand Kit tools: read a confirmed kit, and choose the conversation's kit."""

from typing import Annotated, Any
from uuid import UUID

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import TOOL_EFFECT_WRITE, ToolPresentation
from services.agents.runtime.tools.registry import runtime_tool
from services.brand_kits.domain import AgentBrandKit, BrandKitChoice
from services.brand_kits.load_agent_brand_kit import load_agent_brand_kit
from services.brand_kits.resolve_run_brand import resolve_run_brand
from services.brand_kits.utils import list_brand_kit_choices


@runtime_tool(
    name="get_brand_kit",
    provider="core",
    label="Read Brand Kit",
    description=(
        "Read a confirmed Brand Kit in full: colours, fonts, logo Files, voice, rules, and "
        "imagery style. Omit kit_id for this conversation's kit. Also lists every kit the "
        "workspace can use, so call it to find another brand's kit_id."
    ),
    takes_ctx=True,
    timeout=30,
    configurable=False,
    auto_mount=True,
    presentation=ToolPresentation(
        icon="palette",
        running_label="Reading the Brand Kit",
        completed_label="Read the Brand Kit",
        failed_label="Couldn't Read the Brand Kit",
    ),
)
async def get_brand_kit(
    ctx: RunContext[RuntimeDeps],
    kit_id: Annotated[
        UUID | None, Field(description="A kit from the list. Omit for this conversation's kit.")
    ] = None,
) -> dict[str, object]:
    deps = ctx.deps
    if kit_id is None:
        brand = await resolve_run_brand(
            deps.db, run=deps.run, workspace=deps.workspace, user_id=deps.user.id
        )
        kit, choices = brand.kit, brand.choices
    else:
        choices = await list_brand_kit_choices(deps.db, workspace_id=deps.workspace.id)
        kit = await _load(deps, choices, kit_id)
    return {
        "kit": _kit_result(kit) if kit is not None else None,
        "kits": [_choice_result(choice) for choice in choices],
    }


@runtime_tool(
    name="use_brand_kit",
    provider="core",
    label="Use Brand Kit",
    description=(
        "Choose the Brand Kit this conversation uses from now on, after the person says which "
        "brand. Pass kit_id null when they want no brand. Returns the kit in full."
    ),
    effect=TOOL_EFFECT_WRITE,
    supports_approval=False,
    takes_ctx=True,
    timeout=30,
    configurable=False,
    auto_mount=True,
    presentation=ToolPresentation(
        icon="palette",
        running_label="Choosing the Brand",
        completed_label="Chose the Brand",
        failed_label="Couldn't Choose the Brand",
    ),
)
async def use_brand_kit(
    ctx: RunContext[RuntimeDeps],
    kit_id: Annotated[
        UUID | None, Field(description="The kit the person chose, or null for no brand.")
    ],
) -> dict[str, object]:
    deps = ctx.deps
    choices = await list_brand_kit_choices(deps.db, workspace_id=deps.workspace.id)
    kit = await _load(deps, choices, kit_id) if kit_id is not None else None
    deps.conversation.brand_kit_id = kit_id
    deps.conversation.no_brand = kit_id is None
    await deps.db.flush([deps.conversation])
    return {"kit": _kit_result(kit) if kit is not None else None}


async def _load(
    deps: RuntimeDeps, choices: tuple[BrandKitChoice, ...], kit_id: UUID
) -> AgentBrandKit:
    choice = next((item for item in choices if item.id == kit_id), None)
    kit = (
        await load_agent_brand_kit(
            deps.db, workspace=deps.workspace, choice=choice, user_id=deps.user.id
        )
        if choice is not None
        else None
    )
    if kit is None:
        names = ", ".join(f"{item.name} ({item.id})" for item in choices) or "none"
        raise ModelRetry(f"No confirmed Brand Kit has that ID. Kits you can use: {names}.")
    return kit


def _kit_result(kit: AgentBrandKit) -> dict[str, Any]:
    return {
        "id": str(kit.id),
        "name": kit.name,
        "is_master": kit.is_master,
        "colours": [colour.model_dump(exclude={"estimated"}) for colour in kit.colours],
        "fonts": [font.model_dump() for font in kit.fonts],
        "logos": [
            {
                "file_id": str(logo.file_id),
                "name": logo.name,
                "variant": logo.variant,
                "shape": logo.shape,
            }
            for logo in kit.logos
        ],
        "voice": kit.voice.model_dump(),
        "rules": kit.rules.model_dump(),
        "imagery": kit.imagery,
    }


def _choice_result(choice: BrandKitChoice) -> dict[str, object]:
    return {"id": str(choice.id), "name": choice.name, "is_master": choice.is_master}
