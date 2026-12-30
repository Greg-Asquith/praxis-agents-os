# apps/api/services/integrations/account_reads/domain.py

"""Who a read with no run is for, and what it may touch."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from models.workspace import Workspace
from services.integrations.context.domain import ResolvedActiveContext, ResolvedContextEntry

if TYPE_CHECKING:
    from services.agents.runtime.tools.contract import RuntimeToolDefinition

AccountReadRefusal = Literal["tool_off", "no_access", "not_connected"]
AccountReadFailure = Literal[
    "daily_limit", "invalid_request", "too_large", "rate_limited", "timed_out", "provider_error"
]


@dataclass(frozen=True)
class AccountReader:
    """The person a read or a change runs as, and what asked for it.

    `source_key` names a source of a widget or an Artifact, or an action of an Artifact.
    """

    user: User
    workspace: Workspace
    agent_id: UUID
    source_key: str
    # Both are None for the check made before a widget or an Artifact is first saved.
    artifact_id: UUID | None = None
    version_id: UUID | None = None


@dataclass(frozen=True)
class AccountReadDeps:
    """What a tool can reach when it reads with no run. It has no run, agent, or conversation."""

    db: AsyncSession
    reader: AccountReader
    active_context: ResolvedActiveContext

    @property
    def user(self) -> User:
        return self.reader.user

    @property
    def workspace(self) -> Workspace:
        return self.reader.workspace


@dataclass(frozen=True)
class AuthorizedAccountRead:
    """Proof that every access check passed. Only `authorize_account_read` makes one."""

    reader: AccountReader
    definition: "RuntimeToolDefinition"
    entry: ResolvedContextEntry


@dataclass(frozen=True)
class AuthorizedRunRead:
    """Proof that a read with no account may start a run. Only `allowed_read_tool` backs one."""

    reader: AccountReader
    definition: "RuntimeToolDefinition"


class AccountReadRefusedError(Exception):
    """The person, the agent, or the workspace can't make this read now."""

    def __init__(self, reason: AccountReadRefusal) -> None:
        super().__init__(reason)
        self.reason = reason


class AccountReadFailedError(Exception):
    """The read was made and gave no answer. `detail` is for the agent, never for a widget."""

    def __init__(self, reason: AccountReadFailure, detail: str) -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail
