// apps/web/src/integrations/meta_ads/presenters/launch-campaign.tsx

import { LaunchApproval } from "@/integrations/meta_ads/components/launch-summary"
import { LaunchOutcome } from "@/integrations/meta_ads/components/launch-outcome"
import { MetaAdsFailureTargets } from "@/integrations/meta_ads/components/outcome-table"
import {
  accessCheck,
  launchProblem,
  launchPrompt,
  parseLaunchArgs,
  type LaunchArgs,
} from "@/integrations/meta_ads/lib/launch-model"
import { parseLaunchResult, type LaunchResult } from "@/integrations/meta_ads/lib/launch-result"
import { metaAdsProvider } from "@/integrations/meta_ads/provider"
import { editApprovalFields } from "@/integrations/approval-edits"
import {
  createIntegrationWritePresenter,
  defineIntegrationWriteVariant,
} from "@/integrations/write-presenter"

const build = defineIntegrationWriteVariant<LaunchArgs, LaunchResult>(metaAdsProvider, {
  copy: {
    verb: "Create",
    object: "campaign",
    effect: "built",
    check: "Check Ads Manager before building this campaign again.",
  },
  heading: "Launch Meta Ads Campaign",
  progressLabel: "Building campaign…",
  waitingLabel: "Waiting for approval to build campaign…",
  approval: {
    approveLabel: "Approve & Build",
    label: "Launch Meta Ads Campaign",
    parseArgs: parseLaunchArgs,
    prompt: launchPrompt,
    title: (args) => `Build ${args.campaign.name} (paused)`,
    validateArgs: (value, retained) => {
      const args = parseLaunchArgs(value)
      // The server refuses an approval until a check clears the problem or confirms a new Page.
      return accessCheck(args, retained)
        ? "Check access again before approving."
        : launchProblem(args)
    },
    renderFields: "summary",
    renderInvalidDraft: true,
    renderSummary: (value, fallback, _onFieldEdit, disabled, controls) => {
      const args = parseLaunchArgs(value)
      return (
        <LaunchApproval
          access={accessCheck(args, fallback)}
          args={args ?? fallback}
          disabled={disabled}
          onCheck={controls.onReview}
          onEdit={(edits) => {
            editApprovalFields(controls, disabled, edits)
          }}
        />
      )
    },
  },
  details: (args) => (args ? [{ label: "Campaign", value: args.campaign.name }] : []),
  parseResult: parseLaunchResult,
  // Meta showing a switch on that was sent paused needs checking, like a partial build.
  settledPartial: (result) => result.state === "partial" || result.state === "on",
  settledUnverified: (result) =>
    result.state === "unknown" ||
    result.campaign.outcome === "unverified" ||
    result.adSets.some((adSet) => adSet.outcome === "unverified") ||
    result.ads.some((ad) => ad.outcome === "unverified"),
  settledFailure: (result) =>
    result.campaign.outcome === "failed" ? "Meta Ads didn't create this campaign." : null,
  renderFailure: (args, description, result) =>
    result ? (
      <div className="grid gap-3">
        <p className="text-destructive text-sm">{description}</p>
        <LaunchOutcome result={result} />
      </div>
    ) : (
      <MetaAdsFailureTargets description={description} targets={args ? [args.campaign.name] : []} />
    ),
  renderOutcome: (result) => <LaunchOutcome result={result} />,
  renderUnverifiedOutcome: (result) => <LaunchOutcome result={result} />,
})

export const metaAdsLaunchCampaignPresenter = createIntegrationWritePresenter({
  variants: { meta_ads_launch_campaign: build },
})
