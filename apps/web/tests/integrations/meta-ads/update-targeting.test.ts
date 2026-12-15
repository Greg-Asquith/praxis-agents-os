// apps/web/tests/integrations/meta-ads/update-targeting.test.ts

import { describe, expect, it } from "vitest"

import { ALL_POSITIONS } from "@/integrations/meta_ads/lib/create-ad-set"
import {
  currentProblems,
  editSummary,
  entryProblem,
  interestState,
  listState,
  parseTargetingEditArgs,
  targetingAfter,
  targetingEditRows,
  whereText,
  withInterest,
  withItem,
  withoutInterest,
  withoutItem,
  withPlacements,
  type TargetingEditArgs,
} from "@/integrations/meta_ads/lib/targeting-edits"
import { metaAdsUpdateTargetingPresenter } from "@/integrations/meta_ads/presenters/update-targeting"
import { APPROVE_DISABLED, props, render } from "./presenter-harness"

const adSet = {
  version: 1,
  entity_kind: "meta_ads_ad_set",
  label: "UK Prospecting",
  account_id: "111",
  campaign_id: "9",
  adset_id: "8",
}
const ireland = { kind: "country", key: "IE", name: "Ireland" }
const wales = {
  version: 1,
  account_id: "111",
  kind: "region",
  key: "4079",
  name: "Wales",
  label: "Wales",
}
const buyers = { label: "Purchasers", account_id: "111", audience_id: "301" }
const entry = { add_locations: [ireland], remove_audiences: [buyers] }
const before = {
  locations: [{ kind: "country", key: "GB", name: null }],
  location_types: "home_or_recent",
  age_min: 18,
  age_max: null,
  genders: "all",
  audiences: [{ ...buyers, entity_kind: "meta_ads_audience" }],
  excluded_audiences: [],
  detailed: [],
  advantage_audience: true,
}

function args(change: Record<string, unknown>, problems: string[] = []) {
  return {
    changes: [{ ad_set: adSet, ...change }],
    _checks: {
      "8": { unavailable: false, before, requested: entry, problems, warnings: [], notes: [] },
    },
  }
}

function parse(change: Record<string, unknown>) {
  const parsed = parseTargetingEditArgs(args(change, ["Too narrow."]))
  if (!parsed) throw new Error("expected targeting edit args")
  return parsed
}

function first(parsed: TargetingEditArgs) {
  const [edit] = parsed.edits
  if (!edit) throw new Error("expected one ad set")
  return edit
}

