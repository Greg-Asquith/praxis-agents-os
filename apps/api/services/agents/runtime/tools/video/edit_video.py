# apps/api/services/agents/runtime/tools/video/edit_video.py

"""Changes a workspace video by instruction with a catalogue video model and saves the result
as the File's next revision.

A clip generated or edited in Praxis through Google chains from Google's stored
interaction, so nothing is uploaded. Any other clip is uploaded, within the model's input
limits. Models that take guide images, such as Aleph 2.0, follow workspace images of how
the clip looks at given moments.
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
    REFERENCE_IMAGE_TYPES,
    TOOL_TIMEOUT_SECONDS,
    ClipRequest,
    clip_cost,
    kept_as_new_file,
    own_record,
    read_references,
    resolve_media_model,
    save_clip,
    saved_clip,
    start_generation,
    wait_for_clip,
)
from services.agents.runtime.tools.video.utils import (
    probed_video,
    progress,
    workspace_image,
    workspace_video,
)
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
    VideoGuide,
    video_backend,
)
from services.media.meta_video import meta_safety_identifier
from services.storage.factory import get_storage_provider

TASK = "edit_video"
TOOL_NAME = "edit_video"
# Routes that keep a clip on the provider so a later edit can chain from its ID.
_CHAINING_ROUTES = frozenset({"google", "meta"})


def _model_labels() -> dict[str, str]:
    return {
        model.id: f"{model.label} · {PROCESSED_IN[model.processing]}"
        for model in available_media_models(TASK)
    }


_MODEL_LABELS = _model_labels()


def _model_summary(model: MediaModel) -> str:
    route = available_route(model, TASK)
    low, high = route.edit_price_range() if route else (None, None)
    price = (
        "unpriced"
        if low is None
        else f"${low:.2f} to ${high:.2f} a second"
        if high != low
        else f"${low:.2f} a second"
    )
    limits = model.limits
    clips = (
        f"uploaded clips of {limits.min_input_seconds or 1} to {limits.max_input_seconds} seconds"
        if limits.max_input_seconds
        else "uploaded clips of any length"
    )
    guides = f", up to {limits.max_guide_images} guide images" if limits.max_guide_images else ""
    return f"{model.id} ({model.strengths}, {price}, {clips}{guides})"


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
    # The edit keeps the clip's length, and most providers bill the clip read as input too.
    display["_estimates"] = {
        model.id: f"{route.edit_estimate(resolution, seconds):.2f}"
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


def _aspect_ratio(metadata: VideoMetadata) -> str:
    """Returns the clip's shape among standard video ratios."""
    width = metadata.width or 0
    height = metadata.height or 0
    if not width or not height:
        return "16:9"
    ratio = width / height
    known = {
        "16:9": 16 / 9,
        "9:16": 9 / 16,
        "4:3": 4 / 3,
        "3:4": 3 / 4,
        "1:1": 1.0,
        "21:9": 21 / 9,
    }
    return min(known, key=lambda key: abs(known[key] - ratio))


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
        "saved. Each model takes uploaded clips up to its own length, listed with the models; "
        "cut a longer one with cut_video_clips first. A clip Omni made can be edited by Omni at "
        "any length. Each call costs money by the second of the clip. Name one change at a time "
        "and say what must stay the same. For a product swap or a precise look, pass an image of "
        "an edited frame as image_file_ids, such as one made with generate_image_from_video and "
        "edit_image. It takes one to several minutes. The UI plays the saved clip; don't link "
        "to it. For prompting craft, call load_capability with internal-video-generation-prompting."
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
                key="image_file_ids",
                label="Guide Images",
                format="entity_list",
                secondary=True,
                entity_kind="file",
            ),
            ToolFieldPresentation(
                key="image_seconds", label="Guide Image Times", format="list", secondary=True
            ),
            ToolFieldPresentation(
                key="model",
                label="Video Model",
                # With no model to offer, the tool is hidden and the field has no choices.
                editable=bool(_MODEL_LABELS),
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
    image_file_ids: Annotated[
        list[FileReference] | None,
        Field(
            max_length=5,
            description=(
                "Optional workspace PNG, JPEG, or WebP images of how frames of the edited clip "
                "should look, such as a frame with the new product in place. Only models that "
                "list guide images take them."
            ),
        ),
    ] = None,
    image_seconds: Annotated[
        list[Annotated[float, Field(ge=0)]] | None,
        Field(
            max_length=5,
            description=(
                "When each guide image applies, in seconds from the clip's start, one per image "
                "in order. Omit it for one image that applies from the start."
            ),
        ),
    ] = None,
    model: Annotated[
        Annotated[str, Field(json_schema_extra={"enum": list(_MODEL_LABELS)})] | None,
        Field(
            description="Optional video model. Omit it unless the person named one. Available: "
            + ("; ".join(_model_summary(m) for m in available_media_models(TASK)) or "none")
        ),
    ] = None,
) -> dict[str, object]:
    """Edits one clip, or returns the revision this call already paid for."""
    instruction = instruction.strip()
    if not instruction:
        raise ModelRetry("edit_video requires a non-empty instruction.")
    if len(instruction) > MAX_PROMPT_CHARS:
        raise ModelRetry(f"instruction must be at most {MAX_PROMPT_CHARS:,} characters.")
    entry, route = resolve_media_model(model, TASK)
    prompt_limit = entry.limits.max_prompt_chars
    if prompt_limit is not None and len(instruction) > prompt_limit:
        raise ModelRetry(
            f"{entry.label} takes instructions of up to {prompt_limit:,} characters, and this one "
            f"is {len(instruction):,}. Shorten it, or choose another model."
        )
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
        guides = await _guide_images(ctx, entry, revision, image_file_ids or [], image_seconds)
        record = await _start(ctx, entry, route, file, revision, instruction, guides)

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
    guides: list[tuple[File, FileRevision, float]],
) -> MediaGeneration:
    """Chains from the clip's stored interaction, or uploads the clip when there is none."""
    provider_model = route.provider_model(TASK)
    metadata = revision_video_metadata(revision)
    resolution = _resolution(metadata) if metadata else None
    aspect_ratio = _aspect_ratio(metadata) if metadata else None
    seconds = Decimal(metadata.duration_ms) / 1000 if metadata else None
    duration_seconds = (
        max(
            min(entry.limits.durations_seconds, default=4),
            min(max(entry.limits.durations_seconds, default=30), round(float(seconds))),
        )
        if seconds is not None
        else None
    )
    safety_id = meta_safety_identifier(ctx.deps.user.id) if route.route == "meta" else None
    request = ClipRequest(
        prompt_digest=f"sha256:{hashlib.sha256(instruction.encode()).hexdigest()}",
        file_id=file.id,
        source_revision_id=revision.id,
        reference_revision_ids=tuple(item.id for _, item, _ in guides) or None,
        estimated_cost_usd=f"{route.edit_estimate(resolution, seconds):.2f}"
        if resolution and seconds
        else None,
        input_video_seconds=str(seconds) if seconds is not None else None,
    )
    chain_id = _chain_id(revision, route)
    # An upload and its guides are checked before the paid record, so a bad clip costs nothing.
    upload = None if chain_id else await _upload(ctx, file, revision, entry)
    images = await read_references(
        ctx,
        entry,
        [(item, item_revision) for item, item_revision, _ in guides],
        tool_name=TOOL_NAME,
        operation="video_edit_guide",
    )
    video_guides = tuple(
        VideoGuide(image, seconds) for image, (_, _, seconds) in zip(images, guides, strict=True)
    )

    async def send() -> str:
        backend = video_backend(route.route)
        if chain_id is not None:
            try:
                return await backend.start_edit(
                    VideoEditRequest(
                        provider_model,
                        instruction,
                        previous_id=chain_id,
                        resolution=resolution,
                        aspect_ratio=aspect_ratio,
                        duration_seconds=duration_seconds,
                        safety_identifier=safety_id,
                    )
                )
            except ChainExpiredError:
                # The provider no longer holds the clip, and nothing was billed, so upload it instead.
                try:
                    content = await _upload(ctx, file, revision, entry)
                except (ModelRetry, ToolFailed) as exc:
                    # Settles the record as failed rather than leaving it at requested.
                    raise VideoGenerationError(str(exc)) from exc
                return await backend.start_edit(
                    VideoEditRequest(
                        provider_model,
                        instruction,
                        video=content,
                        resolution=resolution,
                        aspect_ratio=aspect_ratio,
                        duration_seconds=duration_seconds,
                        safety_identifier=safety_id,
                    )
                )
        return await backend.start_edit(
            VideoEditRequest(
                provider_model,
                instruction,
                video=upload,
                resolution=resolution,
                aspect_ratio=aspect_ratio,
                duration_seconds=duration_seconds,
                guides=video_guides,
                safety_identifier=safety_id,
            )
        )

    return await start_generation(
        ctx, task=TASK, entry=entry, route=route, request=request, send=send
    )


