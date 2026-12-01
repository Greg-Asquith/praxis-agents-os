// apps/web/src/features/conversations/routes/conversations-route.tsx

import { Suspense, useMemo, useState } from "react"
import { Link } from "@tanstack/react-router"
import { MessageSquarePlusIcon, MessageSquareTextIcon } from "lucide-react"

import { FilterMenu } from "@/components/ui/filter-menu"
import { SharedConversationList } from "@/features/conversations/components/conversation/shared-conversation-list"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { PageHeader } from "@/components/shell/page-header"
import { Button } from "@/components/ui/button"
import { EmptyState } from "@/components/ui/empty-state"
import { useConversationsQuery } from "@/features/conversations/api/list-conversations"
import { ConversationList } from "@/features/conversations/components/conversation/conversation-list"
import { sortConversations } from "@/features/conversations/sort"

export function ConversationsRoute() {
  const { workspace } = useActiveWorkspace()
  const { data: conversationsData } = useConversationsQuery({ limit: 100 })
  const conversations = useMemo(
    () => sortConversations(conversationsData.conversations),
    [conversationsData.conversations]
  )
  const hasConversations = conversations.length > 0
  const [view, setView] = useState<"mine" | "shared">("mine")

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        actions={
          hasConversations ? (
            <Button render={<Link to="/conversations/new" />}>
              <MessageSquarePlusIcon data-icon="inline-start" />
              New Conversation
            </Button>
          ) : null
        }
        description="Recent workspace threads, approvals, and scheduled agent activity."
        title="Conversations"
      />

      {!workspace.is_personal ? (
        <FilterMenu
          ariaLabel="Which conversations to show"
          className="self-start"
          label="Showing"
          onChange={setView}
          options={[
            { value: "mine", label: "My Conversations" },
            { value: "shared", label: "Shared with This Workspace" },
          ]}
          value={view}
        />
      ) : null}
      {view === "shared" && !workspace.is_personal ? (
        <Suspense fallback={<p role="status">Loading shared conversations</p>}>
          <SharedConversationList key={workspace.id} />
        </Suspense>
      ) : hasConversations ? (
        <ConversationList
          className="lg:grid-cols-2"
          conversations={conversations}
          selectedConversationId={null}
        />
      ) : (
        <ConversationEmptyState />
      )}
    </div>
  )
}

function ConversationEmptyState() {
  return (
    <EmptyState
      action={
        <Button render={<Link to="/conversations/new" />}>
          <MessageSquarePlusIcon data-icon="inline-start" />
          New Conversation
        </Button>
      }
      description="Start a blank chat, choose an active agent, and the thread will appear here."
      icon={<MessageSquareTextIcon className="size-5" />}
      title="No conversations yet"
    />
  )
}
