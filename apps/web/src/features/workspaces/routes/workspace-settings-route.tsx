// apps/web/src/features/workspaces/routes/workspace-settings-route.tsx

import type { ReactNode } from "react"
import { useSearch } from "@tanstack/react-router"

import { PageHeader } from "@/components/shell/page-header"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { AuditSettingsPanel } from "@/features/audit/components/audit-settings-panel"
import { BrandKitsPanel } from "@/features/brand-kits/components/brand-kits-panel"
import { ClassifiersSettingsPanel } from "@/features/classifiers/components/classifiers-settings-panel"
import { DefaultContextSettings } from "@/features/integrations/components/default-context-settings"
import { DoNotEmailPanel } from "@/features/email-suppressions/components/do-not-email-panel"
import { ToolSettingsPanel } from "@/features/tools/components/tool-settings-panel"
import { UsageSettingsPanel } from "@/features/usage/components/usage-dashboard-panel"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { InvitationsTable } from "@/features/workspaces/components/invitations-table"
import { MembersTable } from "@/features/workspaces/components/members-table"
import { WorkspaceSettingsForm } from "@/features/workspaces/components/workspace-settings-form"
import { WorkspaceRoleBadge } from "@/features/workspaces/components/workspace-role-badge"
import { canEditWorkspace, canManageWorkspace } from "@/features/workspaces/permissions"
import type { WorkspaceSettingsTab } from "@/features/workspaces/search"

type SettingsTab = {
  value: WorkspaceSettingsTab
  label: string
  visible: boolean
  content: ReactNode
}

export function WorkspaceSettingsRoute() {
  const { workspace } = useActiveWorkspace()
  const canManage = canManageWorkspace(workspace.current_user_role)
  const canEdit = canEditWorkspace(workspace.current_user_role)
  const { tab } = useSearch({ from: "/app/workspace-settings" })

  const tabs: SettingsTab[] = [
    { value: "details", label: "Details", visible: true, content: <WorkspaceSettingsForm /> },
    { value: "members", label: "Members", visible: true, content: <MembersTable /> },
    {
      value: "invitations",
      label: "Invitations",
      visible: canManage,
      content: <InvitationsTable />,
    },
    {
      value: "default-context",
      label: "Default Context",
      visible: true,
      content: <DefaultContextSettings />,
    },
    { value: "brand-kits", label: "Brand Kits", visible: true, content: <BrandKitsPanel /> },
    { value: "tools", label: "Tools", visible: canManage, content: <ToolSettingsPanel /> },
    {
      value: "classifiers",
      label: "Classifiers",
      visible: canManage,
      content: <ClassifiersSettingsPanel />,
    },
    {
      value: "do-not-email",
      label: "Do Not Email",
      visible: canEdit,
      content: <DoNotEmailPanel canRemove={canManage} />,
    },
    { value: "usage", label: "AI Usage", visible: canManage, content: <UsageSettingsPanel /> },
    { value: "audit", label: "Audit Log", visible: canManage, content: <AuditSettingsPanel /> },
  ]
  const visibleTabs = tabs.filter((item) => item.visible)
  // A tab this role can't open falls back to Details.
  const initialTab = visibleTabs.some((item) => item.value === tab) ? tab : "details"

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        actions={<WorkspaceRoleBadge role={workspace.current_user_role} />}
        description="Manage workspace details, members, default context, Brand Kits, tools, reusable classifiers, who agents can email, usage, and audit history."
        title="Workspace Settings"
      />

      <Tabs defaultValue={initialTab}>
        <TabsList
          className="max-w-full justify-start overflow-x-auto overflow-y-hidden"
          variant="line"
        >
          {visibleTabs.map((item) => (
            <TabsTrigger key={item.value} value={item.value}>
              {item.label}
            </TabsTrigger>
          ))}
        </TabsList>
        {visibleTabs.map((item) => (
          <TabsContent key={item.value} value={item.value}>
            {item.content}
          </TabsContent>
        ))}
      </Tabs>
    </div>
  )
}
