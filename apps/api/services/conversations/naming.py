# apps/api/services/conversations/naming.py

"""Generate short conversation titles with structured model output."""

import logging
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models import Model
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import (
    get_async_db_session_factory,
    set_session_tenant_context,
)
from models.conversation import Conversation
from services.agents.models import build_model, resolve_naming_model
from services.agents.runtime.sinks import EventSink
from services.agents.runtime.stream_protocol import ConversationUpdatedEvent
from services.ai_usage.domain import PURPOSE_CONVERSATION_NAMING, AIUsageEventData
from services.ai_usage.run_metered_helper import HelperUsage, run_tiered_helper
from services.conversations.get_conversation import get_conversation
from services.workspaces.utils import get_user_or_raise, get_workspace_or_raise

TITLE_MAX_LENGTH = 80

logger = logging.getLogger(__name__)

_TITLE_INSTRUCTIONS = """\
Write a concise chat title for the user's first message.
Use six words or fewer.
Do not wrap the title in quotes.
"""


@dataclass(frozen=True)
class ConversationTitle:
    title: str
    source: str
    model_name: str | None = None


class ConversationTitleOutput(BaseModel):
    title: str = Field(
        description="A concise title for the conversation, six words or fewer.",
        max_length=TITLE_MAX_LENGTH * 2,
    )


async def generate_conversation_title(
    user_prompt: str,
    *,
    workspace_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
    model: Model | None = None,
) -> ConversationTitle:
    """Generate a short title for a new conversation with structured output."""
    resolved_model = None if model is not None else resolve_naming_model()
    naming_model = model or build_model(resolved_model)
    agent = Agent(
        naming_model,
        name="conversation_title_generator",
        output_type=ConversationTitleOutput,
        instructions=_TITLE_INSTRUCTIONS,
    )
    provider = resolved_model.provider if resolved_model is not None else model.system
    model_name = resolved_model.model if resolved_model is not None else model.model_name

    async def call(metered: HelperUsage):
        return await agent.run(user_prompt, usage=metered.usage, capabilities=[metered.capability])

    result = await run_tiered_helper(
        AIUsageEventData(
            workspace_id=workspace_id,
            provider=provider,
            model=model_name,
            purpose=PURPOSE_CONVERSATION_NAMING,
            user_id=user_id,
            conversation_id=conversation_id,
        ),
        call,
        region=resolved_model.pricing_region if resolved_model is not None else None,
    )
    title = _normalize_title(result.output.title)
    if not title:
        title = fallback_conversation_title(user_prompt)
        return ConversationTitle(
            title=title, source="fallback", model_name=result.response.model_name
        )
    return ConversationTitle(title=title, source="model", model_name=result.response.model_name)


async def run_conversation_title_worker(
    *,
    conversation_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    user_prompt: str,
    fallback_title: str,
    sink: EventSink,
) -> None:
    """Generate and persist a better title after the create stream is open."""
    session_factory = get_async_db_session_factory()
    session = session_factory()
    try:
        await set_session_tenant_context(
            session,
            workspace_id=workspace_id,
            user_id=user_id,
        )
        title = await _safe_generate_title(
            user_prompt,
            workspace_id=workspace_id,
            user_id=user_id,
            conversation_id=conversation_id,
            fallback_title=fallback_title,
        )
        await _persist_title_update(
            session,
            conversation_id=conversation_id,
            title=title,
            fallback_title=fallback_title,
            sink=sink,
        )
    except Exception:
        await session.rollback()
        logger.warning(
            "Conversation title update failed",
            exc_info=True,
            extra={"conversation_id": str(conversation_id)},
        )
    finally:
        await session.close()


def fallback_conversation_title(user_prompt: str) -> str:
    """Deterministic local title used when model naming is unavailable."""
    first_line = " ".join(user_prompt.split())
    return _truncate_title(first_line or "New Conversation")


async def _safe_generate_title(
    user_prompt: str,
    *,
    workspace_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
    fallback_title: str,
) -> ConversationTitle:
    try:
        return await generate_conversation_title(
            user_prompt,
            workspace_id=workspace_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
    except Exception:
        logger.warning("Conversation title generation failed", exc_info=True)
        return ConversationTitle(title=fallback_title, source="fallback", model_name=None)


async def _persist_title_update(
    db: AsyncSession,
    *,
    conversation_id: UUID,
    title: ConversationTitle,
    fallback_title: str,
    sink: EventSink,
) -> None:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None or conversation.deleted:
        await db.rollback()
        return
    if title.title == fallback_title and title.source == "fallback":
        await db.rollback()
        return

    metadata = dict(conversation.metadata_json or {})
    title_metadata: dict[str, object] = {"source": title.source}
    if title.model_name:
        title_metadata["model"] = title.model_name
    metadata["title"] = title_metadata

    conversation.title = title.title
    conversation.metadata_json = metadata
    await db.commit()
    await db.refresh(conversation)
    actor = await get_user_or_raise(db, user_id=conversation.user_id)
    workspace = await get_workspace_or_raise(db, workspace_id=conversation.workspace_id)
    await sink.emit(
        ConversationUpdatedEvent(
            conversation=await get_conversation(
                db, actor=actor, workspace=workspace, conversation_id=conversation.id
            )
        ),
    )


def _normalize_title(value: str) -> str:
    title = " ".join(value.split()).strip(" \t\r\n\"'`")
    title = title.rstrip(".")
    return _truncate_title(title)


def _truncate_title(value: str) -> str:
    if len(value) <= TITLE_MAX_LENGTH:
        return value
    return value[: TITLE_MAX_LENGTH - 3].rstrip() + "..."
