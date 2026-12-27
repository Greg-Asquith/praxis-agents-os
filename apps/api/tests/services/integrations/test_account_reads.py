# apps/api/tests/services/integrations/test_account_reads.py

"""A read with no run can't make a change, and only a checked read tool can opt in."""

from dataclasses import replace
from uuid import uuid4

import pytest

from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_WRITE,
    TOOL_POLICY_APPROVAL,
)
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG
from services.integrations.account_reads.domain import (
    AccountReader,
    AccountReadFailedError,
    AuthorizedAccountRead,
)
from services.integrations.account_reads.read_account import read_account
from services.integrations.context.domain import ResolvedContextEntry
from tests.factories import build_user, build_workspace
from tests.support.account_reads import READ_TOOL, add_account, install_fake_provider


@pytest.mark.parametrize(
    "changes",
    [
        {"effect": TOOL_EFFECT_WRITE},
        {"supports_auto": False, "supports_approval": True, "default_policy": TOOL_POLICY_APPROVAL},
        {"integration_binding": None},
    ],
)
def test_only_an_automatic_read_of_an_account_is_readable(monkeypatch, changes) -> None:
    install_fake_provider(monkeypatch)
    definition = RUNTIME_TOOL_CATALOG[READ_TOOL]

    assert definition.readable_without_run
    assert not replace(definition, **changes).readable_without_run


async def test_a_tool_that_needs_approval_stops_before_the_provider(
    db_session, monkeypatch
) -> None:
    provider = install_fake_provider(monkeypatch)
    definition = replace(
        RUNTIME_TOOL_CATALOG[READ_TOOL],
        supports_auto=False,
        supports_approval=True,
        default_policy=TOOL_POLICY_APPROVAL,
    )
    monkeypatch.setitem(RUNTIME_TOOL_CATALOG, READ_TOOL, definition)
    user = build_user(email=f"reader-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"reader-{uuid4().hex[:8]}")
    db_session.add_all([user, workspace])
    await db_session.flush()
    connection, resource = await add_account(db_session, user=user, workspace=workspace)
    read = AuthorizedAccountRead(
        reader=AccountReader(user=user, workspace=workspace, agent_id=uuid4(), source_key="visits"),
        definition=definition,
        entry=ResolvedContextEntry(
            integration_resource_id=resource.id,
            provider_key=connection.provider_key,
            resource_type=resource.resource_type,
            external_id=resource.external_id,
            display_name=resource.display_name,
            connection_id=connection.id,
            connection_label=connection.label,
            connection_status="active",
            write_allowed=True,
        ),
    )

    with pytest.raises(AccountReadFailedError):
        await read_account(read, args={"period": "week"})

    assert provider.requests == []
