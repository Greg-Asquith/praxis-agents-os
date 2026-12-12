// apps/web/src/components/shell/sidebar-conversations.tsx

import { memo, useState } from "react"
import { Link } from "@tanstack/react-router"
import {
  EllipsisIcon,
  MessageSquarePlusIcon,
  MessageSquareTextIcon,
  PinIcon,
  ShieldAlertIcon,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import { ContextMenu, ContextMenuTrigger } from "@/components/ui/context-menu"
import { microLabelClass } from "@/components/ui/stat"
import { usePinnedConversations } from "@/features/conversations/api/list-pinned-conversations"
import { useUpdatePin } from "@/features/conversations/api/update-pin"
import {
  ConversationActionError,
  ConversationMenuContent,
} from "@/features/conversations/components/conversation/conversation-actions"
import { conversationAgentLabel } from "@/features/conversations/format"
import type { ConversationDetail } from "@/features/conversations/types"
import { formatCompactDate, formatDateTime } from "@/lib/format"
import { cn } from "@/lib/utils"

type SidebarConversationsProps = {
  conversations: ConversationDetail[]
  pathname: string
}

export function SidebarConversations({ conversations, pathname }: SidebarConversationsProps) {
  const selectedConversationId = getSelectedConversationId(pathname)
  const pins = usePinnedConversations()
  const pin = useUpdatePin()
  const [menuId, setMenuId] = useState<string>()
  const [menuOpen, setMenuOpen] = useState(false)
  const selected = menuId
    ? (pins.get(menuId) ?? conversations.find((chat) => chat.id === menuId))
    : undefined
  const recent = conversations.filter((conversation) => !pins.has(conversation.id))
  const row = (conversation: ConversationDetail) => (
    <ConversationRow
      key={conversation.id}
      conversation={conversation}
      isSelected={conversation.id === selectedConversationId}
      menuOpen={menuOpen && menuId === conversation.id}
      pinned={pins.has(conversation.id)}
      pinPending={pin.isPending && pin.variables.conversationId === conversation.id}
      onPin={pin.mutate}
    />
  )

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-2" aria-labelledby="sidebar-conversations">
      <div className="flex shrink-0 items-center justify-between gap-2 px-1">
        <h2 id="sidebar-conversations" className={microLabelClass}>
          Conversations
        </h2>
        <Button
          aria-label="New Conversation"
          nativeButton={false}
          size="icon-xs"
          variant="ghost"
          render={<Link to="/conversations/new" />}
        >
          <MessageSquarePlusIcon />
        </Button>
      </div>

      <ContextMenu
        onOpenChange={(open, details) => {
          if (open) {
            const target = details.event.target
            const id =
              target instanceof Element
                ? target
                    .closest<HTMLElement>("[data-conversation-id]")
                    ?.getAttribute("data-conversation-id")
                : undefined
            if (!id) {
              details.cancel()
              return
            }
            setMenuId(id)
          }
          setMenuOpen(open)
        }}
      >
        <ContextMenuTrigger className="-mr-3 min-h-0 flex-1 overflow-y-auto pr-3">
          {pins.size > 0 ? (
            <>
              <h3 className={cn(microLabelClass, "px-2 py-1")}>Pinned</h3>
              <div className="flex flex-col gap-0.5">{Array.from(pins.values(), row)}</div>
              {recent.length > 0 ? (
                <h3 className={cn(microLabelClass, "mt-2 px-2 py-1")}>Recent</h3>
              ) : null}
            </>
          ) : null}
          {recent.length > 0 ? (
            <div className="flex flex-col gap-0.5">{recent.map(row)}</div>
          ) : pins.size === 0 ? (
            <p className="text-muted-foreground flex h-8 items-center gap-2 px-2 text-xs">
              <MessageSquareTextIcon className="size-3.5" />
              No recent conversations
            </p>
          ) : null}
        </ContextMenuTrigger>
        {selected ? (
          <ConversationMenuContent key={selected.id} conversation={selected} sidebar />
        ) : null}
      </ContextMenu>
      {pin.error ? <ConversationActionError error={pin.error} onDismiss={pin.reset} /> : null}
    </section>
  )
}

function showMenu(target: HTMLElement) {
  const rect = target.getBoundingClientRect()
  target.dispatchEvent(
    new MouseEvent("contextmenu", {
      bubbles: true,
      cancelable: true,
      clientX: rect.left,
      clientY: rect.bottom,
    })
  )
}

