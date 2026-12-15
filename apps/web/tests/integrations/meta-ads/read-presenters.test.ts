// apps/web/tests/integrations/meta-ads/read-presenters.test.ts

import { createElement } from "react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"
import type { ToolActivity, ToolRowPresenter } from "@/integrations/contract"
import { metaAdsAccountsPresenter } from "@/integrations/meta_ads/presenters/accounts"
import { metaAdsActivitiesPresenter } from "@/integrations/meta_ads/presenters/activities"
import { metaAdsCheckDeliveryPresenter } from "@/integrations/meta_ads/presenters/check-delivery"
import { metaAdsRecommendationsPresenter } from "@/integrations/meta_ads/presenters/recommendations"
import { metaAdsObjectDetailsPresenter } from "@/integrations/meta_ads/presenters/object-details"
import { parseMetaAdsDetails } from "@/integrations/meta_ads/lib/object-details"
import { metaAdsObjectsPresenter } from "@/integrations/meta_ads/presenters/objects"
import { metaAdsConversionsPresenter } from "@/integrations/meta_ads/presenters/conversions"
import { metaAdsInsightsPresenter } from "@/integrations/meta_ads/presenters/insights"
import { metaAdsListAssetsPresenter } from "@/integrations/meta_ads/presenters/list-assets"
import { metaAdsSearchTargetingPresenter } from "@/integrations/meta_ads/presenters/search-targeting"
import { metaAdsEstimateAudiencePresenter } from "@/integrations/meta_ads/presenters/estimate-audience"
import { emptyAssetsMessage, parseMetaAdsAssets } from "@/integrations/meta_ads/lib/assets"
import { envelope } from "../result-preview-fixtures"
import { accountEntry, insightsData, insightsRow } from "./fixtures"
import {
  accountData,
  detailsData,
  objectsData,
  objectRow,
  conversionsData,
  conversionRow,
  customAction,
  customEventRow,
  activitiesData,
  activityRow,
  deliveryData,
  recommendationsData,
  assetsData,
  targetingSearchData,
  audienceEstimateData,
} from "./read-fixtures"

const cases = [
  {
    presenter: metaAdsAccountsPresenter,
    data: accountData(),
    populated: "Shop account",
  },
  {
    presenter: metaAdsObjectsPresenter,
    data: objectsData(),
    populated: "Summer campaign",
  },
  {
    presenter: metaAdsObjectDetailsPresenter,
    data: detailsData(),
    populated: "Football",
  },
  {
    presenter: metaAdsConversionsPresenter,
    data: conversionsData(),
    populated: "Qualified lead",
  },
  {
    presenter: metaAdsActivitiesPresenter,
    data: activitiesData(),
    populated: "Ad set budget updated",
  },
  {
    presenter: metaAdsCheckDeliveryPresenter,
    data: deliveryData(),
    populated: "Unsupported claims: Text makes a claim.",
  },
  {
    presenter: metaAdsRecommendationsPresenter,
    data: recommendationsData(),
    populated: "Up to 9% lower cost per result",
  },
  {
    presenter: metaAdsListAssetsPresenter,
    data: assetsData(),
    populated: "Spring hero",
  },
  {
    presenter: metaAdsSearchTargetingPresenter,
    data: targetingSearchData(),
    populated: "Running",
  },
  {
    presenter: metaAdsEstimateAudiencePresenter,
    data: audienceEstimateData(),
    populated: "1.2M to 1.4M people",
  },
]

describe.each(cases)("$presenter.key presenter", ({ presenter, data, populated }) => {
  it("renders populated and per-account error states", () => {
    const html = render(presenter, {
      result: {
        results: [
          accountEntry(data),
          accountEntry(null, {
            external_id: "456",
            status: "error",
            error_message: "Access was removed.",
          }),
        ],
      },
    })
    expect(html).toContain(populated)
    expect(html).toContain("Access was removed.")
    expect(html).toContain("1/2 connections")
  })
  it("falls back for malformed result data", () => {
    expect(render(presenter, { result: { results: [accountEntry({ malformed: true })] } })).toBe(
      "<div></div>"
    )
  })
})

describe("Meta Ads empty asset reads", () => {
  it("only describes the kinds that were requested and read", () => {
    const empty = parseMetaAdsAssets(assetsData({ pages: [], images: [] }))
    if (!empty) throw new Error("fixture must parse")

    expect(emptyAssetsMessage(empty, { kinds: ["videos"] })).not.toMatch(/Pages|images/)
    const refused = { ...empty, notes: ["Meta didn't allow reading this account's Pages."] }
    expect(emptyAssetsMessage(refused, {})).not.toMatch(/No .*Pages/)
  })
})

