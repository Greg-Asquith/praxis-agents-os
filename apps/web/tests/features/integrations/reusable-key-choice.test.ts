// apps/web/tests/features/integrations/reusable-key-choice.test.ts

import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { describe, expect, it } from "vitest"

import { Dialog } from "@/components/ui/dialog"
import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import { ServiceAccountConnectForm } from "@/features/integrations/components/service-account-connect-dialog"
import type { IntegrationProvider, ReusableKey } from "@/features/integrations/types"

const bigQuery: IntegrationProvider = {
  auth_modes: ["service_account"],
  capability_flags: [],
  configured: true,
  configured_auth_modes: { service_account: true },
  display_name: "BigQuery",
  oauth_scopes: [],
  oauth_account_name: "Google",
  oauth_access_url: "",
  owner_scope: "workspace",
  provider_key: "bigquery",
  required_form_fields: [],
  requires_discovery: true,
  resource_types: ["project"],
  table_scopes_supported: true,
  knowledge_source_supported: false,
  knowledge_source_resource_types: [],
  knowledge_source_browse_supported: false,
}

const agencyKey: ReusableKey = {
  label: "Agency Data",
  principal_label: "agency@example.iam.gserviceaccount.com",
  source_connection_id: "connection-a",
  workspace_name: "Client A",
}

describe("ServiceAccountConnectForm", () => {
  it("leads with a key already added in another workspace", () => {
    const queryClient = new QueryClient()
    queryClient.setQueryData(integrationsQueryKeys.reusableKeys("bigquery"), [agencyKey])
    const html = renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: queryClient },
        createElement(
          Dialog,
          { open: true },
          createElement(ServiceAccountConnectForm, {
            onCancel: () => undefined,
            onConnected: () => undefined,
            provider: bigQuery,
          })
        )
      )
    )

    expect(html).toContain("agency@example.iam.gserviceaccount.com")
    expect(html).toContain("From Client A")
    expect(html.indexOf("Use This Key")).toBeLessThan(html.indexOf("Service Account Key File"))
  })
})
