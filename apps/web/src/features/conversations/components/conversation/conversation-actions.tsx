// apps/web/src/features/conversations/components/conversation/conversation-actions.tsx

import { appConfig } from "@/config/app"
import { useState, type ReactNode } from "react"
import {
  ArchiveIcon,
  ArchiveRestoreIcon,
  EllipsisIcon,
  PinIcon,
  PinOffIcon,
  Trash2Icon,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import { ConfirmDialog } from "@/components/ui/confirm-dialog"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useDeleteConversation } from "@/features/conversations/api/delete-conversation"
import { usePinnedConversations } from "@/features/conversations/api/list-pinned-conversations"
import { useUpdateArchive } from "@/features/conversations/api/update-archive"
import { useUpdatePin } from "@/features/conversations/api/update-pin"
import type { ConversationDetail } from "@/features/conversations/types"
import { ApiError, getErrorMessage } from "@/lib/api/errors"

const activeRunNotice =
  "An agent is working on this chat or waiting for approval. Finish or stop the run before deleting it."

type ConversationActionProps = {
  conversation: ConversationDetail
  running?: boolean | undefined
}

export function ConversationActionTrigger({ conversation }: ConversationActionProps) {
  if (conversation.source === "delegated") return null
  return (
    <DropdownMenuTrigger
      data-conversation-id={conversation.id}
      render={
        <Button
          aria-label={`Actions for ${conversation.title ?? "Untitled conversation"}`}
          size="icon-xs"
          variant="ghost"
        />
      }
    >
      <EllipsisIcon />
    </DropdownMenuTrigger>
  )
}

export function ConversationActions({ conversation, running }: ConversationActionProps) {
  if (conversation.source === "delegated") return null
  return (
    <DropdownMenu>
      <ConversationActionTrigger conversation={conversation} />
      <ConversationMenuContent conversation={conversation} running={running} />
    </DropdownMenu>
  )
}

export function ConversationListActions({
  conversations,
  children,
}: {
  conversations: ConversationDetail[]
  children: ReactNode
}) {
  const [id, setId] = useState<string>()
  const selected = conversations.find((chat) => chat.id === id)
  return (
    <DropdownMenu
      onOpenChange={(open, details) => {
        if (open) setId(details.trigger?.getAttribute("data-conversation-id") ?? undefined)
      }}
    >
      {children}
      {selected ? <ConversationMenuContent key={selected.id} conversation={selected} /> : null}
    </DropdownMenu>
  )
}

export function ConversationMenuContent({
  conversation,
  running = conversation.access !== "viewer" && Boolean(conversation.active_run_id),
  sidebar = false,
}: ConversationActionProps & { sidebar?: boolean }) {
  const pinned = usePinnedConversations().has(conversation.id)
  const pin = useUpdatePin()
  const archive = useUpdateArchive(conversation.id)
  const remove = useDeleteConversation(conversation.id)
  const [confirm, setConfirm] = useState(false)
  const owner = conversation.access !== "viewer"
  const archived = owner && conversation.status === "archived"
  const title = conversation.title ?? "Untitled conversation"
  const error = pin.error ?? archive.error ?? remove.error
  const pending = pin.isPending || archive.isPending || remove.isPending

  return (
    <>
      <DropdownMenuContent
        align={sidebar ? "start" : "end"}
        side={sidebar ? "right" : "bottom"}
        className="min-w-48 rounded-xl"
        aria-label={`Actions for ${title}`}
      >
        {!archived ? (
          <DropdownMenuItem
            disabled={pending}
            onClick={() => {
              pin.mutate({ conversationId: conversation.id, pinned: !pinned })
            }}
          >
            {pinned ? <PinOffIcon /> : <PinIcon />}
            {pinned ? "Unpin" : "Pin"}
          </DropdownMenuItem>
        ) : null}
        {owner ? (
          <>
            <DropdownMenuItem
              disabled={pending}
              onClick={() => {
                archive.mutate(!archived)
              }}
            >
              {archived ? <ArchiveRestoreIcon /> : <ArchiveIcon />}
              {archived ? "Restore" : "Archive"}
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              disabled={pending || running}
              onClick={() => {
                setConfirm(true)
              }}
              variant="destructive"
            >
              <Trash2Icon />
              Delete
            </DropdownMenuItem>
            {running ? (
              <p className="text-muted-foreground max-w-60 px-2 py-1 text-xs">{activeRunNotice}</p>
            ) : null}
          </>
        ) : null}
      </DropdownMenuContent>
      {confirm ? (
        <ConfirmDialog
          confirmLabel="Delete"
          confirmPendingLabel="Deleting"
          description={`You and anyone you shared this chat with will lose access. ${appConfig.shortName} keeps the stored data.`}
          isPending={remove.isPending}
          onConfirm={() => {
            remove.mutate(undefined, {
              onSettled: () => {
                setConfirm(false)
              },
            })
          }}
          onOpenChange={setConfirm}
          open
          title={`Delete "${title}"?`}
        />
      ) : null}
      {error ? (
        <ConversationActionError
          error={error}
          onDismiss={() => {
            pin.reset()
            archive.reset()
            remove.reset()
          }}
        />
      ) : null}
    </>
  )
}

export function ConversationActionError({
  error,
  onDismiss,
}: {
  error: unknown
  onDismiss: () => void
}) {
  return (
    <Dialog open onOpenChange={onDismiss}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Could not update the conversation</DialogTitle>
          <DialogDescription>
            {error instanceof ApiError && error.status === 409
              ? activeRunNotice
              : getErrorMessage(error)}
          </DialogDescription>
        </DialogHeader>
      </DialogContent>
    </Dialog>
  )
}
