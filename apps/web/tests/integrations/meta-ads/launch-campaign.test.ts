// apps/web/tests/integrations/meta-ads/launch-campaign.test.ts

import { describe, expect, it } from "vitest"

import { adRows } from "@/integrations/meta_ads/lib/create-ads-checks"
import { setAdSets } from "@/integrations/meta_ads/lib/create-ads-edits"
import {
  accessCheck,
  adSetEdit,
  adsEdit,
  launchProblem,
  launchProblems,
  parseLaunchArgs,
  spendLine,
  type LaunchArgs,
} from "@/integrations/meta_ads/lib/launch-model"
import { launchNext, parseLaunchResult } from "@/integrations/meta_ads/lib/launch-result"
import { adSetRows, failedRows, launchRows } from "@/integrations/meta_ads/lib/launch-rows"
import { metaAdsLaunchCampaignPresenter } from "@/integrations/meta_ads/presenters/launch-campaign"
import { APPROVE_DISABLED, props, render } from "./presenter-harness"

const page = {
  version: 1,
  entity_kind: "meta_ads_page",
  account_id: "123",
  page_id: "11",
  label: "Acme",
}
const image = {
  version: 1,
  entity_kind: "meta_ads_media",
  account_id: "123",
  media_type: "image",
  image_hash: "abc",
  label: "hero.jpg",
}
const eu = { applies: false, default_payer: null, default_beneficiary: null }

function adSet(key: string, name: string, budget: Record<string, unknown> | null) {
  return {
    key,
    name,
    goal: "link_clicks",
    page,
    budget,
    targeting: { locations: [{ kind: "country", key: "GB", name: "United Kingdom" }] },
  }
}

function ad(name: string, keys: string[]) {
  return {
    name,
    ad_set_keys: keys,
    format: "image",
    primary_text: "Spring sale on now",
    headline: "20% off",
    media: image,
  }
}

function display(overrides: Record<string, unknown> = {}) {
  return {
    campaign: {
      name: "Spring Sale",
      objective: "traffic",
      budget: { mode: "ad_set", share_between_ad_sets: false },
    },
    ad_sets: [
      adSet("uk", "UK prospecting", { kind: "daily", amount: "45" }),
      adSet("ie", "Ireland prospecting", { kind: "daily", amount: "75" }),
    ],
    ads: [ad("Spring", ["uk", "ie"])],
    page,
    link: "https://example.com/spring",
    _account: { account_id: "123", resource_id: "r" },
    _account_name: "Acme UK",
    _currency: "GBP",
    _timezone: "Europe/London",
    _minimum: "5",
    _minimum_spend_limit: null,
    _ad_set_accounts: {
      uk: { minimum: "1", minimum_goal: "link_clicks", eu },
      ie: { minimum: "1", minimum_goal: "link_clicks", eu },
    },
    _media: { "image:abc": { ...image, width: 1080, height: 1080 } },
    _posts: {},
    _files: [],
    _automatic_change_catalogue: [],
    _buttons: { website: ["LEARN_MORE"], app: ["INSTALL_MOBILE_APP"] },
    ...overrides,
  }
}

function parsed(overrides: Record<string, unknown> = {}): LaunchArgs {
  const args = parseLaunchArgs(display(overrides))
  if (!args) throw new Error("fixture didn't parse")
  return args
}

function activity(kind: "approval" | "result", args: Record<string, unknown>, result?: unknown) {
  return {
    id: "l1",
    kind,
    name: "meta_ads_launch_campaign",
    status: kind === "approval" ? ("awaiting_approval" as const) : ("completed" as const),
    args,
    ...(result === undefined ? {} : { result }),
  }
}

function launchedObject(extra: Record<string, unknown>) {
  return { verified: true, error_code: null, message: null, ...extra }
}

