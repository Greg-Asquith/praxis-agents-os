# apps/api/models/__init__.py

"""
SQLAlchemy model registry.

All models must be imported here to ensure they are registered with SQLAlchemy's
mapper before any relationships are resolved. This prevents errors like:
"name 'SomeModel' is not defined" when using string references in relationships.
"""

# All models must be imported to register them with SQLAlchemy's mapper.
# base is imported indirectly by every model module; listed here explicitly for clarity.
from models.agent import Agent, AgentSchedule, AgentScheduleRun  # noqa: F401
from models.agent_memories import AgentMemory  # noqa: F401
from models.agent_run import AgentRun  # noqa: F401
from models.ai_usage_event import AIUsageEvent  # noqa: F401
from models.ai_usage_purpose import AIUsagePurpose  # noqa: F401
from models.artifacts import (  # noqa: F401
    Artifact,
    ArtifactRevision,
    ArtifactShare,
    LiveDataSnapshot,
)
from models.asset_upload import AssetUpload  # noqa: F401
from models.audit_event import AuditEvent  # noqa: F401
from models.base import BaseModel  # noqa: F401
from models.brand_kit import BrandKit, BrandKitLogo, BrandKitLogoCopy  # noqa: F401
from models.classifiers import Classifier  # noqa: F401
from models.conversation import Conversation, ConversationMessage  # noqa: F401
from models.conversation_dataset import ConversationDataset  # noqa: F401
from models.conversation_summary import ConversationSummary  # noqa: F401
from models.conversation_todos import ConversationTodoList  # noqa: F401
from models.email_suppression import WorkspaceEmailSuppression  # noqa: F401
from models.embedding_usage import EmbeddingTokenUsage  # noqa: F401
from models.files import File, FileFolder, FileReference, FileRevision, FileUpload  # noqa: F401
from models.integration_context import (  # noqa: F401
    ActiveContextSelection,
    IntegrationContextGroup,
    IntegrationContextGroupMember,
)
from models.integration_table_schema import IntegrationTableSchema  # noqa: F401
from models.integration_table_scope_rule import IntegrationTableScopeRule  # noqa: F401
from models.integrations import (  # noqa: F401
    ExternalCredential,
    IntegrationConnection,
    IntegrationDiscoveryRun,
    IntegrationEvent,
    IntegrationOAuthState,
    IntegrationResource,
    IntegrationWebhook,
)
from models.jobs import Job  # noqa: F401
from models.kb import (  # noqa: F401
    KBChunk,
    KBDocument,
    KBIntegrationSourceExclusion,
    KBSyncedContainer,
)
from models.mail_merge import MailMerge, MailMergeRecipient, MailMergeTestSend  # noqa: F401
from models.media_generation import MediaGeneration  # noqa: F401
from models.memory_dream_run import MemoryDreamRun  # noqa: F401
from models.notification import Notification  # noqa: F401
from models.platform_ingestion_usage import PlatformIngestionUsage  # noqa: F401
from models.rate_limiting import RateLimitAttempt  # noqa: F401
from models.security import SecurityEvent  # noqa: F401
from models.session import Session  # noqa: F401
from models.skills import Skill  # noqa: F401
from models.user import User, UserAuth  # noqa: F401
from models.workspace import Workspace, WorkspaceInvitation, WorkspaceMembership  # noqa: F401
from models.workspace_tool_settings import WorkspaceToolSetting  # noqa: F401

# Last, so deployment models can import any core model.
import custom.models  # noqa: F401  # isort: skip
