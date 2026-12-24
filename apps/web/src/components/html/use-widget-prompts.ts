// apps/web/src/components/html/use-widget-prompts.ts

import { useRouter } from "@tanstack/react-router"

import type { WidgetPrompt } from "@/lib/widgets"

// Opens a new conversation with one of the widget's own prompts typed in. The person sends it.
export function useWidgetPrompts({
  prompts,
  takeFrameClick,
}: {
  prompts: WidgetPrompt[]
  takeFrameClick: () => boolean
}) {
  const router = useRouter()

  return function openPrompt(key: string) {
    const prompt = prompts.find((item) => item.key === key)
    if (!prompt || !takeFrameClick()) {
      return
    }
    void router.navigate({
      search: { prompt: prompt.text, ...(prompt.agent_id ? { agent: prompt.agent_id } : {}) },
      to: "/conversations/new",
    })
  }
}
