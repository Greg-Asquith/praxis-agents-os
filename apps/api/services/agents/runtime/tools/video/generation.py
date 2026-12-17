# apps/api/services/agents/runtime/tools/video/generation.py

"""The steps every video generation and editing tool takes around its one provider call.

The call's record is committed before the provider call, with what the call asked for,
and again once the provider's ID is known, so a resumed tool call finds it and never pays
twice, and the sweep that settles a call whose worker stopped saves the same File.
"""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.exceptions import ToolFailed

from core.exceptions.auth import AuthorizationError
from core.exceptions.general import AppValidationError, ConflictError, NotFoundError
from core.settings import settings
from models.agent_run import AgentRun
from models.files import File, FileRevision
from models.media_generation import MediaGeneration
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.media_inputs import record_media_read_audit
from services.ai_usage.domain import PURPOSE_VIDEO_GENERATION, AIUsageEventData
from services.ai_usage.pricing import find_price
from services.ai_usage.record_durable import record_ai_usage_durable
from services.documents.outputs import (
    EditTarget,
    OutputFolderResolver,
    StoredOutput,
    save_file_edit,
    save_new_file,
)
from services.files.contract import FileCategory
from services.files.domain import GenerationProvenance, VideoMetadata
from services.files.utils import file_revision_ref
from services.media.catalogue import (
    MediaModel,
    MediaModelRoute,
    MediaTask,
    available_media_models,
    available_route,
    default_media_model,
    media_catalogue,
)
from services.media.generation import (
    GeneratedVideo,
    VideoGenerationError,
    VideoReference,
    video_backend,
)
from services.media.media_generations import (
    find_media_generation,
    lock_media_generation,
    settle_media_generation,
)
from services.storage.factory import get_storage_provider
from utils.validation import normalize_optional_text

# A 4 second 4K clip took about two minutes, so a 15 second one can take several.
GENERATION_WAIT_SECONDS = 900
TOOL_TIMEOUT_SECONDS = GENERATION_WAIT_SECONDS + 120
# Room for a detailed or JSON brief; models that take less set limits.max_prompt_chars.
MAX_PROMPT_CHARS = 20_000
REFERENCE_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})
_ACTIONS = {
    "text_to_video": "generate video",
    "image_to_video": "generate video from images",
    "reference_to_video": "generate video from reference clips",
    "edit_video": "edit video",
}
HOW_TO_CHECK = (
    "Generated clips can miss parts of the prompt. Check this one with ask_video before "
    "reporting it as done, and say what you checked."
)
SAVED_IF_IT_FINISHES = (
    "If the clip finishes, it's saved to Files within about half an hour of this run "
    "ending. Tell the person to look there before asking for it again."
)
KEPT_AS_NEW_FILE = (
    "The video changed while it was being edited, so the edit was saved as a new File "
    "and the original was left as it was."
)


