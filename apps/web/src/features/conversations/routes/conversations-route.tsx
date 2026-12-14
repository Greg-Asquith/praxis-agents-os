// apps/web/src/features/conversations/routes/conversations-route.tsx

import { Suspense, useState } from "react"
import { Link } from "@tanstack/react-router"
import { MessageSquarePlusIcon, MessageSquareTextIcon } from "lucide-react"

import { FilterMenu } from "@/components/ui/filter-menu"
import { SharedConversationList } from "@/features/conversations/components/conversation/shared-conversation-list"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { PageHeader } from "@/components/shell/page-header"
import { Button } from "@/components/ui/button"
import { EmptyState } from "@/components/ui/empty-state"
import { clampPaginationOffset, PaginationControls } from "@/components/ui/pagination-controls"
import { useConversationsQuery } from "@/features/conversations/api/list-conversations"
import { ConversationList } from "@/features/conversations/components/conversation/conversation-list"

export function ConversationsRoute() {
  const { workspace } = useActiveWorkspace()
  const [selectedView, setSelectedView] = useState<"mine" | "archived" | "shared">("mine")
  // A personal workspace has no shared list, so a switch into one falls back to the owner's.
  const view = selectedView === "shared" && workspace.is_personal ? "mine" : selectedView

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        actions={
          <Button render={<Link to="/conversations/new" />}>
            <MessageSquarePlusIcon data-icon="inline-start" />
            New Conversation
          </Button>
        }
        description="Recent workspace threads, approvals, and scheduled agent activity."
        title="Conversations"
      />
      <FilterMenu
        ariaLabel="Which conversations to show"
        className="self-start"
        label="Showing"
        onChange={setSelectedView}
        options={[
          { value: "mine", label: "My Conversations" },
          ...(!workspace.is_personal
            ? [{ value: "shared" as const, label: "Shared with This Workspace" }]
            : []),
          { value: "archived", label: "Archived" },
        ]}
        value={view}
      />
      <Suspense fallback={<p role="status">Loading conversations</p>}>
        {view === "shared" ? (
          <SharedConversationList key={workspace.id} />
        ) : (
          <OwnerConversations key={view} scope={view} />
        )}
      </Suspense>
    </div>
  )
}

function OwnerConversations({ scope }: { scope: "mine" | "archived" }) {
  const [offset, setOffset] = useState(0)
  const { data } = useConversationsQuery({ scope, limit: 100, offset })
  const boundedOffset = clampPaginationOffset(data.total, offset, data.limit)
  if (boundedOffset !== offset) setOffset(boundedOffset)
  if (!data.total) {
    return scope === "archived" ? (
      <EmptyState title="No archived conversations" description="Chats you archive appear here." />
    ) : (
      <ConversationEmptyState />
    )
  }
  return (
    <>
      <ConversationList className="lg:grid-cols-2" conversations={data.conversations} />
      {data.total > data.limit ? (
        <PaginationControls
          ariaLabel="Conversations pagination"
          limit={data.limit}
          offset={data.offset}
          total={data.total}
          onPageChange={setOffset}
        />
      ) : null}
    </>
  )
}

function ConversationEmptyState() {
  return (
    <EmptyState
      description="Start a blank chat, choose an active agent, and the thread will appear here."
      icon={<MessageSquareTextIcon className="size-5" />}
      title="No conversations yet"
    />
  )
}
