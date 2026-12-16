// apps/web/src/integrations/contract.ts

import type { ComponentType, ReactNode, SVGProps } from "react"

import type { ToolApprovalDecisionControls } from "@/components/tool-ui/approval-card"
import type { ToolActivity } from "@/features/conversations/message-parts"
import type { IntegrationProvider } from "@/features/integrations/types"
import type { ToolUi } from "@/features/tools/types"

export { appConfig } from "@/config/app"

export const DEFAULT_CREDENTIAL_LABEL = "API key"

export type { ToolActivity } from "@/features/conversations/message-parts"
export type { ToolUi } from "@/features/tools/types"

export type ToolRowPresenterProps = {
  activity: ToolActivity
  approvalDecision?: ToolApprovalDecisionControls
  compact: boolean
  defaultOpen: boolean
  label?: string
  live: boolean
  providerKey: string | null
  ui?: ToolUi | null
}

export type ToolRowPresenter = {
  /** Opts into replacing the default approve/decline UI for pending tool calls. */
  handlesApprovals?: boolean
  key: string
  matches: (activity: ToolActivity) => boolean
  render: (props: ToolRowPresenterProps) => ReactNode
  /** Draws the request inside a provider's confirmation form, in place of the plain field list. */
  renderVendorSummary?: (activity: ToolActivity) => ReactNode
}

export type ResourceLookupProps = {
  disabled: boolean
  grantedScopes: readonly string[] | null
  onAdd: (address: string) => Promise<boolean>
  selectionChanged: boolean
}

export type IntegrationUiModule = {
  ResourceLookup?: ComponentType<ResourceLookupProps>
  catalogDescription?: string
  ConnectHelp?: ComponentType<{ provider: IntegrationProvider }>
  credentialLabel?: string
  /** Provider mark; also resolves the tool-UI icon token equal to the provider key. */
  Logo: ComponentType<SVGProps<SVGSVGElement>>
  providerKey: string
  /** Marks for tool-UI icon tokens other than the provider key, such as one product of a suite. */
  toolIcons?: Record<string, ComponentType<SVGProps<SVGSVGElement>>>
  toolRowPresenters?: ToolRowPresenter[]
}
