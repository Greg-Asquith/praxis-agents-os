// apps/web/src/components/shell/app-shell.tsx

import { useCallback, type ReactNode } from "react"
import { useNavigate, useRouterState } from "@tanstack/react-router"
import { useSuspenseQueries, useSuspenseQuery } from "@tanstack/react-query"

import { AppBreadcrumbs } from "@/components/shell/app-breadcrumbs"
import { MobileMenu } from "@/components/shell/mobile-menu"
import { PrimaryNavigation } from "@/components/shell/primary-navigation"
import { SidebarConversations } from "@/components/shell/sidebar-conversations"
import { SidebarFooter } from "@/components/shell/sidebar-footer"
import { SidebarHeader } from "@/components/shell/sidebar-header"
import { WorkspaceSwitcher } from "@/components/shell/workspace-switcher"
import { shouldRedirectHomeForWorkspaceSwitch } from "@/components/shell/workspace-switch-navigation"
import { currentUserQueryOptions } from "@/features/auth/api/get-current-user"
import { useLogoutMutation } from "@/features/auth/api/logout"
import { conversationsQueryOptions } from "@/features/conversations/api/list-conversations"
import { pinnedConversationsQueryOptions } from "@/features/conversations/api/list-pinned-conversations"
import { NotificationBell } from "@/features/notifications/components/notification-bell"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { cn } from "@/lib/utils"

// An artifact at full size reaches the edges of the main area.
const FULL_SIZE_ARTIFACT_PATH = /^\/artifacts\/[^/]+\/view\/?$/

export function AppShell({ children }: { children: ReactNode }) {
  const navigate = useNavigate()
  const location = useRouterState({
    select: (state) => state.location,
  })
  const pathname = location.pathname
  const shouldRedirectForWorkspaceSwitch = shouldRedirectHomeForWorkspaceSwitch(
    pathname,
    location.search
  )
  const { data: user } = useSuspenseQuery(currentUserQueryOptions())
  const logoutMutation = useLogoutMutation()
  const { workspace, workspaces, setWorkspaceBySlug } = useActiveWorkspace()
  const [{ data: conversationsData }, { data: pins }] = useSuspenseQueries({
    queries: [
      conversationsQueryOptions({
        limit: 50,
        scope: !workspace.is_personal && workspace.conversations_shared_by_default ? "all" : "mine",
      }),
      pinnedConversationsQueryOptions(),
    ],
  })

  const signOut = useCallback(() => {
    logoutMutation.mutate(undefined, {
      onSettled: () => {
        window.location.replace("/login")
      },
    })
  }, [logoutMutation])

  const switchWorkspace = useCallback(
    (slug: string) => {
      if (slug === workspace.slug) {
        return
      }

      if (shouldRedirectForWorkspaceSwitch) {
        void navigate({ to: "/", replace: true }).then(() => {
          setWorkspaceBySlug(slug)
        })
        return
      }

      setWorkspaceBySlug(slug)
    },
    [navigate, setWorkspaceBySlug, shouldRedirectForWorkspaceSwitch, workspace.slug]
  )

  return (
    <div className="bg-sidebar text-foreground h-dvh overflow-hidden md:grid md:grid-cols-[280px_minmax(0,1fr)]">
      <aside className="bg-sidebar text-sidebar-foreground hidden h-dvh min-h-0 md:flex md:flex-col">
        <SidebarHeader />

        <div className="flex min-h-0 flex-1 flex-col gap-4 border-t px-3 py-4">
          <PrimaryNavigation pathname={pathname} workspaceRole={workspace.current_user_role} />
          <SidebarConversations
            conversations={conversationsData.conversations}
            pathname={pathname}
          />
        </div>

        <SidebarFooter user={user} onSignOut={signOut} />
      </aside>

      <div className="flex h-dvh min-h-0 min-w-0 flex-col p-0 md:pl-0">
        <div className="bg-background border-border flex min-h-0 flex-1 flex-col overflow-hidden rounded-none border-0 md:border">
          <header className="flex h-16 shrink-0 items-center gap-3 border-b px-4">
            <div className="flex min-w-0 flex-1 items-center gap-3">
              <MobileMenu
                conversations={conversationsData.conversations}
                onSignOut={signOut}
                pathname={pathname}
                setWorkspaceBySlug={switchWorkspace}
                user={user}
                workspace={workspace}
                workspaces={workspaces}
              />
              <AppBreadcrumbs
                conversations={[...pins.values(), ...conversationsData.conversations]}
                pathname={pathname}
                search={location.search}
              />
            </div>
            <NotificationBell />
            <div className="hidden shrink-0 md:block">
              <WorkspaceSwitcher
                setWorkspaceBySlug={switchWorkspace}
                workspace={workspace}
                workspaces={workspaces}
              />
            </div>
          </header>
          <main
            key={workspace.slug}
            className={cn(
              "relative min-h-0 min-w-0 flex-1",
              pathname.startsWith("/conversations/") ||
                pathname.startsWith("/shared-chats/") ||
                FULL_SIZE_ARTIFACT_PATH.test(pathname)
                ? "overflow-hidden"
                : "overflow-y-auto px-6 py-5 md:px-8 md:py-6"
            )}
          >
            {children}
          </main>
        </div>
      </div>
    </div>
  )
}