def _chain_id(revision: FileRevision, route: MediaModelRoute) -> str | None:
    """Returns the provider's ID for the call that made this exact revision, on this route."""
    if revision.generation is None or route.route not in _CHAINING_ROUTES:
        return None
    provenance = GenerationProvenance.model_validate(revision.generation)
    return provenance.external_id if provenance.route == route.route else None


async def _upload(
    ctx: RunContext[RuntimeDeps], file: File, revision: FileRevision, entry: MediaModel
) -> bytes:
    """Reads the clip to upload, refusing one the model doesn't take."""
    metadata = probed_video(revision)
    limits = entry.limits
    seconds = metadata.duration_ms / 1000
    if limits.max_input_seconds is not None and seconds > limits.max_input_seconds:
        raise ModelRetry(
            f"{entry.label} edits uploaded clips of up to {limits.max_input_seconds} seconds, and "
            f"this one is {seconds:.1f}. Cut the shot to {limits.max_input_seconds} seconds or "
            "less with cut_video_clips, then edit the new clip."
        )
    if limits.min_input_seconds is not None and seconds < limits.min_input_seconds:
        raise ModelRetry(
            f"{entry.label} edits clips of {limits.min_input_seconds} seconds or more, and this "
            f"one is {seconds:.1f}. Edit a longer clip, or choose another model."
        )
    if limits.max_input_fps is not None and (metadata.fps or 0) > limits.max_input_fps + 0.5:
        raise ModelRetry(
            f"{entry.label} edits clips of up to {limits.max_input_fps} frames a second, and this "
            f"one is {metadata.fps:.0f}. Choose another model."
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


async def _guide_images(
    ctx: RunContext[RuntimeDeps],
    entry: MediaModel,
    revision: FileRevision,
    references: list[FileReference],
    seconds: list[float] | None,
) -> list[tuple[File, FileRevision, float]]:
    """Returns the workspace's own guide images with when each applies, within the model's
    limits and the clip's length."""
    if not references:
        return []
    limit = entry.limits.max_guide_images
    if limit is None:
        takes = [
            model.id for model in available_media_models(TASK) if model.limits.max_guide_images
        ]
        raise ModelRetry(
            f"{entry.label} doesn't take guide images. Leave image_file_ids out"
            + (f", or choose {' or '.join(takes)}." if takes else ".")
        )
    if len(references) > limit:
        raise ModelRetry(f"{entry.label} takes up to {limit} guide images.")
    times = seconds or ([0.0] if len(references) == 1 else [])
    if len(times) != len(references):
        raise ModelRetry("Give image_seconds one time for each guide image, in the same order.")
    length = probed_video(revision).duration_ms / 1000
    if any(time > length for time in times):
        raise ModelRetry(f"Each image_seconds must be within the clip's {length:.1f} seconds.")
    guides = []
    for item, time in zip(references, times, strict=True):
        image, image_revision = await workspace_image(ctx, item, tool_name=TOOL_NAME)
        if (
            image_revision.content_type.split(";", 1)[0].strip().lower()
            not in REFERENCE_IMAGE_TYPES
        ):
            raise ModelRetry(f"{image.name} isn't a PNG, JPEG, or WebP image. Use one that is.")
        guides.append((image, image_revision, time))
    return guides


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