class ClipRequest(BaseModel):
    """What a paid call asked for, kept on its record so whoever finishes it saves the same
    File: a generation's new File, or an edit's next revision of ``file_id``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # The prompt, or an edit's instruction, as a digest; the text itself isn't kept.
    prompt_digest: str
    name: str | None = None
    folder: str | None = None
    aspect_ratio: str | None = None
    resolution: str | None = None
    duration_seconds: int | None = None
    reference_revision_ids: tuple[UUID, ...] | None = None
    file_id: UUID | None = None
    source_revision_id: UUID | None = None
    # What the approval card estimated, shown when a stopped call's charge is in doubt.
    estimated_cost_usd: str | None = None
    # Measured length of the clips sent, which some providers bill by the second.
    input_video_seconds: str | None = None


def clip_provenance(record: MediaGeneration, request: ClipRequest) -> GenerationProvenance:
    return GenerationProvenance(
        route=record.route,
        media_model=record.media_model,
        provider_model=record.provider_model,
        external_id=record.external_id,
        task=record.task,
        **request.model_dump(
            include={
                "prompt_digest",
                "source_revision_id",
                "reference_revision_ids",
                "aspect_ratio",
                "resolution",
                "duration_seconds",
            }
        ),
    )


def resolve_media_model(model: str | None, task: MediaTask) -> tuple[MediaModel, MediaModelRoute]:
    """Returns the named catalogue model, or the default, with the route that serves it."""
    requested = normalize_optional_text(model)
    choices = ", ".join(entry.id for entry in available_media_models(task)) or "none"
    entry = default_media_model(task) if requested is None else media_catalogue().get(requested)
    if entry is None or task not in entry.tasks:
        raise ModelRetry(
            "No video models are set up on this deployment."
            if requested is None
            else f"{requested} can't {_ACTIONS.get(task, task)}. Choose one of: {choices}."
        )
    route = available_route(entry, task)
    if route is None:
        raise ModelRetry(
            f"{entry.label} isn't set up on this deployment. Choose one of: {choices}."
        )
    return entry, route


def require_clip_fits(entry: MediaModel, name: str, metadata: VideoMetadata) -> None:
    """Refuses an input clip the model would reject, before anything is sent or paid for."""
    limits = entry.limits
    seconds = metadata.duration_ms / 1000
    if limits.min_input_seconds is not None and seconds < limits.min_input_seconds:
        raise ModelRetry(
            f"{name} is {seconds:.1f} seconds, and {entry.label} takes clips of "
            f"{limits.min_input_seconds} seconds or more. Use a longer clip, or choose another "
            "model."
        )
    if limits.max_input_fps is not None and (metadata.fps or 0) > limits.max_input_fps + 0.5:
        raise ModelRetry(
            f"{name} runs at {metadata.fps:.0f} frames a second, and {entry.label} takes up to "
            f"{limits.max_input_fps} frames a second. Choose another model."
        )
    size = f"{metadata.width}x{metadata.height}"
    if limits.input_sizes and size not in limits.input_sizes:
        raise ModelRetry(
            f"{name} is {size}, and {entry.label} takes only {', '.join(limits.input_sizes)}. "
            "Choose another model."
        )


async def read_references(
    ctx: RunContext[RuntimeDeps],
    entry: MediaModel,
    references: list[tuple[File, FileRevision]],
    *,
    tool_name: str,
    operation: str,
) -> tuple[VideoReference, ...]:
    """Reads and audits each image or clip to send, refusing a set too large for one request."""
    if sum(revision.size_bytes for _, revision in references) > settings.MAX_FILE_SIZE_VIDEO:
        raise ModelRetry("These references are too large to send together. Pass fewer or smaller.")
    storage = get_storage_provider()
    loaded = []
    for file, revision in references:
        await record_media_read_audit(
            ctx,
            file.id,
            revision.id,
            operation=operation,
            tool_name=tool_name,
            details={"media_model": entry.id},
        )
        loaded.append(
            VideoReference(
                kind="image" if file.category == FileCategory.IMAGE.value else "video",
                content=await storage.get_object(file_revision_ref(revision)),
                media_type=revision.content_type.split(";", 1)[0].strip().lower(),
            )
        )
    return tuple(loaded)


async def own_record(ctx: RunContext[RuntimeDeps], tool_name: str) -> MediaGeneration | None:
    """Returns the record this tool call already wrote, if any."""
    if not ctx.tool_call_id:
        raise ToolFailed(f"{tool_name} needs a tool call ID to record its paid call.")
    return await find_media_generation(
        ctx.deps.db,
        workspace_id=ctx.deps.workspace.id,
        run_id=ctx.deps.run.id,
        tool_call_id=ctx.tool_call_id,
    )


async def start_generation(
    ctx: RunContext[RuntimeDeps],
    *,
    task: MediaTask,
    entry: MediaModel,
    route: MediaModelRoute,
    request: ClipRequest,
    send: Callable[[], Awaitable[str]],
) -> MediaGeneration:
    """Commits the record, sends the one paid request, then commits the provider's ID."""
    db = ctx.deps.db
    record = MediaGeneration(
        workspace_id=ctx.deps.workspace.id,
        run_id=ctx.deps.run.id,
        tool_call_id=ctx.tool_call_id,
        task=task,
        media_model=entry.id,
        route=route.route,
        provider_model=route.provider_model(task),
        status="requested",
        request=request.model_dump(mode="json", exclude_none=True),
    )
    db.add(record)
    await db.commit()
    try:
        external_id = await send()
    except VideoGenerationError as exc:
        await settle_media_generation(db, record, "failed", error=exc.message)
        raise agent_error(exc) from exc
    await settle_media_generation(db, record, "running", external_id=external_id)
    return record


