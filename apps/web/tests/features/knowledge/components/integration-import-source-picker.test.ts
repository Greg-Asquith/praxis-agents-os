// apps/web/tests/features/knowledge/components/integration-import-source-picker.test.ts

import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { describe, expect, it } from "vitest"

import { integrationResourcesForConnectionQueryOptions } from "@/features/integrations/api/list-resources"
import type {
  IntegrationConnection,
  IntegrationProvider,
  IntegrationResource,
} from "@/features/integrations/types"
import { browseIntegrationSourcesQueryOptions } from "@/features/knowledge/api/browse-integration-sources"
import { IntegrationImportSourcePicker } from "@/features/knowledge/components/integration-import-source-picker"

const provider: IntegrationProvider = {
  auth_modes: ["oauth"],
  capability_flags: [],
  configured: true,
  configured_auth_modes: { oauth: true },
  display_name: "SharePoint",
  knowledge_source_supported: true,
  knowledge_source_resource_types: ["sharepoint_drive"],
  knowledge_source_browse_supported: true,
  oauth_scopes: [],
  oauth_account_name: "Microsoft",
  oauth_access_url: "",
  owner_scope: "user",
  provider_key: "sharepoint",
  required_form_fields: [],
  requires_discovery: true,
  resource_types: ["sharepoint_drive"],
  table_scopes_supported: false,
}

const connection: IntegrationConnection = {
  connected_by_user_id: "user-1",
  created_at: "2026-12-01T10:00:00Z",
  credential: null,
  discovery_in_flight: false,
  duplicate_of_connection_ids: [],
  id: "connection-1",
  label: "Example Organization",
  latest_discovery_run: null,
  owner_scope: "user",
  owner_user_id: "user-1",
  owner_workspace_id: null,
  provider_key: "sharepoint",
  status: "active",
  status_reason: null,
  updated_at: "2026-12-01T10:00:00Z",
}

const library: IntegrationResource = {
  availability: "available",
  connection_id: "connection-1",
  connection_owner_scope: "user",
  display_name: "Team Documents",
  enabled: true,
  external_id: "drive-1",
  first_seen_at: "2026-12-01T10:00:00Z",
  id: "resource-1",
  last_seen_at: "2026-12-01T10:00:00Z",
  metadata: {},
  parent_external_id: null,
  removed_at: null,
  resource_type: "sharepoint_drive",
  writable: false,
}

describe("IntegrationImportSourcePicker", () => {
  it("opens on the folder list with folders, files, hidden items, and more to load", () => {
    const queryClient = new QueryClient()
    queryClient.setQueryData(
      integrationResourcesForConnectionQueryOptions("connection-1").queryKey,
      [library]
    )
    queryClient.setQueryData(
      browseIntegrationSourcesQueryOptions({ integrationResourceId: "resource-1", parent: null })
        .queryKey,
      {
        pageParams: [null],
        pages: [
          {
            hidden_count: 2,
            items: [
              {
                browsable: true,
                external_id: "folder-1",
                importable: false,
                reference: { drive_id: "drive-1", item_id: "folder-1" },
                source_updated_at: null,
                subtitle: null,
                title: "Policies",
                url: "https://example.sharepoint.com/policies",
              },
              {
                browsable: false,
                external_id: "item-1",
                importable: true,
                reference: { drive_id: "drive-1", item_id: "item-1" },
                source_updated_at: null,
                subtitle: null,
                title: "Handbook.docx",
                url: "https://example.sharepoint.com/handbook.docx",
              },
            ],
            next_cursor: "token-1",
          },
        ],
      }
    )

    const html = renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: queryClient },
        createElement(IntegrationImportSourcePicker, {
          connections: [connection],
          errorTitle: "Couldn’t import from SharePoint",
          isPrivate: true,
          onContainerSelected: () => undefined,
          onPendingChange: () => undefined,
          onPreviewLoaded: () => undefined,
          open: true,
          provider,
        })
      )
    )

    expect(html).toContain("Policies")
    expect(html).toContain("Handbook.docx")
    expect(html).toContain("2 items here can’t be imported")
    expect(html).toContain("Load More")
    expect(html.match(/Import Folder/g)).toHaveLength(1)
  })
})
