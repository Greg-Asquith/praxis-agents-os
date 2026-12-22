# apps/api/services/brand_kits/read_brand_guide.py

"""Reads a brand guide into a draft kit with one vision model call."""

from datetime import timedelta
from uuid import UUID

from pydantic_ai import Agent as PydanticAgent
from pydantic_ai.messages import BinaryContent, DocumentUrl, UserContent
from pydantic_ai.usage import UsageLimits

from core.settings import settings
from models.files import File, FileRevision
from services.agents.models import build_model
from services.agents.models.domain import PROVIDER_OPENAI, ResolvedModel
from services.ai_usage.domain import PURPOSE_BRAND_KIT_EXTRACTION, AIUsageEventData
from services.ai_usage.run_metered_helper import HelperUsage, run_tiered_helper
from services.assets.utils import normalize_content_type
from services.brand_kits.prompts import BRAND_GUIDE_INSTRUCTIONS, guide_text_prompt
from services.brand_kits.schemas import BrandGuideDraft
from services.brand_kits.utils import PDF, guide_storage_uri, resolve_extraction_model
from services.files.attachment_text import markdown_for_revision
from services.files.utils import file_revision_ref
from services.storage.factory import get_storage_provider

# Covers the job's 10-minute timeout, so the link outlives a retried model request.
_GUIDE_URL_TTL = timedelta(minutes=15)


async def read_brand_guide(
    *, file: File, revision: FileRevision, kit_id: UUID, user_id: UUID | None
) -> BrandGuideDraft:
    """Reads the guide once, recording its usage against the kit's workspace."""
    resolved = resolve_extraction_model()
    helper = PydanticAgent(
        build_model(resolved),
        name="praxis_brand_kit_extraction",
        instructions=BRAND_GUIDE_INSTRUCTIONS,
        output_type=BrandGuideDraft,
        # One retry for an answer that doesn't match the kit's shape.
        retries=1,
    )
    prompt = [
        "Read this brand guide into a Brand Kit draft.",
        await _guide_content(resolved, file, revision),
    ]

    async def call(metered: HelperUsage) -> BrandGuideDraft:
        result = await helper.run(
            prompt,
            usage_limits=UsageLimits(request_limit=2),
            usage=metered.usage,
            capabilities=[metered.capability],
        )
        return result.output

    usage = AIUsageEventData(
        workspace_id=revision.workspace_id,
        provider=resolved.provider,
        model=resolved.model,
        purpose=PURPOSE_BRAND_KIT_EXTRACTION,
        user_id=user_id,
        details={"brand_kit_id": str(kit_id), "file_id": str(file.id)},
    )
    return await run_tiered_helper(usage, call, region=resolved.pricing_region)


async def _guide_content(
    resolved: ResolvedModel, file: File, revision: FileRevision
) -> UserContent:
    if normalize_content_type(revision.content_type) != PDF:
        markdown = await markdown_for_revision(
            file, revision, max_bytes=settings.FILES_MAX_MARKDOWN_BYTES
        )
        return guide_text_prompt(file_id=file.id, text=markdown)
    if (uri := guide_storage_uri(resolved, revision)) is not None:
        return DocumentUrl(url=uri, media_type=PDF, identifier=str(file.id))
    storage = get_storage_provider()
    ref = file_revision_ref(revision)
    if (
        resolved.provider == PROVIDER_OPENAI
        and revision.size_bytes > settings.MAX_MULTIMODAL_DOCUMENT_BYTES
        and settings.STORAGE_PROVIDER != "local_fs"
    ):
        # Sent inline, a PDF this large takes several times its size in the API's memory.
        signed = await storage.create_signed_download(ref, expires_in=_GUIDE_URL_TTL)
        return DocumentUrl(url=signed.url, media_type=PDF, identifier=str(file.id))
    data = await storage.get_object(ref)
    return BinaryContent(data=data, media_type=PDF, identifier=str(file.id))
