// apps/web/src/integrations/meta_ads/components/launch-summary.tsx

import { useId, useState } from "react"

import type { EditedValue } from "@/components/tool-ui/edited-values"
import { Button } from "@/components/ui/button"
import { AccessCheck } from "@/integrations/meta_ads/components/access-problem"
import { AdsList, type AdsFilter } from "@/integrations/meta_ads/components/ads-list"
import { AutomaticChanges } from "@/integrations/meta_ads/components/automatic-changes"
import { CreateCampaignApproval } from "@/integrations/meta_ads/components/campaign-summary"
import { LaunchAdDialog, LaunchAdSetDialog } from "@/integrations/meta_ads/components/launch-ad-set"
import { LaunchAdSetTable } from "@/integrations/meta_ads/components/launch-ad-set-table"
import { SettingRow, SettingRows } from "@/integrations/ads/components/setting-rows"
import { UrlTagsRow } from "@/integrations/meta_ads/components/url-tags-row"
import type { AccessProblem } from "@/integrations/meta_ads/lib/access-problem"
import { adRows } from "@/integrations/meta_ads/lib/create-ads-checks"
import {
  campaignSummaries,
  createCampaignProblem,
} from "@/integrations/meta_ads/lib/create-campaign"
import {
  adsEdit,
  buildSentence,
  campaignEdit,
  launchProblems,
  launchSettingEdit,
  spendLine,
  type LaunchArgs,
  type LaunchProblem,
} from "@/integrations/meta_ads/lib/launch-model"
import { LAUNCH_LOOKUPS, MetaLookupContext } from "@/integrations/meta_ads/lib/lookups"
import { MediaAccountContext } from "@/integrations/meta_ads/lib/meta-pictures"
import { pluralize } from "@/lib/format"

// More problems than this collapse into a count; the filters find the rest.
const LISTED_PROBLEMS = 4