const ConversationRow = memo(function ConversationRow({
  conversation,
  isSelected,
  menuOpen,
  pinned,
  pinPending,
  onPin,
}: {
  conversation: ConversationDetail
  isSelected: boolean
  menuOpen: boolean
  pinned: boolean
  pinPending: boolean
  onPin: (update: { conversationId: string; pinned: boolean }) => void
}) {
  const lastActivityAt = conversation.last_message_at ?? conversation.updated_at
  const title = conversation.title ?? "Untitled conversation"

  const link = (
    <Link
      to={
        conversation.access === "viewer"
          ? "/shared-chats/$workspaceId/$conversationId"
          : "/conversations/$conversationId"
      }
      params={{ conversationId: conversation.id, workspaceId: conversation.workspace_id }}
      onKeyDown={(event) => {
        if (conversation.source === "delegated") return
        if (event.key !== "ContextMenu" && !(event.shiftKey && event.key === "F10")) return
        event.preventDefault()
        showMenu(event.currentTarget)
      }}
      aria-current={isSelected ? "page" : undefined}
      className={cn(
        "hover:bg-sidebar-accent hover:text-sidebar-accent-foreground flex min-w-0 items-start gap-2 rounded-lg px-2 py-2 text-left",
        isSelected && "bg-sidebar-accent text-sidebar-accent-foreground"
      )}
    >
      <span className="min-w-0 flex-1">
        <span className="flex min-w-0 items-center gap-1">
          <span className="flex shrink-0 items-center gap-1 empty:hidden">
            {conversation.access !== "viewer" && conversation.needs_approval && (
              <span aria-label="Needs approval" title="Needs approval">
                <ShieldAlertIcon className="text-warning size-3.5" />
              </span>
            )}
            {conversation.access !== "viewer" && conversation.unread && (
              <span aria-label="Unread" title="Unread">
                <span aria-hidden className="bg-primary block size-2 rounded-full" />
              </span>
            )}
          </span>
          <span className="min-w-0 flex-1 overflow-hidden mask-r-from-[calc(100%-1rem)] text-sm whitespace-nowrap">
            {title}
          </span>
        </span>
        <span className="flex min-w-0 items-center gap-2">
          <span className="text-muted-foreground min-w-0 flex-1 truncate text-xs">
            {conversation.access === "viewer"
              ? (conversation.owner_name ?? "Shared with your workspace")
              : conversationAgentLabel(conversation)}
          </span>
          <span
            className="text-muted-foreground shrink-0 text-xs whitespace-nowrap"
            title={formatDateTime(lastActivityAt)}
          >
            {formatCompactDate(lastActivityAt)}
          </span>
        </span>
      </span>
    </Link>
  )

  if (conversation.source === "delegated") return link
  return (
    <div
      data-conversation-id={conversation.id}
      className={cn(
        "group/chat hover:bg-sidebar-accent focus-within:bg-sidebar-accent relative min-w-0 rounded-lg",
        menuOpen && "bg-sidebar-accent"
      )}
    >
      {link}
      <div
        className={cn(
          "bg-sidebar-accent text-muted-foreground before:to-sidebar-accent [&_button:hover]:text-sidebar-accent-foreground absolute top-1.5 right-1 flex items-center gap-0.5 before:pointer-events-none before:absolute before:inset-y-0 before:right-full before:w-6 before:bg-linear-to-r before:from-transparent",
          !menuOpen &&
            "pointer-events-none opacity-0 group-focus-within/chat:pointer-events-auto group-focus-within/chat:opacity-100 group-hover/chat:pointer-events-auto group-hover/chat:opacity-100"
        )}
      >
        <Button
          aria-label={`${pinned ? "Unpin" : "Pin"} ${title}`}
          aria-pressed={pinned}
          disabled={pinPending}
          onClick={() => {
            onPin({ conversationId: conversation.id, pinned: !pinned })
          }}
          size="icon-xs"
          title={pinned ? "Unpin" : "Pin"}
          variant="ghost"
        >
          <PinIcon className={pinned ? "fill-current" : undefined} />
        </Button>
        <Button
          aria-label={`Actions for ${title}`}
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          onClick={(event) => {
            showMenu(event.currentTarget)
          }}
          size="icon-xs"
          variant="ghost"
        >
          <EllipsisIcon />
        </Button>
      </div>
    </div>
  )
})

function getSelectedConversationId(pathname: string) {
  if (pathname.startsWith("/shared-chats/")) {
    return pathname.split("/")[3] ?? null
  }
  const [, maybeConversationId] = pathname.split("/conversations/")
  if (!maybeConversationId || maybeConversationId === "new") {
    return null
  }

  return maybeConversationId.split("/")[0] ?? null
}
