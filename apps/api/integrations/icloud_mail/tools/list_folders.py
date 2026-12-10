# apps/api/integrations/icloud_mail/tools/list_folders.py

"""List iCloud Mail folders runtime tool."""

from typing import Any

from pydantic_ai import RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    RuntimeToolDefinition,
    ToolPresentation,
)
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.context.fan_out import run_context_fan_out
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.list_folders import list_folders
from .schemas import FoldersOutput
from .utils import ICLOUD_MAIL_BINDING, RESULTS_FIELD, client_for_entry


async def icloud_mail_list_folders(ctx: RunContext[RuntimeDeps]) -> dict[str, Any]:
    async def operation(entry: ResolvedContextEntry) -> Any:
        async def execute() -> IntegrationAuditOutcome:
            client = await client_for_entry(ctx.deps, entry)
            return IntegrationAuditOutcome(await list_folders(client))

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_mail_list_folders",
            operation="list_folders",
            execute=execute,
        )

    results = await run_context_fan_out(ctx, binding=ICLOUD_MAIL_BINDING, operation=operation)
    return {"results": serialize_fan_out_results(results)}


DEFINITION = RuntimeToolDefinition(
    name="icloud_mail_list_folders",
    function=icloud_mail_list_folders,
    description=(
        "Lists up to 200 folders in each selected iCloud Mail mailbox, with message and unread "
        "counts and each folder's use (inbox, sent, drafts, archive, junk, or trash)."
    ),
    provider="icloud_mail",
    label="List iCloud Mail Folders",
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    takes_ctx=True,
    timeout=60,
    output_model=FoldersOutput,
    integration_binding=ICLOUD_MAIL_BINDING,
    presentation=ToolPresentation(
        icon="icloud_mail",
        running_label="Listing iCloud Mail folders",
        completed_label="Listed iCloud Mail folders",
        failed_label="Couldn't List iCloud Mail Folders",
        result_fields=RESULTS_FIELD,
    ),
)
