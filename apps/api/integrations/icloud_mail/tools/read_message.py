# apps/api/integrations/icloud_mail/tools/read_message.py

"""Read iCloud Mail message runtime tool."""

from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.context.targeted import run_context_targets
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.read_message import read_message
from ..references import ICloudMailMessageReference
from .schemas import MessageOutput
from .utils import ICLOUD_MAIL_BINDING, RESULTS_FIELD, client_for_entry


async def icloud_mail_read_message(
    ctx: RunContext[RuntimeDeps],
    message: Annotated[
        ICloudMailMessageReference,
        Field(description="Scoped iCloud Mail message reference returned by search."),
    ],
) -> dict[str, Any]:
    async def operation(entry: ResolvedContextEntry, references) -> Any:
        reference: ICloudMailMessageReference = references[0]

        async def execute() -> IntegrationAuditOutcome:
            client = await client_for_entry(ctx.deps, entry)
            result = await read_message(
                client,
                folder=reference.folder,
                uidvalidity=reference.uidvalidity,
                uid=reference.uid,
            )
            return IntegrationAuditOutcome(
                {**result, "reference": reference}, external_ref=reference.provider_entity_id
            )

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_mail_read_message",
            operation="read_message",
            execute=execute,
        )

    results = await run_context_targets(
        ctx, binding=ICLOUD_MAIL_BINDING, references=[message], operation=operation
    )
    return {"results": serialize_fan_out_results(results)}


DEFINITION = RuntimeToolDefinition(
    name="icloud_mail_read_message",
    function=icloud_mail_read_message,
    description=(
        "Reads one iCloud Mail message from a search result: headers, the text body (up to "
        "20,000 characters), and attachment names. The message stays unread."
    ),
    provider="icloud_mail",
    label="Read iCloud Mail Message",
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    takes_ctx=True,
    timeout=60,
    output_model=MessageOutput,
    integration_binding=ICLOUD_MAIL_BINDING,
    presentation=ToolPresentation(
        icon="icloud_mail",
        running_label="Reading iCloud Mail message",
        completed_label="Read iCloud Mail message",
        failed_label="Couldn't Read iCloud Mail Message",
        arg_fields=(
            ToolFieldPresentation(
                key="message",
                label="Message",
                format="entity",
                editable=True,
                entity_kind="icloud_mail_message",
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
