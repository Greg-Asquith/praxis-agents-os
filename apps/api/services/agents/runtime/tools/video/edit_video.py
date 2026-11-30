# apps/api/services/agents/runtime/tools/video/edit_video.py

"""Changes a workspace video by instruction with a catalogue video model and saves the result
as the File's next revision.

A clip generated or edited in Praxis chains from the provider's stored interaction, so
nothing is uploaded. Any other clip is uploaded, within the model's input length limit.
"""

import hashlib
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, Field
from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.exceptions import ToolFailed
from sqlalchemy import select

from core.settings import settings
from models.files import File, FileRevision
from models.media_generation import MediaGeneration
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.entity_references.domain import FileReference
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_SCOPE_INTERNAL,
    TOOL_EFFECT_WRITE,
    TOOL_POLICY_APPROVAL,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.agents.runtime.tools.files.utils import revision_source_ref
from services.agents.runtime.tools.media_inputs import record_media_read_audit
from services.agents.runtime.tools.registry import runtime_tool
from services.agents.runtime.tools.video.generation import (
    HOW_TO_CHECK,
    KEPT_AS_NEW_FILE,
    MAX_PROMPT_CHARS,
    TOOL_TIMEOUT_SECONDS,
    ClipRequest,
    clip_cost,
    kept_as_new_file,
    own_record,
    resolve_media_model,
    save_clip,
    saved_clip,
    start_generation,
    wait_for_clip,
)
from services.agents.runtime.tools.video.utils import probed_video, progress, workspace_video
from services.agents.runtime.untrusted import UntrustedContent, UntrustedNode
from services.files.domain import GenerationProvenance, VideoMetadata
from services.files.utils import file_revision_ref, revision_video_metadata
from services.media.catalogue import (
    PROCESSED_IN,
    MediaModel,
    MediaModelRoute,
    available_media_models,
    available_route,
    default_media_model,
)
from services.media.generation import (
    ChainExpiredError,
    VideoEditRequest,
    VideoGenerationError,
    video_backend,
)
from services.storage.factory import get_storage_provider

TASK = "edit_video"
TOOL_NAME = "edit_video"


def _model_labels() -> dict[str, str]:
    return {
        model.id: f"{model.label} · {PROCESSED_IN[model.processing]}"
        for model in available_media_models(TASK)
    }


_MODEL_LABELS = _model_labels()


async def _display_args(deps: RuntimeDeps, args: dict[str, Any]) -> dict[str, Any]:
    """Shows the model that will run when the agent leaves it out, and what each model would
    cost for this clip once the probe has measured it."""
    default = default_media_model(TASK)
    display = {
        "model": default.id if default is not None else None,
        **{key: value for key, value in args.items() if value is not None},
    }
    clip = await _measured_clip(deps, args.get("base_revision_id"))
    if clip is None:
        return display
    seconds, resolution = clip
    # The provider bills the clip it reads as input and keeps its length in the output.
    display["_estimates"] = {
        model.id: f"{route.clip_estimate(resolution, seconds, input_seconds=seconds):.2f}"
        for model in available_media_models(TASK)
        if (route := available_route(model, TASK))
    }
    display["_estimate_basis"] = f"{seconds:.1f} s at {'4K' if resolution == '4k' else resolution}"
    return display


async def _measured_clip(deps: RuntimeDeps, base_revision_id: object) -> tuple[Decimal, str] | None:
    """Returns the base revision's length and output resolution, once the probe has run."""
    try:
        revision_id = UUID(str(base_revision_id))
    except ValueError:
        return None
    revision = await deps.db.scalar(
        select(FileRevision).where(
            FileRevision.id == revision_id, FileRevision.workspace_id == deps.workspace.id
        )
    )
    metadata = revision_video_metadata(revision)
    if metadata is None:
        return None
    return Decimal(metadata.duration_ms) / 1000, _resolution(metadata)


def _resolution(metadata: VideoMetadata) -> str:
    """Returns the output resolution that keeps the clip's own: up to 720p, 1080p, or 4K."""
    short_side = min(metadata.width or 0, metadata.height or 0)
    return "720p" if short_side <= 720 else "1080p" if short_side <= 1080 else "4k"


class EditVideoOutput(BaseModel):
    """Model-visible metadata for one edited workspace video."""

    name: str
    file_id: str
    revision_id: str
    revision_number: int
    base_revision_id: str
    reference: FileReference
    media_type: str
    size_bytes: int
    model: str
    cost_usd: str | None
    model_notes: UntrustedNode | None
    # Set when the File changed during the edit, so the paid clip was saved as a new File.
    kept_as_new_file: str | None = None
    how_to_check: str


