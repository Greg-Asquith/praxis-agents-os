// apps/web/src/integrations/mail-attachment-list.tsx

import { PaperclipIcon } from "lucide-react"

import type { MailAttachment } from "@/integrations/mail-attachments"
import { formatBytes } from "@/lib/format"

// Inline parts are usually signature images, so only real attachments are listed.
export function MailAttachmentList({ attachments }: { attachments: MailAttachment[] }) {
  const listed = attachments.filter((item) => !item.inline)
  if (listed.length === 0) {
    return null
  }
  return (
    <ul aria-label="Attachments" className="grid min-w-0 gap-1.5">
      {listed.map((attachment, index) => (
        <li
          className="flex min-w-0 items-center gap-2 rounded-md border px-2.5 py-1.5 text-xs"
          key={`${String(index)}-${attachment.name}`}
        >
          <PaperclipIcon aria-hidden="true" className="text-muted-foreground size-3.5 shrink-0" />
          <span className="min-w-0 flex-1 truncate font-medium">{attachment.name}</span>
          <span className="text-muted-foreground shrink-0">
            {[
              attachment.contentType,
              attachment.sizeBytes === null ? null : formatBytes(attachment.sizeBytes),
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </li>
      ))}
    </ul>
  )
}
