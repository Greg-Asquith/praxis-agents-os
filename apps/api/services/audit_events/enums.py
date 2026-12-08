# apps/api/services/audit_events/enums.py

"""Controlled vocabularies for audit events.

These StrEnums keep ``action``/``resource_type``/``actor_type``/``status`` values
consistent across writers so the log stays queryable. Members are plain strings,
so they persist and compare exactly like the literals they replace.
"""

from enum import StrEnum


class AuditAction(StrEnum):
    """What happened to the resource."""

    CREATE = "create"
    READ = "read"
    UPDATE = "update"
    DELETE = "delete"
    CANCEL = "cancel"
    EXECUTE = "execute"
    ENABLE = "enable"
    DISABLE = "disable"


class AuditResourceType(StrEnum):
    """The kind of resource an event concerns."""

    USER = "user"
    USER_AUTH = "user_auth"
    SESSION = "session"
    WORKSPACE = "workspace"
    WORKSPACE_MEMBERSHIP = "workspace_membership"
    INVITATION = "invitation"
    NOTIFICATION = "notification"
    AGENT = "agent"
    AGENT_RUN = "agent_run"
    TOOL_CALL = "tool_call"
    TOOL = "tool"
    AGENT_SCHEDULE = "agent_schedule"
    AGENT_SCHEDULE_RUN = "agent_schedule_run"
    BRAND_KIT = "brand_kit"
    CLASSIFIER = "classifier"
    EMAIL_SUPPRESSION = "email_suppression"
    MAIL_MERGE = "mail_merge"
    SKILL = "skill"
    FILE = "file"
    FILE_FOLDER = "file_folder"
    INTEGRATION_CONNECTION = "integration_connection"
    INTEGRATION_CREDENTIAL = "integration_credential"
    INTEGRATION_RESOURCE = "integration_resource"
    INTEGRATION_CONTEXT_GROUP = "integration_context_group"
    ACTIVE_CONTEXT_SELECTION = "active_context_selection"
    SECRET_REFERENCE = "secret_reference"
    APPLICATION_ENCRYPTION = "application_encryption"
    KB_DOCUMENT = "kb_document"
    KB_SYNCED_CONTAINER = "kb_synced_container"
    ARTIFACT = "artifact"
    MEMORY = "memory"
    MEMORY_DREAM_RUN = "memory_dream_run"
    CONVERSATION_SHARING = "conversation_sharing"
    ARTIFACT_SHARE = "artifact_share"


class AuditActorType(StrEnum):
    """Who or what initiated the action."""

    USER = "user"
    SYSTEM = "system"
    AGENT = "agent"
    SERVICE = "service"


class AuditActorKind(StrEnum):
    """Who did the work, for filtering the log."""

    PERSON = "person"
    AGENT = "agent"
    AUTOMATIC = "automatic"


class AuditStatus(StrEnum):
    """Outcome of the action."""

    SUCCESS = "success"
    PARTIAL = "partial"
    PENDING = "pending"
    FAILURE = "failure"
    UNVERIFIED = "unverified"
    DENIED = "denied"
