// apps/web/src/features/knowledge/components/integration-browse-model.ts

import type {
  KbIntegrationSourceReference,
  KbIntegrationSourceSearchPage,
  KbIntegrationSourceSearchResult,
} from "@/features/knowledge/types"

export type IntegrationBrowseCrumb = {
  reference: KbIntegrationSourceReference
  title: string
}

export type IntegrationBrowseAction =
  | { type: "open"; item: KbIntegrationSourceSearchResult }
  // Depth 0 is the top level; depth n keeps the first n crumbs.
  | { type: "go-to"; depth: number }
  | { type: "reset" }

export function integrationBrowsePathReducer(
  path: IntegrationBrowseCrumb[],
  action: IntegrationBrowseAction
): IntegrationBrowseCrumb[] {
  switch (action.type) {
    case "open":
      return action.item.browsable
        ? [...path, { reference: action.item.reference, title: action.item.title }]
        : path
    case "go-to":
      return path.slice(0, Math.max(action.depth, 0))
    case "reset":
      return []
  }
}

export function integrationBrowseListing(pages: readonly KbIntegrationSourceSearchPage[]): {
  hiddenCount: number
  items: KbIntegrationSourceSearchResult[]
} {
  return {
    hiddenCount: pages.reduce((total, page) => total + page.hidden_count, 0),
    items: pages.flatMap((page) => page.items),
  }
}
