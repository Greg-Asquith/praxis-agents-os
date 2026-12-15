// apps/web/tests/integrations/meta-ads/read-fixtures.ts

export function accountData(overrides: Record<string, unknown> = {}) {
  return {
    name: "Shop account",
    status: "Active",
    disable_reason: null,
    currency: "EUR",
    timezone_name: "Europe/Paris",
    amount_spent: "125.50",
    spend_cap: "1000",
    spend_cap_remaining: "874.50",
    balance: "10",
    min_daily_budget: "1",
    min_campaign_spend_limit: "100",
    ...overrides,
  }
}
export function objectRow(overrides: Record<string, unknown> = {}) {
  return {
    id: "101",
    name: "Summer campaign",
    status: "PAUSED",
    effective_status: "PAUSED",
    objective: "OUTCOME_SALES",
    optimization_goal: null,
    bid_strategy: "LOWEST_COST_WITHOUT_CAP",
    start_time: "2026-09-01T00:00:00+00:00",
    end_time: null,
    campaign_id: null,
    adset_id: null,
    budget: { kind: "daily", amount: "15.50", remaining: "100" },
    bid_amount: null,
    ...overrides,
  }
}
export function objectsData(overrides: Record<string, unknown> = {}) {
  return {
    object_type: "campaign",
    objects: [objectRow()],
    object_count: 1,
    truncated: false,
    currency: "EUR",
    ...overrides,
  }
}
export function detailsData(overrides: Record<string, unknown> = {}) {
  return {
    object_type: "adset",
    objects: [
      {
        settings: objectRow({ id: "201", name: "Football fans", campaign_id: "101" }),
        created_time: null,
        updated_time: null,
        targeting: {
          locations: [{ kind: "country", key: "GB", name: null }],
          age_min: 25,
          age_max: "65+",
          genders: null,
          detailed: [
            [{ kind: "interest", key: "1", name: "Football" }],
            [{ kind: "interest", key: "2", name: "Running" }],
          ],
          placements: null,
          other_settings: [{ setting: "user_os", value: '["iOS"]' }],
        },
        creative: null,
        preview_url: null,
      },
    ],
    not_found: ["999"],
    currency: "GBP",
    ...overrides,
  }
}
export function conversionRow(overrides: Record<string, unknown> = {}) {
  const id = typeof overrides["id"] === "string" ? overrides["id"] : "901"
  return {
    kind: "custom_conversion",
    action_type: `offsite_conversion.custom.${id}`,
    id,
    name: "Qualified lead",
    description: "A completed enquiry",
    is_archived: false,
    is_unavailable: false,
    recent_conversions: 4,
    ...overrides,
  }
}
export function customEventRow(name: string, overrides: Record<string, unknown> = {}) {
  return {
    kind: "custom_event",
    action_type: `offsite_conversion.fb_pixel_custom.${name}`,
    id: null,
    name,
    description: null,
    is_archived: null,
    is_unavailable: null,
    recent_conversions: 9,
    ...overrides,
  }
}
export function conversionsData(overrides: Record<string, unknown> = {}) {
  return {
    conversions: [conversionRow(), customEventRow("Menu View")],
    conversion_count: 2,
    truncated: false,
    notes: [],
    recent_since: "2026-07-03",
    recent_until: "2026-09-30",
    ...overrides,
  }
}
export function customAction(overrides: Record<string, unknown> = {}) {
  return {
    action_type: "offsite_conversion.custom.901",
    custom_conversion_id: "901",
    custom_conversion_name: "Qualified lead",
    value: 3,
    windows: { "1d_click": 2 },
    breakdowns: { action_device: "mobile" },
    ...overrides,
  }
}
export function activityRow(overrides: Record<string, unknown> = {}) {
  return {
    event_time: "2026-09-10T09:00:00+00:00",
    event_type: "update_ad_set_budget",
    translated_event_type: "Ad set budget updated",
    object_type: "ADSET",
    object_id: "201",
    object_name: "Summer ad set",
    actor_name: "Dana",
    old_value: "1000",
    new_value: "2500",
    ...overrides,
  }
}
export function activitiesData(overrides: Record<string, unknown> = {}) {
  return {
    events: [activityRow()],
    event_count: 1,
    truncated: false,
    window_note: null,
    timezone_name: "Europe/Paris",
    ...overrides,
  }
}