async def wait_for_clip(ctx: RunContext[RuntimeDeps], record: MediaGeneration) -> GeneratedVideo:
    """Polls the provider for the clip and meters the call, billed or not."""
    if not record.external_id:
        # The worker stopped between the record and the provider's answer; whether it was sent is unknown.
        await settle_media_generation(
            ctx.deps.db, record, "failed", error="The worker stopped before the provider answered."
        )
        raise ToolFailed("The video request may not have reached the provider. Try again.")
    try:
        video = await video_backend(record.route).wait(
            record.provider_model,
            record.external_id,
            timeout_seconds=GENERATION_WAIT_SECONDS,
            max_bytes=min(settings.MAX_FILE_SIZE_VIDEO, settings.MAX_FILE_SIZE_AGENT_FILE),
        )
    except VideoGenerationError as exc:
        if exc.still_running:
            # The record stays open, so the sweep saves and meters the clip if it finishes.
            raise ToolFailed(f"{exc.message} {SAVED_IF_IT_FINISHES}") from exc
        await settle_media_generation(ctx.deps.db, record, "failed", error=exc.message)
        await meter_clip(ctx.deps.run, record, exc)
        raise agent_error(exc) from exc
    await meter_clip(ctx.deps.run, record, video)
    return video


async def meter_clip(
    run: AgentRun,
    record: MediaGeneration,
    result: GeneratedVideo | VideoGenerationError | None,
) -> None:
    """Meters the call once, keyed on its record, so a resumed call or the sweep can't add a
    second. A failed clip may still be billed, so it's unmeasured unless its charge is known."""
    video = result if isinstance(result, GeneratedVideo) else None
    billed = _billed_usd(record, result) if result is not None else None
    details = {"media_model": record.media_model, "media_generation_id": str(record.id)}
    if billed is not None:
        details["billed_usd"] = str(billed)
    await record_ai_usage_durable(
        AIUsageEventData(
            event_id=record.id,
            workspace_id=run.workspace_id,
            provider=record.route,
            model=record.provider_model,
            purpose=PURPOSE_VIDEO_GENERATION,
            agent_id=run.agent_id,
            user_id=run.user_id,
            run_id=run.id,
            conversation_id=run.conversation_id,
            details=details,
            requests=1,
            unmeasured_requests=1 if video is None and billed is None else 0,
            input_tokens=video.input_tokens if video else 0,
            output_tokens=video.output_tokens if video else 0,
        )
    )


async def save_clip(
    deps: RuntimeDeps, record: MediaGeneration, video: GeneratedVideo, *, recovered: bool = False
) -> tuple[File, FileRevision]:
    """Saves the clip as the record's request says, once, whether the tool call or the sweep
    has it. An edit whose File changed meanwhile is kept as a new File, since it was paid for.
    """
    await lock_media_generation(deps.db, record)
    if record.status == "saved":
        return await saved_clip(deps, record)
    if record.status == "failed":
        raise ToolFailed(record.error or "The video couldn't be saved.")
    request = ClipRequest.model_validate(record.request or {})
    try:
        async with deps.db.begin_nested():
            stored = await _store(deps, record, request, video, recovered=recovered)
    except (AppValidationError, AuthorizationError, ConflictError, NotFoundError) as exc:
        message = f"The clip was made but couldn't be saved: {exc.message}"
        await settle_media_generation(deps.db, record, "failed", error=message)
        raise ToolFailed(message) from exc
    revision = await deps.db.get_one(FileRevision, stored.revision_id)
    revision.generation = clip_provenance(record, request).model_dump(
        mode="json", exclude_none=True
    )
    await settle_media_generation(deps.db, record, "saved", revision=revision)
    return await deps.db.get_one(File, revision.file_id), revision


