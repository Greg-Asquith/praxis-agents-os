// apps/web/src/features/conversations/components/conversation/new-conversation-context.ts

import type {
  ActiveContextSelectionValue,
  ActiveContextTargets,
  DefaultContextRead,
} from "@/features/integrations/types"

// What the person picked before the first message; `null` until they change the picker.
export type NewConversationContextDraft = {
  targets: ActiveContextSelectionValue[]
  workspaceId: string
} | null

export function newConversationContextTargets(
  draft: NewConversationContextDraft,
  workspaceId: string,
  defaultContext: DefaultContextRead | undefined
): ActiveContextSelectionValue[] {
  if (draft?.workspaceId === workspaceId) {
    return draft.targets
  }
  return defaultContext?.resolved.targets ?? []
}

/**
 * Sends what the picker shows once the default has loaded, including an explicit empty list.
 * Before then it sends `null`, and the server applies the default itself.
 */
export function newConversationActiveContext(
  draft: NewConversationContextDraft,
  workspaceId: string,
  defaultContext: DefaultContextRead | undefined
): ActiveContextTargets | null {
  if (draft?.workspaceId !== workspaceId && !defaultContext) {
    return null
  }
  return { targets: newConversationContextTargets(draft, workspaceId, defaultContext) }
}