export function deliveryData(overrides: Record<string, unknown> = {}) {
  return {
    account_problems: [],
    objects: [
      {
        level: "ad",
        id: "301",
        name: "Summer ad",
        status: "ACTIVE",
        effective_status: "DISAPPROVED",
        campaign_id: "101",
        adset_id: "201",
        problems: [
          {
            kind: "rejected",
            severity: "blocks",
            explanation: "Meta rejected this ad in review, so it doesn't deliver.",
            fix: "Change the text, image, or link so the ad meets the policy.",
            fix_tool: "meta_ads_update_ads",
            meta_text: ["Unsupported claims: Text makes a claim."],
          },
        ],
      },
    ],
    object_count: 1,
    problem_count: 1,
    truncated: false,
    ...overrides,
  }
}

export function recommendationsData(overrides: Record<string, unknown> = {}) {
  return {
    opportunity_score: 72,
    score_history: [
      { date: "2026-12-13", score: 68 },
      { date: "2026-12-14", score: 72 },
    ],
    recommendations: [
      {
        type: "SCALE_GOOD_CAMPAIGN",
        title: "Raise the budget of a campaign that performs well",
        stage: "mid_flight_recommendation",
        route: "update_budgets",
        tool: "meta_ads_update_budgets",
        objects: [{ level: "campaign", id: "101", name: "Summer sale", campaign_id: null }],
        target_ids: ["101"],
        score_points: 12,
        lift: {
          node: "praxis_untrusted",
          source_kind: "meta_recommendation",
          source_ref: "sig-1",
          content: "Up to 9% lower cost per result",
        },
        body: null,
        ads_manager_url: null,
        recommended_at: "2026-12-14T09:00:00+00:00",
      },
    ],
    recommendation_count: 1,
    truncated: false,
    ...overrides,
  }
}

export function assetsData(overrides: Record<string, unknown> = {}) {
  const reference = { version: 1, label: "Acme", account_id: "111", scope_label: "Shop account" }
  return {
    pages: [{ ...reference, entity_kind: "meta_ads_page", page_id: "41" }],
    instagram_accounts: [],
    images: [
      {
        ...reference,
        entity_kind: "meta_ads_media",
        label: "Spring hero",
        media_type: "image",
        image_hash: "abc123",
        width: 1080,
        height: 1350,
      },
    ],
    videos: [],
    posts: [],
    pixels: [],
    apps: [],
    audiences: [
      {
        ...reference,
        entity_kind: "meta_ads_audience",
        label: "Buyers 1%",
        description: "Lookalike audience",
        audience_id: "44",
        subtype: "lookalike",
        size_lower_bound: 1200000,
        size_upper_bound: 1400000,
      },
    ],
    dsa_suggestions: ["Acme Ltd"],
    truncated: [],
    notes: [],
    ...overrides,
  }
}

export function targetingSearchData(overrides: Record<string, unknown> = {}) {
  return {
    options: [
      {
        kind: "interest",
        key: "6003",
        name: "Running",
        description: "Interests > Fitness and wellness",
        audience_size_range: { lower: 410000000, upper: 482000000 },
        country_code: null,
        region: null,
        category: null,
      },
    ],
    truncated: false,
    ...overrides,
  }
}

export function audienceEstimateData(overrides: Record<string, unknown> = {}) {
  return { users_lower_bound: 1200000, users_upper_bound: 1400000, notes: [], ...overrides }
}