async def _store(
    deps: RuntimeDeps,
    record: MediaGeneration,
    request: ClipRequest,
    video: GeneratedVideo,
    *,
    recovered: bool,
) -> StoredOutput:
    details: dict[str, object] = {"media_generation_id": str(record.id)}
    if recovered:
        # The audit shows the File came from the sweep, after the tool call had stopped.
        details["recovered_after_stop"] = True
    if request.file_id is None or request.source_revision_id is None:
        return await save_new_file(
            deps,
            name=request.name or "generated-video.mp4",
            content=video.content,
            media_type=video.media_type,
            folder=OutputFolderResolver(request.folder),
            details={**details, "source": "video_generation"},
        )
    file = await deps.db.get(File, request.file_id)
    if file is None or file.workspace_id != deps.workspace.id:
        raise NotFoundError("File not found")
    target = EditTarget(
        file_id=file.id,
        revision_id=request.source_revision_id,
        name=file.name,
        media_type=video.media_type,
    )
    edit = {**details, "source": "video_edit", "base_revision_id": str(target.revision_id)}
    try:
        async with deps.db.begin_nested():
            return await save_file_edit(deps, target=target, content=video.content, details=edit)
    except ConflictError:
        stem = file.name.rsplit(".", 1)[0] if "." in file.name else file.name
        return await save_new_file(
            deps,
            name=f"{stem}-edited.mp4",
            content=video.content,
            media_type=video.media_type,
            folder=OutputFolderResolver(None),
            details=edit,
        )


async def saved_clip(deps: RuntimeDeps, record: MediaGeneration) -> tuple[File, FileRevision]:
    """Returns the File and revision the call already saved, without asking the provider."""
    revision = await deps.db.get(FileRevision, record.revision_id) if record.revision_id else None
    file = await deps.db.get(File, record.file_id) if record.file_id else None
    if revision is None or file is None or file.deleted or revision.generation is None:
        raise ToolFailed("This call's video was saved, then deleted.")
    return file, revision


def kept_as_new_file(record: MediaGeneration) -> bool:
    """Whether an edit was saved as a new File because its own File changed meanwhile."""
    edited = (record.request or {}).get("file_id")
    return edited is not None and str(record.file_id) != edited


def agent_error(exc: VideoGenerationError) -> Exception:
    """A refusal the agent can fix by rewording retries; anything else fails the call."""
    return ModelRetry(exc.message) if exc.refused else ToolFailed(exc.message)


def _billed_usd(
    record: MediaGeneration, result: GeneratedVideo | VideoGenerationError
) -> Decimal | None:
    """Returns the provider's reported charge, or the catalogue's price for what it billed."""
    if result.billed_usd is not None or result.billed_seconds is None:
        return result.billed_usd
    entry = media_catalogue().get(record.media_model)
    route = (
        next((item for item in entry.routes if item.route == record.route), None) if entry else None
    )
    if route is None:
        return None
    request = ClipRequest.model_validate(record.request or {})
    return route.clip_estimate(
        request.resolution or "",
        result.billed_seconds,
        input_seconds=Decimal(request.input_video_seconds or 0),
    )


def clip_cost(record: MediaGeneration, video: GeneratedVideo) -> str | None:
    """Returns the call's cost in US dollars, as the provider charged or from its tokens."""
    billed = _billed_usd(record, video)
    if billed is not None:
        return f"{billed:.2f}"
    price = find_price(record.route, record.provider_model, datetime.now(UTC).date())
    if price is None:
        return None
    cost = (
        Decimal(video.input_tokens) * price.input_usd_per_mtok
        + Decimal(video.output_tokens) * price.output_usd_per_mtok
    ) / Decimal(1_000_000)
    return f"{cost:.2f}"
