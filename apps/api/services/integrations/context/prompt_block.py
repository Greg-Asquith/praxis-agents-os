# apps/api/services/integrations/context/prompt_block.py

"""Render active integration context for the runtime system prompt."""

from services.integrations.context.domain import (
    SET_ACTIVE_CONTEXT_TOOL_NAME,
    ResolvedActiveContext,
)
from services.integrations.manifest import provider_label

_LAW = (
    "You are operating on the following active context. The listed resources are your "
    "authorization boundary; you cannot use different accounts, connections, or resources"
    "{exception}. "
    "Follow each integration tool's description for execution scope: some tools run once per "
    "compatible resource, while others perform one operation constrained to the listed resources."
)
ACTIVE_CONTEXT_LAW = _LAW.format(exception="")
SELECTABLE_CONTEXT_LAW = _LAW.format(
    exception=f", except one you add with {SET_ACTIVE_CONTEXT_TOOL_NAME}"
)
UNSELECTED_CONVERSATION_LINE = (
    "{provider} is connected. Ask the user to select it in the context picker before using it."
)
SELECTABLE_CONVERSATION_LINE = (
    "{provider} is connected but nothing is selected. If the request makes the source clear, "
    f"select it with {SET_ACTIVE_CONTEXT_TOOL_NAME}. If more than one could fit, ask."
)
UNSELECTED_SCHEDULE_LINE = (
    "{provider} is connected but not selected for this schedule. "
    "Say so in your result instead of guessing."
)


def render_active_context_block(resolved: ResolvedActiveContext) -> str:
    """Render the non-negotiable context law before its bounded listing."""
    unselected_lines = _unselected_provider_lines(resolved)
    if resolved.is_empty:
        return (
            "\n".join(["## Active Integrations", "", *unselected_lines]) if unselected_lines else ""
        )
    law = SELECTABLE_CONTEXT_LAW if resolved.agent_can_select else ACTIVE_CONTEXT_LAW
    lines = ["## Active Integrations", "", law]
    if resolved.groups:
        label = "Context group" if len(resolved.groups) == 1 else "Context groups"
        names = ", ".join(f'"{name}"' for _group_id, name in resolved.groups)
        lines.extend(["", f"{label}: {names}"])
    if resolved.entries:
        lines.append("")
    for entry in resolved.entries:
        markers = []
        if entry.connection_status == "degraded":
            markers.append("degraded")
        if not entry.write_allowed:
            markers.append("read-only")
        if entry.is_personal:
            markers.append("personal")
        suffix = f", {', '.join(markers)}" if markers else ""
        # A bare email address does not say whether a mailbox is Gmail or Outlook.
        lines.append(
            f"- {entry.display_name} (provider: {provider_label(entry.provider_key)}, "
            f'type: {entry.resource_type}, connection: "{entry.connection_label}"{suffix})'
        )
    if resolved.unavailable:
        lines.extend(["", "Unavailable selections:", ""])
        lines.extend(
            f"- {entry.display_name} (provider: {provider_label(entry.provider_key)}): "
            f"{entry.reason}"
            for entry in resolved.unavailable
        )
    if unselected_lines:
        lines.extend(["", *unselected_lines])
    return "\n".join(lines)


def _unselected_provider_lines(resolved: ResolvedActiveContext) -> list[str]:
    if resolved.agent_can_select:
        template = SELECTABLE_CONVERSATION_LINE
    elif resolved.source == "schedule":
        template = UNSELECTED_SCHEDULE_LINE
    else:
        template = UNSELECTED_CONVERSATION_LINE
    return [
        f"- {template.format(provider=provider_label(provider_key))}"
        for provider_key in resolved.unselected_provider_keys
    ]
