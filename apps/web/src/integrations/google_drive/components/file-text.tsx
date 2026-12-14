// apps/web/src/integrations/google_drive/components/file-text.tsx

import type { ReactNode } from "react"
import { ChevronDownIcon } from "lucide-react"

import { MarkdownContent } from "@/components/markdown/markdown-content"
import { FileHeading } from "@/components/tool-ui/file-heading"
import { WorkspaceFileThumbnail } from "@/components/tool-ui/workspace-file-thumbnail"
import { Badge } from "@/components/ui/badge"
import { FileTextView } from "@/integrations/file-text-view"
import type { DriveComment, DriveFileText } from "@/integrations/google_drive/lib/files"
import { formatBytes } from "@/lib/format"

const LINK_LABEL = "Open in Google Drive"

export function GoogleDriveFileText({ file }: { file: DriveFileText }) {
  return (
    <div className="grid min-w-0 gap-3">
      {file.image ? (
        <>
          <FileHeading linkLabel={LINK_LABEL} name={file.name} webUrl={file.webUrl} />
          <div className="bg-muted/30 flex justify-center rounded-lg border p-3">
            <WorkspaceFileThumbnail
              className="size-auto max-h-96 w-fit max-w-full border-0 bg-transparent [&>img]:h-auto [&>img]:max-h-96 [&>img]:w-auto [&>img]:object-contain"
              fileId={file.image.fileId}
              kind="image"
              label={file.name}
              revisionId={file.image.revisionId}
            />
          </div>
          <Disclosure title="Text Google Read From the Image">
            <MarkdownContent content={file.text} />
          </Disclosure>
        </>
      ) : (
        <FileTextView
          badges={
            file.truncated ? (
              <Badge variant="secondary">
                First {formatBytes(new TextEncoder().encode(file.text).length)} of{" "}
                {formatBytes(file.totalBytes)}
              </Badge>
            ) : null
          }
          linkLabel={LINK_LABEL}
          markdown={file.text}
          name={file.name}
          webUrl={file.webUrl}
        />
      )}
      {file.comments && file.comments.length > 0 ? (
        <Disclosure
          meta={`${String(file.comments.length)} ${file.comments.length === 1 ? "thread" : "threads"}`}
          title="Comments"
        >
          <CommentThreads comments={file.comments} />
        </Disclosure>
      ) : null}
    </div>
  )
}

function Disclosure({
  children,
  meta,
  title,
}: {
  children: ReactNode
  meta?: string
  title: string
}) {
  return (
    <details className="group min-w-0 rounded-lg border">
      <summary className="focus-visible:ring-ring flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-lg px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-offset-2 [&::-webkit-details-marker]:hidden">
        <ChevronDownIcon
          aria-hidden="true"
          className="text-muted-foreground size-4 -rotate-90 transition-transform group-open:rotate-0"
        />
        <span className="font-medium">{title}</span>
        {meta ? <span className="text-muted-foreground">· {meta}</span> : null}
      </summary>
      <div className="max-h-96 min-w-0 overflow-auto border-t p-3">{children}</div>
    </details>
  )
}

function CommentThreads({ comments }: { comments: DriveComment[] }) {
  return (
    <ul aria-label="Comments" className="grid min-w-0 gap-2 text-xs">
      {comments.map((comment) => (
        <li
          className="grid min-w-0 gap-1 border-t pt-2 first:border-t-0 first:pt-0"
          key={comment.id ?? `${comment.author}:${comment.text}`}
        >
          <div className="flex min-w-0 items-center gap-2">
            <span className="font-medium wrap-break-word">{comment.author}</span>
            {comment.resolved ? <Badge variant="secondary">Resolved</Badge> : null}
          </div>
          <p className="wrap-break-word whitespace-pre-wrap">{comment.text}</p>
          {comment.replies.map((reply) => (
            <p
              className="text-muted-foreground border-l-2 pl-2 wrap-break-word"
              key={reply.id ?? `${reply.author}:${reply.text}`}
            >
              <span className="text-foreground font-medium">{reply.author}</span>: {reply.text}
            </p>
          ))}
        </li>
      ))}
    </ul>
  )
}
