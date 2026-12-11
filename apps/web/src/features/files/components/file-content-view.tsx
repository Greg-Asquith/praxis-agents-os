// apps/web/src/features/files/components/file-content-view.tsx

import { SignedHtmlFrame } from "@/components/html/signed-html-frame"
import { MarkdownContent } from "@/components/markdown/markdown-content"
import { HtmlContentFrame } from "@/components/tool-ui/html-content-frame"
import { fileHtmlViewQueryOptions } from "@/features/files/api/html-view"
import { cn } from "@/lib/utils"

type FileContentViewProps = {
  content: string
  name?: string | null
  mediaType?: string | null
  className?: string
  // A stored revision runs as a page; other HTML, such as a partial read, shows without scripts.
  revision?: { fileId: string; revisionId: string }
}

export function FileContentView({
  content,
  name,
  mediaType,
  className,
  revision,
}: FileContentViewProps) {
  const kind = contentKind(name ?? null, mediaType ?? null)

  if (kind === "markdown") {
    return (
      <div
        className={cn(
          "bg-muted/30 max-h-80 min-w-0 overflow-auto rounded-md border p-3",
          className
        )}
      >
        <MarkdownContent className="text-xs leading-relaxed" content={content} />
      </div>
    )
  }

  if (kind === "html" && revision) {
    return (
      <SignedHtmlFrame
        className={cn("h-80 w-full rounded-md", className)}
        key={revision.revisionId}
        title={name ?? "HTML preview"}
        viewUrlQuery={fileHtmlViewQueryOptions(revision.fileId, revision.revisionId)}
      />
    )
  }

  if (kind === "html") {
    return (
      <HtmlContentFrame
        className={cn("rounded-md border", className)}
        html={content}
        maxHeight={320}
        title={name ?? "HTML preview"}
      />
    )
  }

  return (
    <pre
      className={cn(
        "bg-muted/50 max-h-80 overflow-auto rounded-md p-2 text-xs leading-relaxed whitespace-pre-wrap",
        className
      )}
    >
      {content}
    </pre>
  )
}

function contentKind(name: string | null, mediaType: string | null): "markdown" | "html" | "plain" {
  const normalizedType = mediaType?.split(";")[0]?.trim().toLowerCase() ?? ""
  if (normalizedType === "text/markdown") {
    return "markdown"
  }
  if (normalizedType === "text/html") {
    return "html"
  }
  const extension = name?.toLowerCase().match(/\.([a-z0-9]+)$/)?.[1] ?? ""
  if (extension === "md" || extension === "markdown") {
    return "markdown"
  }
  if (extension === "html" || extension === "htm") {
    return "html"
  }
  return "plain"
}
