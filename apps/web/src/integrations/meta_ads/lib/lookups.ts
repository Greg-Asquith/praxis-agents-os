// apps/web/src/integrations/meta_ads/lib/lookups.ts

import { createContext, use } from "react"

import type { GoalAsset } from "@/integrations/meta_ads/lib/goals"

type Lookup = { toolName: string; fieldKey: string }
type AdSetField = "targeting" | GoalAsset

// The tool and field a picker searches through; the server checks the agent has that tool.
type MetaLookups = { adSet: (field: AdSetField) => Lookup; ads: Lookup }

export const ASSET_KINDS: Record<GoalAsset, string> = {
  page: "meta_ads_page",
  pixel: "meta_ads_pixel",
  app: "meta_ads_application",
}

const STEP_LOOKUPS: MetaLookups = {
  adSet: (field) => ({ toolName: "meta_ads_create_ad_set", fieldKey: field }),
  ads: { toolName: "meta_ads_create_ads", fieldKey: "ads" },
}

const LAUNCH = "meta_ads_launch_campaign"
export const LAUNCH_LOOKUPS: MetaLookups = {
  adSet: () => ({ toolName: LAUNCH, fieldKey: "ad_sets" }),
  ads: { toolName: LAUNCH, fieldKey: "ads" },
}

export const MetaLookupContext = createContext<MetaLookups>(STEP_LOOKUPS)

export function useMetaLookups(): MetaLookups {
  return use(MetaLookupContext)
}
