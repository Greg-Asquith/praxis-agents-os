// apps/web/src/integrations/icloud_calendar/presenters/write-presenter.tsx

import { CalendarCheckIcon, CalendarClockIcon, CalendarX2Icon } from "lucide-react"

import type { FanOutDetail } from "@/components/tool-ui/fan-out-shell"
import {
  MessageWriteOutcome,
  type MessageOutcome,
  type MessageOutcomeView,
} from "@/components/tool-ui/message-outcome"
import {
  icloudCalendarWriteResult,
  type ICloudCalendarWriteResult,
} from "@/integrations/icloud_calendar/lib/write-results"
import { icloudCalendarProvider } from "@/integrations/icloud_calendar/provider"
import { integrationWriteCopy, type IntegrationWriteCopySpec } from "@/integrations/write-copy"
import {
  defineIntegrationWriteVariant,
  type IntegrationWriteVariant,
} from "@/integrations/write-presenter"

const CALENDAR_OUTCOME_ICONS = {
  applied: CalendarCheckIcon,
  failed: CalendarX2Icon,
  unverified: CalendarClockIcon,
}

const FAILED: ICloudCalendarWriteResult = {
  action: "",
  detail: null,
  event: null,
  outcome: "failed",
}

type CalendarOutcomeView = Omit<MessageOutcomeView, "body" | "icons" | "linkLabel">
type Approval<Args> = IntegrationWriteVariant<Args, ICloudCalendarWriteResult>["approval"]

export type ICloudCalendarWriteVariant<Args> = {
  approveLabel: string
  copy: IntegrationWriteCopySpec
  details: (args: Args | null) => FanOutDetail[]
  parseArgs: (value: unknown) => Args | null
  prompt: string
  renderSummary?: Approval<Args>["renderSummary"]
  validateArgs?: (value: unknown) => string | null
  visibleFields?: Approval<Args>["visibleFields"]
  view: (args: Args | null, result: ICloudCalendarWriteResult) => CalendarOutcomeView
}

// iCloud gives events no web link, so outcomes carry no Open button.
export function defineICloudCalendarWriteVariant<Args>(variant: ICloudCalendarWriteVariant<Args>) {
  const { failedDescription } = integrationWriteCopy(icloudCalendarProvider, variant.copy)
  const outcome = (
    result: ICloudCalendarWriteResult,
    args: Args | null,
    description: string | null,
    state: MessageOutcome = result.outcome
  ) => (
    <MessageWriteOutcome
      description={description}
      outcome={state}
      url={null}
      view={{
        ...variant.view(args, result),
        body: null,
        icons: CALENDAR_OUTCOME_ICONS,
        linkLabel: () => "",
      }}
    />
  )
  return defineIntegrationWriteVariant<Args, ICloudCalendarWriteResult>(icloudCalendarProvider, {
    approval: {
      approveLabel: variant.approveLabel,
      parseArgs: variant.parseArgs,
      prompt: variant.prompt,
      // The summary holds editable controls, so it stays while another field is invalid.
      ...(variant.renderSummary
        ? { renderInvalidDraft: true, renderSummary: variant.renderSummary }
        : {}),
      ...(variant.validateArgs ? { validateArgs: variant.validateArgs } : {}),
      ...(variant.visibleFields ? { visibleFields: variant.visibleFields } : {}),
    },
    copy: variant.copy,
    details: variant.details,
    parseResult: icloudCalendarWriteResult,
    renderFailure: (args, description, result, disposition) =>
      outcome(
        result ?? FAILED,
        args,
        description,
        disposition === "unconfirmed" ? "unverified" : "failed"
      ),
    renderOutcome: (result, args) => outcome(result, args, null),
    renderUnverifiedOutcome: (result, args) => outcome(result, args, null, "unverified"),
    settledUnverified: (result) => result.outcome === "unverified",
    settledFailure: (result) =>
      result.outcome === "failed" ? (result.detail ?? failedDescription) : null,
  })
}