function launchData(overrides: Record<string, unknown> = {}) {
  return {
    account_id: "123",
    currency: "GBP",
    state: "partial",
    message: "Partly built.",
    campaign: launchedObject({
      name: "Spring Sale",
      objective: "traffic",
      outcome: "created",
      campaign_id: "9",
      effective_status: "PAUSED",
      status: "PAUSED",
      campaign: null,
    }),
    ad_sets: [
      launchedObject({
        key: "uk",
        name: "UK prospecting",
        campaign_id: "9",
        goal: "link_clicks",
        outcome: "failed",
        adset_id: null,
        effective_status: null,
        ad_set: null,
        status: null,
        message: "Budget too low.",
      }),
    ],
    ads: [
      launchedObject({
        ad_set_key: "uk",
        adset_id: null,
        design_index: 0,
        name: "Spring",
        adset_name: "UK prospecting",
        format: "image",
        requested_status: "paused",
        status: null,
        outcome: "failed",
        ad_id: null,
        creative_id: null,
        effective_status: null,
        review: "unknown",
        review_reasons: [],
        unexpected_changes: [],
        preview_url: null,
      }),
    ],
    uploads: [],
    automatic_changes: [],
    created_off_for_ai: false,
    ...overrides,
  }
}

describe("Meta Ads launch model", () => {
  it("adds up ad set budgets, and uses the campaign's own budget when it has one", () => {
    expect(spendLine(parsed())).toMatch(/120.*a day in total.*75%.*7 times/)

    const campaignBudget = {
      campaign: {
        name: "Spring Sale",
        objective: "traffic",
        budget: { mode: "campaign_daily", amount: "90" },
      },
      ad_sets: [adSet("uk", "UK prospecting", null), adSet("ie", "Ireland prospecting", null)],
    }
    expect(spendLine(parsed(campaignBudget))).toMatch(/90.*a day in total/)
  })

  it("reads a campaign budget without a mode as the daily budget the build sends", () => {
    const args = parsed({
      campaign: { name: "Spring Sale", objective: "traffic", budget: { amount: "60" } },
      ad_sets: [adSet("uk", "UK prospecting", null), adSet("ie", "Ireland prospecting", null)],
    })
    // The ad sets use the campaign's budget rather than asking for their own.
    expect(launchProblem(args)).toBeNull()
    expect(spendLine(args)).toMatch(/60.*a day in total/)
  })

  it("holds approval when an ad set's goal no longer suits the campaign's objective", () => {
    const sales = parsed({
      campaign: { ...display().campaign, objective: "sales" },
    })
    expect(launchProblem(sales)).toMatch(/goal/)
  })

  it("lists every rule that blocks approval, so the card never blocks without saying why", () => {
    const budget = { kind: "daily", amount: "45" }
    const sameName = parsed({
      ad_sets: [adSet("uk", "Prospecting", budget), adSet("ie", "prospecting ", budget)],
    })
    const strayAd = parsed({ ads: [ad("Spring", ["uk", "ie"]), ad("Stray", ["fr"])] })
    for (const args of [sameName, strayAd]) {
      const listed = launchProblems(args, adRows(args.ads)).map((problem) => problem.message)
      expect(listed).toContain(launchProblem(args))
    }
    expect(launchProblem(sameName)).toMatch(/different name/)
    expect(launchProblem(strayAd)).toMatch(/^Stray:/)
  })

  it("edits one ad set, and writes ads back with ad set keys and no status", () => {
    const args = parsed()
    const edited = adSetEdit(args, "ie", { name: "Ireland retargeting" })
    expect(edited).toEqual({
      ad_sets: [args.adSets[0]?.raw, { ...args.adSets[1]?.raw, name: "Ireland retargeting" }],
    })

    const moved = adsEdit(setAdSets(args.ads, 0, [{ adset_id: "ie" }]))
    expect(moved).toEqual({ ads: [{ ...ad("Spring", []), ad_set_keys: ["ie"] }] })
  })

  it("renders the approval and blocks an ad set with no ads", () => {
    const html = render(
      metaAdsLaunchCampaignPresenter.render(props(activity("approval", display()), true))
    )
    expect(html).not.toMatch(APPROVE_DISABLED)

    const withoutAds = display({ ads: [ad("Spring", ["uk"])] })
    expect(
      render(metaAdsLaunchCampaignPresenter.render(props(activity("approval", withoutAds), true)))
    ).toMatch(APPROVE_DISABLED)
  })

  it("holds approval until access is checked again, and after the Page changes", () => {
    const refused = display({
      _access_problem: { message: "Meta refused the pixel.", fixer: "business_admin", code: 200 },
    })
    expect(
      render(metaAdsLaunchCampaignPresenter.render(props(activity("approval", refused), true)))
    ).toMatch(APPROVE_DISABLED)

    const otherPage = parsed({ page: { ...page, page_id: "99", label: "Other" } })
    expect(accessCheck(otherPage, parsed())).toEqual({ problem: null })
    expect(accessCheck(parsed(), parsed())).toBeNull()
  })

  it("shows what was built and what failed when the launch is partial", () => {
    const data = launchData()
    const entry = {
      provider_key: "meta_ads",
      external_id: "123",
      display_name: "Acme UK",
      status: "success",
      error_code: null,
      error_message: null,
      data,
    }

    const html = render(
      metaAdsLaunchCampaignPresenter.render(
        props(activity("result", display(), { results: [entry] }))
      )
    )
    expect(html).toContain("Budget too low.")
    expect(html).toContain('href="https://adsmanager.facebook.com/adsmanager/manage/campaigns')
  })

  it("never calls an unread object paused, and shows an ad that was never sent as skipped", () => {
    const failedAdSet = launchData().ad_sets[0]
    const builtAdSet = {
      ...failedAdSet,
      key: "ie",
      name: "Ireland",
      outcome: "created",
      adset_id: "51",
      status: null,
      message: null,
    }
    const unsentAd = { ...launchData().ads[0], error_code: "AD_SET_NOT_CREATED", message: "x" }
    const result = parseLaunchResult(
      launchData({ ad_sets: [builtAdSet, failedAdSet], ads: [unsentAd] })
    )
    if (!result) throw new Error("fixture didn't parse")

    // The ad set with ads missing sorts first, though it was built second.
    expect(adSetRows(result).map((row) => [row["key"], row["switch"]])).toEqual([
      ["uk", ""],
      ["ie", "Not Confirmed"],
    ])
    const ad = launchRows(result, null).find((row) => row["level"] === "ad")
    expect(ad?.outcome).toBe("skipped")
    // Only the failed ad set is listed as not built; its skipped ad follows from it.
    expect(failedRows(result).map((row) => row["name"])).toEqual(["UK prospecting"])
  })

  it("offers a fix, a refresh, or a start only when the build's evidence makes it safe", () => {
    const builtAdSet = launchedObject({
      key: "uk",
      name: "UK prospecting",
      campaign_id: "9",
      goal: "link_clicks",
      outcome: "created",
      adset_id: "50",
      effective_status: "PAUSED",
      ad_set: null,
      status: "PAUSED",
    })
    const failedAd = launchData().ads[0]
    const builtAd = {
      ...failedAd,
      adset_id: "50",
      outcome: "created",
      ad_id: "70",
      status: "PAUSED",
      review: "in_review",
    }
    const read = (overrides: Record<string, unknown>) => {
      const result = parseLaunchResult(launchData(overrides))
      if (!result) throw new Error("fixture didn't parse")
      return launchNext(result)
    }

    // One ad failed in an ad set that exists: only that ad is offered, never the whole launch.
    const partial = read({ ad_sets: [builtAdSet], ads: [{ ...failedAd, adset_id: "50" }, builtAd] })
    expect(partial.fixAds.map((ad) => ad.adSetId)).toEqual(["50"])
    expect(partial.activate).toBe(false)

    // Anything unconfirmed holds every write back; reading again is the only step offered.
    const lost = read({
      state: "unknown",
      ad_sets: [{ ...builtAdSet, outcome: "unverified", status: null }],
      ads: [{ ...failedAd, adset_id: "50" }],
    })
    expect(lost).toEqual({ refresh: true, fixAds: [], activate: false })

    const paused = read({ state: "paused", ad_sets: [builtAdSet], ads: [builtAd] })
    expect(paused).toEqual({ refresh: false, fixAds: [], activate: true })
    // A rejected ad, or Meta showing a switch on, keeps the start unavailable.
    expect(
      read({ state: "paused", ad_sets: [builtAdSet], ads: [{ ...builtAd, review: "rejected" }] })
        .activate
    ).toBe(false)
    expect(read({ state: "on", ad_sets: [builtAdSet], ads: [builtAd] })).toEqual({
      refresh: true,
      fixAds: [],
      activate: false,
    })
  })
})
