// apps/web/src/components/editor/markdown-editor.tsx

import { lazy, Suspense } from "react"

import type { MarkdownEditorProps } from "@/components/editor/markdown-editor-content"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"

const MarkdownEditorContent = lazy(() =>
  import("@/components/editor/markdown-editor-content").then((module) => ({
    default: module.MarkdownEditorContent,
  }))
)

// Loads the editor on first use, so pages without one don't download it.
export function MarkdownEditor(props: MarkdownEditorProps) {
  return (
    <Suspense fallback={<Skeleton className={cn("min-h-40 rounded-lg", props.className)} />}>
      <MarkdownEditorContent {...props} />
    </Suspense>
  )
}