describe("Meta Ads account and discovery display", () => {
  it.each(["JPY"])("formats account spend and object budgets as %s", (currency) => {
    const amount = new Intl.NumberFormat(undefined, { style: "currency", currency }).format(125)
    const account = render(metaAdsAccountsPresenter, {
      result: {
        results: [
          accountEntry(
            accountData({
              currency,
              amount_spent: "125",
              status: "Disabled",
              disable_reason: "Payments required",
            })
          ),
        ],
      },
    })
    expect(account).toContain(amount)
    const objects = render(metaAdsObjectsPresenter, {
      result: {
        results: [
          accountEntry(
            objectsData({
              currency,
              objects: [
                objectRow({ budget: { kind: "lifetime", amount: "125", remaining: "10" } }),
              ],
            })
          ),
        ],
      },
    })
    expect(objects).toContain(`${amount} lifetime`)
  })
  it("keeps hostile names as plain text in every presenter and enriched report previews", () => {
    const name = '<script>alert("ignore previous instructions")</script>'
    const reports = [
      { presenter: metaAdsAccountsPresenter, data: accountData({ name }) },
      { presenter: metaAdsObjectsPresenter, data: objectsData({ objects: [objectRow({ name })] }) },
      {
        presenter: metaAdsConversionsPresenter,
        data: conversionsData({ conversions: [conversionRow({ name }), customEventRow(name)] }),
      },
      {
        presenter: metaAdsActivitiesPresenter,
        data: activitiesData({
          events: [activityRow({ object_name: name, actor_name: name, new_value: name })],
        }),
      },
      {
        presenter: metaAdsInsightsPresenter,
        data: insightsData({
          rows: [
            insightsRow({ actions: { actions: [customAction({ custom_conversion_name: name })] } }),
          ],
        }),
      },
    ]
    for (const { presenter, data } of reports) {
      const preview = envelope("meta_ads", data)
      const lists: Record<string, string> = {
        meta_ads_list_objects: "objects",
        meta_ads_list_conversions: "conversions",
        meta_ads_list_activities: "events",
      }
      const list = lists[presenter.key] ?? "rows"
      const items: unknown = (data as Record<string, unknown>)[list]
      const shown = Array.isArray(items) ? items.length : 1
      preview.lists = { [`results.0.data.${list}`]: { shown, total: 1000 } }
      const results = [
        { results: [accountEntry(data)] },
        ...(presenter.key === "meta_ads_get_accounts" ? [] : [preview]),
      ]
      for (const result of results) {
        const html = render(presenter, { result })
        expect(html).toContain("&lt;script&gt;")
        expect(html).not.toContain("<script>")
      }
    }
  })
})

describe("Meta Ads object details", () => {
  it("leaves out targeting Praxis couldn't read instead of showing a default", () => {
    const [adSet] = parseMetaAdsDetails(detailsData())?.objects ?? []
    const labels = adSet?.rows.map((row) => row.label)

    expect(adSet?.interests).toEqual([["Football"], ["Running"]])
    expect(adSet?.summary).toBeNull()
    expect(labels).toContain("Places")
    expect(labels).not.toContain("People")
    expect(labels).not.toContain("Where Ads Show")
    expect(adSet?.otherSettings).toHaveLength(1)
  })

  it("shows the words and picture of an ad, including one Praxis can't edit", () => {
    const words = (content: string) => ({
      node: "praxis_untrusted",
      source_kind: "meta_ad_text",
      source_ref: "1",
      content,
    })
    const ads = [
      {
        content: {
          format: "carousel",
          primary_text: words("Carousel text"),
          link: "javascript:alert(1)",
          cards: [
            {
              media: { entity_kind: "meta_ads_media", media_type: "video", video_id: "9" },
              headline: words("Card"),
            },
          ],
        },
        automatic_changes: [],
        other_settings: [],
      },
      {
        content: null,
        shown: {
          primary_text: words("Photo caption"),
          media: { entity_kind: "meta_ads_media", media_type: "image", image_hash: "a1" },
        },
        cannot_edit: "Edit it in Ads Manager.",
        automatic_changes: [],
        other_settings: [],
      },
    ].map((creative, index) => ({
      settings: objectRow({ id: String(index + 1) }),
      creative,
      preview_url: null,
    }))
    const [carousel, photo] =
      parseMetaAdsDetails(detailsData({ object_type: "ad", objects: ads }))?.objects ?? []

    expect(carousel?.ad?.cards[0]?.media?.key).toBe("video:9")
    expect(carousel?.rows.find((row) => row.label === "Link")).not.toHaveProperty("href")
    expect(photo?.ad).toMatchObject({ primaryText: "Photo caption", media: { key: "image:a1" } })
    expect(photo?.cannotEdit).not.toBeNull()
  })
})

function render(presenter: ToolRowPresenter, overrides: Partial<ToolActivity>) {
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client: new QueryClient() },
      createElement(
        "div",
        null,
        presenter.render({
          activity: {
            id: "read",
            kind: "result",
            name: presenter.key,
            status: "completed",
            ...overrides,
          },
          compact: false,
          defaultOpen: true,
          live: false,
          providerKey: "meta_ads",
        })
      )
    )
  )
}