@runtime_tool(
    name=TOOL_NAME,
    provider="native",
    label="Edit Video",
    code_eligible=False,
    description=(
        'Change a workspace MP4 video by instruction, such as "make it dusk" or "remove the '
        "extra leg in the last shot\", and save the result as the File's next version. Pass the "
        "revision_id you last saw as base_revision_id; if the File changed since, nothing is "
        "saved. A clip made with generate_video or edit_video can be any length; any other clip "
        "must be 10 seconds or less, so cut a longer one with cut_video_clips first. Each call "
        "costs money, about the same as generating the clip. Name one change at a time and say "
        "what must stay the same. It takes one to several minutes. The UI plays the saved clip; "
        "don't link to it."
    ),
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_INTERNAL,
    supports_approval=True,
    supports_auto=True,
    default_policy=TOOL_POLICY_APPROVAL,
    takes_ctx=True,
    timeout=TOOL_TIMEOUT_SECONDS,
    output_model=EditVideoOutput,
    availability_check=lambda: bool(available_media_models(TASK)),
    approval_display_args=_display_args,
    presentation=ToolPresentation(
        icon="video",
        running_label="Editing a Video",
        completed_label="Edited {name}",
        failed_label="Couldn't Edit the Video",
        approval_title="Edit a Video",
        approval_prompt=(
            "The agent wants to change this video. The result is saved as a new version, and you "
            "can restore the previous one from Files."
        ),
        approve_label="Approve & Edit",
        arg_fields=(
            # The base revision belongs to this File, so approvals can't retarget the edit.
            ToolFieldPresentation(
                key="file_id", label="Video", format="entity", entity_kind="file"
            ),
            ToolFieldPresentation(
                key="instruction",
                label="Instruction",
                format="multiline",
                editable=True,
                placeholder="Describe the change to make",
            ),
            ToolFieldPresentation(
                key="model",
                label="Video Model",
                editable=True,
                options=tuple(_MODEL_LABELS),
                option_labels=_MODEL_LABELS,
            ),
        ),
    ),
)
async def edit_video(
    ctx: RunContext[RuntimeDeps],
    file_id: FileReference,
    instruction: Annotated[
        str,
        Field(description="The one change to make, and what must stay the same."),
    ],
    base_revision_id: Annotated[
        UUID, Field(description="The video's revision_id from the result you last saw.")
    ],
    model: Annotated[
        Annotated[str, Field(json_schema_extra={"enum": list(_MODEL_LABELS)})] | None,
        Field(description="Optional video model. Omit it unless the person named one."),
    ] = None,
) -> dict[str, object]:
    """Edits one clip, or returns the revision this call already paid for."""
    instruction = instruction.strip()
    if not instruction:
        raise ModelRetry("edit_video requires a non-empty instruction.")
    if len(instruction) > MAX_PROMPT_CHARS:
        raise ModelRetry(f"instruction must be at most {MAX_PROMPT_CHARS:,} characters.")
    entry, route = resolve_media_model(model, TASK)
    file, revision = await workspace_video(ctx, file_id, tool_name=TOOL_NAME)

    record = await own_record(ctx, TOOL_NAME)
    if record is not None and record.status == "saved":
        saved, revision = await saved_clip(ctx.deps, record)
        return {
            **_output(saved, revision, record, base_revision_id),
            "cost_usd": None,
            "model_notes": None,
        }
    if record is not None and record.status == "failed":
        raise ToolFailed(record.error or "The video couldn't be edited.")
    if record is None:
        if revision.id != base_revision_id:
            raise ModelRetry(_stale(revision.id))
        if file.content_type != "video/mp4":
            raise ModelRetry(
                "edit_video changes MP4 videos. Make an MP4 copy with cut_video_clips, then edit "
                "that."
            )
        record = await _start(ctx, entry, route, file, revision, instruction)

    await progress(ctx)("Editing Video")
    video = await wait_for_clip(ctx, record)
    await progress(ctx)("Saving Video")
    saved, revision = await save_clip(ctx.deps, record, video)
    notes = video.thought_summary
    return {
        **_output(saved, revision, record, base_revision_id),
        "cost_usd": clip_cost(record, video),
        "model_notes": UntrustedContent(
            source_kind="video_generation_notes",
            source_ref=revision_source_ref(saved, revision),
            content=notes,
        )
        if notes
        else None,
    }


