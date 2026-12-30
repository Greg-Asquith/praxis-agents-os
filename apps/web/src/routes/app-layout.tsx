// apps/web/src/routes/app-layout.tsx

import { Suspense } from "react"
import { Outlet } from "@tanstack/react-router"

import { AppShell } from "@/components/shell/app-shell"
import { ArtifactActionHost } from "@/features/conversations/components/artifact-run/artifact-action-host"
import { ActiveWorkspaceProvider } from "@/features/workspaces/components/active-workspace-provider"
import { AppLayoutFallback } from "@/routes/app-layout-fallback"

export function AppLayoutRoute() {
  return (
    <Suspense fallback={<AppLayoutFallback />}>
      <ActiveWorkspaceProvider>
        {/* Above every page, so one change at a time holds across the app. */}
        <ArtifactActionHost>
          <AppShell>
            <Outlet />
          </AppShell>
        </ArtifactActionHost>
      </ActiveWorkspaceProvider>
    </Suspense>
  )
}
