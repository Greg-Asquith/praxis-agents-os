// apps/web/src/integrations/icloud_mail/components/message.tsx

import { use, type ReactNode } from "react"
import { useQueryClient } from "@tanstack/react-query"
import { PaperclipIcon } from "lucide-react"

import { EmptyResult } from "@/components/tool-ui/empty-result"
import { ExternalContent } from "@/components/tool-ui/external-content"
import {
  MessageDetail,
  MessageDetailSkeleton,
  MessageFlags,
  MessagePreviewRow,
} from "@/components/tool-ui/message"
import { ProviderContentPreview } from "@/components/tool-ui/provider-content-preview"
import { prefetchProviderPreview } from "@/components/tool-ui/provider-preview-queries"
import { ToolConversationContext } from "@/components/tool-ui/tool-conversation-context"
import { icloudMessagePreviewQueryOptions } from "@/integrations/icloud_mail/api/message-preview"
import type {
  ICloudAttachment,
  ICloudMessage,
  ICloudMessageDetail,
} from "@/integrations/icloud_mail/lib/messages"
import { formatBytes, relativeDateTime } from "@/lib/format"

function messageDate(message: ICloudMessage): string {
  return message.receivedAt ? relativeDateTime(message.receivedAt) : "Unknown date"
}

function ICloudMessageView({
  errorFallback,
  fallback,
  message,
}: {
  errorFallback?: ReactNode
  fallback: ReactNode
  message: ICloudMessage
}) {
  const conversationId = use(ToolConversationContext)
  return (
    <ProviderContentPreview
      query={icloudMessagePreviewQueryOptions(
        conversationId,
        message.mailboxId,
        message.messageKey
      )}
      fallback={fallback}
      errorFallback={errorFallback}
    />
  )
}

export function ICloudMessageRow({ message }: { message: ICloudMessage }) {
  const queryClient = useQueryClient()
  const conversationId = use(ToolConversationContext)
  return (
    <MessagePreviewRow
      date={messageDate(message)}
      onOpen={prefetchProviderPreview(queryClient, conversationId, (id) =>
        icloudMessagePreviewQueryOptions(id, message.mailboxId, message.messageKey)
      )}
      provenance={<MessageFlags hasAttachments={message.hasAttachments} unread={message.unread} />}
      sender={message.sender}
      snippet={message.to ? `To ${message.to}` : ""}
      subject={message.subject}
    >
      <ICloudMessageView
        errorFallback={<EmptyResult>This message preview is unavailable.</EmptyResult>}
        fallback={<MessageDetailSkeleton label="Loading message preview…" />}
        message={message}
      />
    </MessagePreviewRow>
  )
}

export function ICloudMessageBody({ message }: { message: ICloudMessageDetail }) {
  const plainBody = (
    <div className="grid min-w-0 gap-2">
      <ExternalContent label="Email body" showSource={false} value={message.body} />
      {message.truncated ? (
        <p className="text-warning-text bg-warning/10 rounded-md px-2.5 py-2 text-xs">
          This message was shortened to fit the tool result limit.
        </p>
      ) : null}
    </div>
  )
  return (
    <MessageDetail
      body={
        <div className="grid min-w-0 gap-3">
          <AttachmentList attachments={message.attachments.filter((item) => !item.inline)} />
          <ICloudMessageView fallback={plainBody} message={message} />
        </div>
      }
      date={messageDate(message)}
      from={message.sender}
      subject={message.subject}
      to={message.cc ? `${message.to} · Cc ${message.cc}` : message.to}
    />
  )
}

// Inline parts are usually signature images, so only real attachments are listed.
function AttachmentList({ attachments }: { attachments: ICloudAttachment[] }) {
  if (attachments.length === 0) {
    return null
  }
  return (
    <ul aria-label="Attachments" className="grid min-w-0 gap-1.5">
      {attachments.map((attachment, index) => (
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