async def _start(
    ctx: RunContext[RuntimeDeps],
    entry: MediaModel,
    route: MediaModelRoute,
    file: File,
    revision: FileRevision,
    instruction: str,
) -> MediaGeneration:
    """Chains from the clip's stored interaction, or uploads the clip when there is none."""
    provider_model = route.provider_model(TASK)
    metadata = revision_video_metadata(revision)
    resolution = _resolution(metadata) if metadata else None
    seconds = Decimal(metadata.duration_ms) / 1000 if metadata else None
    request = ClipRequest(
        prompt_digest=f"sha256:{hashlib.sha256(instruction.encode()).hexdigest()}",
        file_id=file.id,
        source_revision_id=revision.id,
        estimated_cost_usd=f"{route.clip_estimate(resolution, seconds, input_seconds=seconds):.2f}"
        if resolution and seconds
        else None,
    )
    chain_id = _chain_id(revision, route)
    # An upload is checked before the paid record, so a long clip costs nothing.
    upload = None if chain_id else await _upload(ctx, file, revision, entry)

    async def send() -> str:
        backend = video_backend(route.route)
        if chain_id is not None:
            try:
                return await backend.start_edit(
                    VideoEditRequest(
                        provider_model, instruction, previous_id=chain_id, resolution=resolution
                    )
                )
            except ChainExpiredError:
                # Google no longer holds the clip, and nothing was billed, so upload it instead.
                try:
                    content = await _upload(ctx, file, revision, entry)
                except (ModelRetry, ToolFailed) as exc:
                    # Settles the record as failed rather than leaving it at requested.
                    raise VideoGenerationError(str(exc)) from exc
                return await backend.start_edit(
                    VideoEditRequest(
                        provider_model, instruction, video=content, resolution=resolution
                    )
                )
        return await backend.start_edit(
            VideoEditRequest(provider_model, instruction, video=upload, resolution=resolution)
        )

    return await start_generation(
        ctx, task=TASK, entry=entry, route=route, request=request, send=send
    )


def _chain_id(revision: FileRevision, route: MediaModelRoute) -> str | None:
    """Returns the provider's ID for the call that made this exact revision, on this route."""
    if revision.generation is None:
        return None
    provenance = GenerationProvenance.model_validate(revision.generation)
    return provenance.external_id if provenance.route == route.route else None


async def _upload(
    ctx: RunContext[RuntimeDeps], file: File, revision: FileRevision, entry: MediaModel
) -> bytes:
    """Reads the clip to upload, refusing one longer than the model takes."""
    metadata = probed_video(revision)
    limit = entry.limits.max_input_seconds
    if limit is not None and metadata.duration_ms > limit * 1000:
        raise ModelRetry(
            f"{entry.label} edits uploaded clips of up to {limit} seconds, and this one is "
            f"{metadata.duration_ms / 1000:.1f}. Cut the shot to {limit} seconds or less with "
            "cut_video_clips, then edit the new clip."
        )
    if revision.size_bytes > settings.MAX_FILE_SIZE_VIDEO:
        raise ModelRetry(
            "This clip is too large to upload for editing. Cut a shorter or lower resolution "
            "clip with cut_video_clips, then edit that."
        )
    await record_media_read_audit(
        ctx,
        file.id,
        revision.id,
        operation="video_edit",
        tool_name=TOOL_NAME,
        details={"media_model": entry.id},
    )
    return await get_storage_provider().get_object(file_revision_ref(revision))


def _output(
    file: File, revision: FileRevision, record: MediaGeneration, base_revision_id: UUID
) -> dict[str, object]:
    return {
        "name": file.name,
        "file_id": str(file.id),
        "revision_id": str(revision.id),
        "revision_number": revision.revision_number,
        "base_revision_id": str(base_revision_id),
        "reference": FileReference(
            entity_id=file.id,
            label=file.name,
            description=f"Edited video · version {revision.revision_number}",
        ),
        "media_type": revision.content_type,
        "size_bytes": revision.size_bytes,
        "model": record.media_model,
        "kept_as_new_file": KEPT_AS_NEW_FILE if kept_as_new_file(record) else None,
        "how_to_check": HOW_TO_CHECK,
    }


def _stale(current_revision_id: UUID) -> str:
    return (
        "The video changed after you last saw it, so nothing was sent or saved. Its current "
        f"revision is {current_revision_id}. Check it, then redo the edit with that "
        "base_revision_id."
    )