/** The whole launch on one card: what it builds, its problems, shared settings, ad sets, ads. */
export function LaunchApproval({
  access,
  args,
  disabled,
  onCheck,
  onEdit,
}: {
  access: { problem: AccessProblem | null } | null
  args: LaunchArgs
  disabled: boolean
  onCheck?: (() => void) | undefined
  onEdit: (edits: Record<string, EditedValue>) => void
}) {
  const id = useId()
  const rows = adRows(args.ads)
  const problems = launchProblems(args, rows)
  const spend = spendLine(args)
  const [filter, setFilter] = useState<AdsFilter>({ adSet: null, flaggedOnly: false })
  const [editingAdSet, setEditingAdSet] = useState<string | null>(null)
  const [editingAd, setEditingAd] = useState<number | null>(null)
  const campaignProblem = createCampaignProblem(args.campaign)
  const openAd = rows.find((row) => row.ad.index === editingAd)
  const openAdSet = args.adSets.find((item) => item.key === editingAdSet)
  // Link and URL tags are shared unless an ad sets its own; the first ad decides.
  const urlRow = rows[0]
  // The toggle leaves with the last problem, so the filter can't outlive it.
  const shownFilter = { ...filter, flaggedOnly: filter.flaggedOnly && problems.length > 0 }
  const filteredName = args.adSets.find((item) => item.key === filter.adSet)?.args.name
  const fix = (problem: LaunchProblem) => {
    if (problem.adIndex !== null) setEditingAd(problem.adIndex)
    else if (problem.adSetKey !== null) setEditingAdSet(problem.adSetKey)
  }
  return (
    <MetaLookupContext value={LAUNCH_LOOKUPS}>
      <MediaAccountContext value={args.ads.accountId}>
        <div className="grid min-w-0 gap-4">
          <div className="grid min-w-0 gap-1">
            <p className="text-sm">{buildSentence(args)}</p>
            <p className="text-foreground/80 text-sm" role="note">
              {spend ?? "Set a budget to see the most this can spend."}
            </p>
          </div>
          {access ? (
            <AccessCheck disabled={disabled} onCheck={onCheck} problem={access.problem} />
          ) : null}
          {problems.length > 0 ? (
            <LaunchProblems
              onFix={fix}
              onlyProblems={shownFilter.flaggedOnly}
              onToggle={() => {
                setFilter({ ...filter, flaggedOnly: !filter.flaggedOnly })
              }}
              problems={problems}
            />
          ) : null}
          <section aria-labelledby={`${id}-shared`} className="grid min-w-0 gap-2">
            <h3 className="text-sm font-medium" id={`${id}-shared`}>
              Shared by Every Ad Set
            </h3>
            <SettingRows
              ariaLabel="Shared settings"
              defaultOpen={campaignProblem ? "campaign" : null}
            >
              <SettingRow
                rowKey="campaign"
                summary={campaignProblem ?? campaignSummaries(args.campaign).budget}
                title={args.campaign.name || "Unnamed campaign"}
                tone={campaignProblem ? "error" : "neutral"}
              >
                <CreateCampaignApproval
                  args={args.campaign}
                  disabled={disabled}
                  embedded
                  onEdit={(edits) => {
                    onEdit(campaignEdit(args, edits))
                  }}
                />
              </SettingRow>
              {urlRow && !urlRow.ad.post ? (
                <UrlTagsRow
                  args={args.ads}
                  disabled={disabled}
                  id={id}
                  onEdit={(ads) => {
                    onEdit(adsEdit(ads))
                  }}
                  onEditSetting={(key, value) => {
                    onEdit(launchSettingEdit(args, urlRow.ad.index, key, value))
                  }}
                  row={urlRow}
                />
              ) : null}
              <AutomaticChanges
                args={args.ads}
                disabled={disabled}
                onChange={(value) => {
                  onEdit({ automatic_changes: value })
                }}
              />
            </SettingRows>
          </section>
          <section aria-labelledby={`${id}-ad-sets`} className="grid min-w-0 gap-2">
            <div className="flex flex-wrap items-baseline gap-x-2">
              <h3 className="text-sm font-medium" id={`${id}-ad-sets`}>
                Ad Sets
              </h3>
              <span className="text-muted-foreground text-sm">Click one to see its ads</span>
            </div>
            <LaunchAdSetTable
              args={args}
              onEdit={setEditingAdSet}
              onSelect={(adSet) => {
                setFilter({ ...filter, adSet })
              }}
              onlyProblems={shownFilter.flaggedOnly}
              rows={rows}
              selected={filter.adSet}
            />
          </section>
          <section aria-labelledby={`${id}-ads`} className="grid min-w-0 gap-2">
            <div className="flex flex-wrap items-baseline gap-x-2">
              <h3 className="text-sm font-medium" id={`${id}-ads`}>
                {filteredName ? `Ads in ${filteredName}` : "Ads"}
              </h3>
              {filter.adSet ? (
                <Button
                  className="h-auto p-0"
                  onClick={() => {
                    setFilter({ ...filter, adSet: null })
                  }}
                  type="button"
                  variant="link"
                >
                  All Ad Sets
                </Button>
              ) : null}
            </div>
            <AdsList
              args={args.ads}
              key={filter.adSet}
              filter={shownFilter}
              onFilter={setFilter}
              onSelect={setEditingAd}
              rows={rows}
              selected={editingAd ?? -1}
            />
          </section>
          {openAdSet ? (
            <LaunchAdSetDialog
              adSet={openAdSet}
              args={args}
              disabled={disabled}
              onClose={() => {
                setEditingAdSet(null)
              }}
              onEdit={onEdit}
              onShowAds={(key) => {
                setFilter({ ...filter, adSet: key })
                setEditingAdSet(null)
              }}
            />
          ) : null}
          {openAd ? (
            <LaunchAdDialog
              args={args}
              disabled={disabled}
              onClose={() => {
                setEditingAd(null)
              }}
              onEdit={onEdit}
              row={openAd}
            />
          ) : null}
        </div>
      </MediaAccountContext>
    </MetaLookupContext>
  )
}

/** Every blocker on top, each with a way to its fix, and a filter to show only those rows. */
function LaunchProblems({
  onFix,
  onlyProblems,
  onToggle,
  problems,
}: {
  onFix: (problem: LaunchProblem) => void
  onlyProblems: boolean
  onToggle: () => void
  problems: readonly LaunchProblem[]
}) {
  const listed = problems.slice(0, LISTED_PROBLEMS)
  const more = problems.length - listed.length
  return (
    <section
      aria-label="Problems to fix"
      className="border-warning/40 bg-warning/10 grid min-w-0 gap-2 rounded-lg border px-3 py-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-warning-text text-sm font-medium" role="status">
          {String(problems.length)} {pluralize(problems.length, "problem")} to fix before you can
          approve
        </p>
        <Button
          aria-pressed={onlyProblems}
          onClick={onToggle}
          size="sm"
          type="button"
          variant={onlyProblems ? "secondary" : "outline"}
        >
          Show Only Problems
        </Button>
      </div>
      <ul className="grid gap-1 text-sm">
        {listed.map((problem) => (
          <li
            key={`${problem.adSetKey ?? ""}:${String(problem.adIndex)}:${problem.message}`}
            className="flex min-w-0 flex-wrap items-baseline gap-x-2"
          >
            <span className="min-w-0 wrap-anywhere">{problem.message}</span>
            {problem.adIndex !== null || problem.adSetKey !== null ? (
              <Button
                className="h-auto p-0"
                onClick={() => {
                  onFix(problem)
                }}
                type="button"
                variant="link"
              >
                Fix
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
      <p className="text-muted-foreground text-sm">
        {more > 0 ? `And ${String(more)} more. ` : ""}Your draft is saved while you fix these.
      </p>
    </section>
  )
}
