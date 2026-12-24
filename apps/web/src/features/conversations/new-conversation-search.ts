// apps/web/src/features/conversations/new-conversation-search.ts

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i
// Room for the longest prompt a widget can hold, whose limit counts an emoji as one character.
const MAX_PROMPT_LENGTH = 1_000

// The prompt is typed into the composer and never sent, because anyone can write a link.
export type NewConversationSearch = { agent?: string; file?: string; prompt?: string }

export function validateNewConversationSearch(
  search: Record<string, unknown>
): NewConversationSearch {
  const { agent, file, prompt } = search
  return {
    ...(typeof agent === "string" && UUID_PATTERN.test(agent) ? { agent } : {}),
    ...(typeof file === "string" && UUID_PATTERN.test(file) ? { file } : {}),
    ...(typeof prompt === "string" && prompt.trim() && prompt.length <= MAX_PROMPT_LENGTH
      ? { prompt }
      : {}),
  }
}
