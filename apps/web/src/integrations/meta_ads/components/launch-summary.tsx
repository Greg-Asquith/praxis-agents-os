// apps/web/src/integrations/meta_ads/components/launch-summary.tsx

import { use, useId, useState } from "react"

import { ApprovalFieldsSlot } from "@/components/tool-ui/approval-fields-slot"
import type { EditedValue } from "@/components/tool-ui/edited-values"
import { Button } from "@/components/ui/button"
import { AccessCheck } from "@/integrations/meta_ads/components/access-problem"
import { EditButton } from "@/integrations/ads/components/edit-button"
import { SettingsSummary } from "@/integrations/ads/components/settings-summary"
import { AdsList, type AdsFilter } from "@/integrations/meta_ads/components/ads-list"
import {
  LaunchAdDialog,
  LaunchAdSetDialog,
  LaunchCampaignDialog,
} from "@/integrations/meta_ads/components/launch-ad-set"
import { LaunchAdSetTable } from "@/integrations/meta_ads/components/launch-ad-set-table"
import type { AccessProblem } from "@/integrations/meta_ads/lib/access-problem"
import { adRows } from "@/integrations/meta_ads/lib/create-ads-checks"
import {
  campaignSummaries,
  createCampaignProblem,
} from "@/integrations/meta_ads/lib/create-campaign"
import {
  buildSentence,
  launchProblems,
  spendLine,
  type LaunchArgs,
  type LaunchProblem,
} from "@/integrations/meta_ads/lib/launch-model"
import { LAUNCH_LOOKUPS, MetaLookupContext } from "@/integrations/meta_ads/lib/lookups"
import { MediaAccountContext } from "@/integrations/meta_ads/lib/meta-pictures"
import { OBJECTIVES } from "@/integrations/meta_ads/lib/objectives"
import { pluralize, urlDomain } from "@/lib/format"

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
  const [editingCampaign, setEditingCampaign] = useState(false)
  // The Page, link and button fields live in the campaign modal.
  const fields = use(ApprovalFieldsSlot)
  const campaignProblem = createCampaignProblem(args.campaign)
  const openAd = rows.find((row) => row.ad.index === editingAd)
  const openAdSet = args.adSets.find((item) => item.key === editingAdSet)
  const campaignName = args.campaign.name || "Unnamed campaign"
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
          <section aria-labelledby={`${id}-campaign`} className="grid min-w-0 gap-2">
            <h3 className="text-sm font-medium" id={`${id}-campaign`}>
              Campaign
            </h3>
            <SettingsSummary
              action={
                <EditButton
                  name={campaignName}
                  onClick={() => {
                    setEditingCampaign(true)
                  }}
                />
              }
              summary={
                campaignProblem ??
                [
                  OBJECTIVES[args.campaign.objective].label,
                  campaignSummaries(args.campaign).budget,
                  args.ads.pageName,
                  urlDomain(args.ads.shared.link),
                ]
                  .filter(Boolean)
                  .join(" · ")
              }
              title={campaignName}
              tone={campaignProblem ? "error" : "neutral"}
            />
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
              editLabel="Edit"
              onSelect={setEditingAd}
              rows={rows}
              selected={editingAd ?? -1}
            />
          </section>
          {editingCampaign ? (
            <LaunchCampaignDialog
              args={args}
              disabled={disabled}
              fields={fields}
              onClose={() => {
                setEditingCampaign(false)
              }}
              onEdit={onEdit}
              // Link and URL tags are shared unless an ad sets its own; the first ad decides.
              urlRow={rows[0]}
            />
          ) : (
            // Kept mounted while the modal is closed, so their checks still hold approval.
            <div hidden>{fields}</div>
          )}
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
