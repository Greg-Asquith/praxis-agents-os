// apps/web/src/integrations/gmail/components/message.tsx

import { use } from "react"
import { useQueryClient } from "@tanstack/react-query"

import { ExternalContent } from "@/components/tool-ui/external-content"
import {
  MessageDetail,
  MessageDetailSkeleton,
  MessageFlags,
  MessagePreviewRow,
} from "@/components/tool-ui/message"
import { prefetchProviderPreview } from "@/components/tool-ui/provider-preview-queries"
import { ToolConversationContext } from "@/components/tool-ui/tool-conversation-context"
import { gmailMessagePreviewQueryOptions } from "@/integrations/gmail/api/message-preview"
import { GmailMessageView } from "@/integrations/gmail/components/message-preview"
import type {
  GmailMessage,
  GmailMessageDetail,
  GmailMessageSummary,
} from "@/integrations/gmail/lib/messages"
import { MailAttachmentList } from "@/integrations/mail-attachment-list"
import { relativeDateTime } from "@/lib/format"

function messageDate(message: GmailMessage): string {
  return message.receivedAt ? relativeDateTime(message.receivedAt) : "Unknown date"
}

export function GmailMessageRow({ message }: { message: GmailMessageSummary }) {
  const queryClient = useQueryClient()
  const conversationId = use(ToolConversationContext)
  return (
    <MessagePreviewRow
      date={messageDate(message)}
      onOpen={prefetchProviderPreview(queryClient, conversationId, (id) =>
        gmailMessagePreviewQueryOptions(id, message.mailboxId, message.messageId)
      )}
      provenance={<MessageFlags hasAttachments={false} unread={message.unread} />}
      sender={message.sender}
      snippet={message.snippet}
      subject={message.subject}
    >
      <GmailMessageView
        mailboxId={message.mailboxId}
        errorFallback={
          <p className="text-muted-foreground py-4 text-center text-sm">
            This message preview is unavailable.
          </p>
        }
        fallback={<MessageDetailSkeleton label="Loading full message…" />}
        messageId={message.messageId}
      />
    </MessagePreviewRow>
  )
}

export function GmailMessageBody({ message }: { message: GmailMessageDetail }) {
  const plainBody = (
    <div className="grid gap-2">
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
          <MailAttachmentList attachments={message.attachments} />
          <GmailMessageView
            mailboxId={message.mailboxId}
            fallback={plainBody}
            messageId={message.messageId}
          />
        </div>
      }
      date={messageDate(message)}
      from={message.sender}
      subject={message.subject}
      to={message.cc ? `${message.to} · Cc ${message.cc}` : message.to}
    />
  )
}
