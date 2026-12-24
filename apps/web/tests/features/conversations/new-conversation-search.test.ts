// apps/web/tests/features/conversations/new-conversation-search.test.ts

import { expect, it } from "vitest"

import { validateNewConversationSearch } from "@/features/conversations/new-conversation-search"

it("keeps only what a link may fill in, whatever else it holds", () => {
  const agent = "3f1c2f4e-8a4b-4c39-9d55-0b6a1f7f2f10"
  const prompt = "Build a widget for my Home that shows "
  expect(validateNewConversationSearch({ agent, prompt, send: true })).toEqual({ agent, prompt })
  expect(
    validateNewConversationSearch({ agent: "../admin", file: 7, prompt: "x".repeat(1_001) })
  ).toEqual({})
  expect(validateNewConversationSearch({ prompt: "  " })).toEqual({})
})