describe("Meta Ads targeting edits", () => {
  it("applies additions and removals to the targeting the ad set has now", () => {
    const after = targetingAfter(before, entry)

    expect(after["locations"]).toEqual([...before.locations, ireland])
    expect(after["audiences"]).toEqual([])
  })

  it("removes Audience Network from automatic placements, and the card can restate them", () => {
    const removal = { remove_platforms: ["audience_network"] }
    const after = targetingAfter(before, removal)

    expect(after["placements"]).toEqual({
      mode: "manual",
      positions: ALL_POSITIONS.filter((item) => !item.startsWith("audience_network:")),
      devices: "all",
    })
    const restated = withPlacements(removal, { mode: "automatic", positions: [], devices: "all" })
    expect(whereText(targetingAfter(before, restated))).toMatch(/^Automatic/)
  })

  it("lets the operator remove and add places, and undoing returns to Meta's checks", () => {
    const proposed = parse(entry)
    const [row] = targetingEditRows(proposed, proposed)
    if (!row) throw new Error("expected one ad set")
    const [uk] = listState(row, "locations").items
    if (!uk) throw new Error("expected the current place")

    const edited = withItem(withoutItem(row.edit.raw, "locations", uk), "locations", wales)
    expect(edited["remove_locations"]).toEqual([
      { kind: "country", key: "GB", name: "United Kingdom" },
    ])
    expect(edited["add_locations"]).toEqual([
      ireland,
      { kind: "region", key: "4079", name: "Wales" },
    ])
    expect(currentProblems(first(parse(edited)))).toEqual([])

    const [undone] = targetingEditRows(proposed, parse(edited))
    if (!undone) throw new Error("expected one ad set")
    const [ukAgain] = listState(undone, "locations").removing
    const added = listState(undone, "locations").items.find((item) => item.label === "Wales")
    if (!ukAgain || !added) throw new Error("expected the removal and the addition")
    const restored = withoutItem(withItem(edited, "locations", ukAgain.item), "locations", added)
    expect(currentProblems(first(parse(restored)))).toEqual(["Too narrow."])
  })

  it("lets the operator swap a refused interest and remove a current one", () => {
    const football = { kind: "interest", key: "1", name: "Football" }
    const retired = { kind: "interest", key: "2", name: "Arduino" }
    const value = args({ add_detailed_items: { group: 1, items: [retired] } })
    const check = { ...value._checks["8"], before: { ...before, detailed: [[football]] } }
    const shown = { ...value, _checks: { "8": check } }
    const proposed = parseTargetingEditArgs(shown)
    const [row] = proposed ? targetingEditRows(proposed, proposed) : []
    const [current, added] = row ? interestState(row).groups.flat() : []
    if (!proposed || !row || !current || !added) throw new Error("expected both interests")

    const rowFor = (change: Record<string, unknown>) => {
      const parsed = parseTargetingEditArgs({ ...shown, changes: [{ ad_set: adSet, ...change }] })
      const [edited] = parsed ? targetingEditRows(proposed, parsed) : []
      if (!edited) throw new Error("expected one ad set")
      return edited
    }
    const dropped = rowFor(withoutInterest(row.edit.raw, added))
    expect(interestState(dropped).leftOut.map((item) => item.label)).toEqual(["Arduino"])

    const swapped = withInterest(dropped, { kind: "interest", key: "3", name: "Computers" })
    expect(swapped["add_detailed_items"]).toEqual({
      group: 1,
      items: [{ kind: "interest", key: "3", name: "Computers" }],
    })
    const removed = rowFor(withoutInterest(swapped, current))
    expect(removed.edit.raw["remove_detailed_items"]).toEqual(["1"])
    expect(interestState(removed).removing.map((item) => item.label)).toEqual(["Football"])
    expect(editSummary(removed)).toContain("+Computers, −Football")
    expect(withInterest(removed, football)["remove_detailed_items"]).toEqual([])
  })

  it("doesn't ask for a place when Praxis can't read the ad set's places", () => {
    const placements = { placements: { mode: "manual", positions: ["instagram:story"] } }
    const parsed = parseTargetingEditArgs({
      changes: [{ ad_set: adSet, ...placements }],
      _checks: {
        "8": {
          unavailable: false,
          before: { ...before, locations: [] },
          unmodelled: { locations: "places Praxis can't change" },
          requested: placements,
          problems: [],
          warnings: [],
          notes: [],
        },
      },
    })
    if (!parsed) throw new Error("expected targeting edit args")

    expect(entryProblem(first(parsed))).toBeNull()
  })
})

describe("Meta Ads update targeting presenter", () => {
  it("shows each ad set's changes, and blocks what Meta won't accept", () => {
    const html = render(approval(args(entry)))
    expect(html).toContain("+Ireland")
    expect(html).not.toMatch(APPROVE_DISABLED)

    expect(render(approval(args(entry, ["Housing ads can't exclude locations."])))).toMatch(
      APPROVE_DISABLED
    )
  })
})

function approval(value: Record<string, unknown>) {
  return metaAdsUpdateTargetingPresenter.render(
    props(
      {
        id: "a1",
        kind: "approval",
        name: "meta_ads_update_targeting",
        status: "awaiting_approval",
        args: value,
      },
      true
    )
  )
}
