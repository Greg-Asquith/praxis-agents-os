# apps/api/services/artifacts/list_artifacts.py

"""Lists visible workspace and published platform Artifacts."""

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.artifacts import Artifact, ArtifactRevision
from models.user import User
from models.workspace import WorkspaceMembership
from services.artifacts.domain import ARTIFACT_TYPES
from services.artifacts.schemas import ArtifactListResponse
from services.artifacts.utils import artifact_to_summary
from services.artifacts.visibility import visible_artifact_filter, visible_artifact_revision_filter
from utils.content import ContentScope
from utils.search import contains_pattern


async def list_artifacts(
    db: AsyncSession,
    *,
    workspace_id: UUID,
    limit: int,
    offset: int,
    conversation_id: UUID | None = None,
    search: str | None = None,
    sort_by: str = "updated_at",
    sort_direction: str = "desc",
    actor: User | None = None,
    membership: WorkspaceMembership | None = None,
    scope: ContentScope | None = None,
    artifact_type: str | None = None,
) -> ArtifactListResponse:
    filters = [visible_artifact_filter(workspace_id)]
    if scope is not None:
        filters.append(Artifact.scope == scope)
    if artifact_type is not None:
        if artifact_type not in ARTIFACT_TYPES:
            raise AppValidationError("Unknown artifact type", field="artifact_type")
        filters.append(Artifact.artifact_type == artifact_type)
    if conversation_id is not None:
        filters.append(Artifact.conversation_id == conversation_id)
    if search:
        pattern = contains_pattern(search)
        filters.append(
            or_(
                Artifact.title.ilike(pattern, escape="\\"),
                Artifact.artifact_type.ilike(pattern, escape="\\"),
            )
        )

    revision_counts = (
        select(
            ArtifactRevision.artifact_id.label("artifact_id"),
            func.count(ArtifactRevision.id).label("version_count"),
        )
        .where(visible_artifact_revision_filter(workspace_id))
        .group_by(ArtifactRevision.artifact_id)
        .subquery()
    )
    version_count = func.coalesce(revision_counts.c.version_count, 0)
    # A card marks an HTML Artifact whose current version has settings.
    is_live = (
        select(func.jsonb_typeof(ArtifactRevision.live_settings) == "object")
        .where(ArtifactRevision.id == Artifact.current_version_id, Artifact.artifact_type == "html")
        .correlate(Artifact)
        .scalar_subquery()
    )
    sort_columns = {
        "artifact_type": Artifact.artifact_type,
        "title": Artifact.title,
        "updated_at": Artifact.updated_at,
        "version_count": version_count,
    }
    sort_column = sort_columns.get(sort_by)
    if sort_column is None:
        raise AppValidationError("Unknown artifact sort field", field="sort_by")
    if sort_direction not in {"asc", "desc"}:
        raise AppValidationError("Unknown artifact sort direction", field="sort_direction")

    total = int(await db.scalar(select(func.count()).select_from(Artifact).where(*filters)) or 0)
    order = sort_column.asc() if sort_direction == "asc" else sort_column.desc()
    id_order = Artifact.id.asc() if sort_direction == "asc" else Artifact.id.desc()
    rows = (
        await db.execute(
            select(Artifact, version_count, is_live)
            .outerjoin(revision_counts, revision_counts.c.artifact_id == Artifact.id)
            .where(*filters)
            .order_by(order, id_order)
            .limit(limit)
            .offset(offset)
            .execution_options(populate_existing=True)
        )
    ).all()
    return ArtifactListResponse(
        items=[
            artifact_to_summary(
                artifact,
                version_count=int(revision_count),
                is_live=bool(live),
                actor=actor,
                membership=membership,
                published_only=True,
            )
            for artifact, revision_count, live in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
