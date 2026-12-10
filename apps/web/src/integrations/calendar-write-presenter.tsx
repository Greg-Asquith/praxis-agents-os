// apps/web/src/integrations/calendar-write-presenter.tsx

import { CalendarCheckIcon, CalendarClockIcon, CalendarX2Icon } from "lucide-react"

import type { FanOutDetail } from "@/components/tool-ui/fan-out-shell"
import {
  MessageWriteOutcome,
  type MessageOutcome,
  type MessageOutcomeView,
} from "@/components/tool-ui/message-outcome"
import { calendarWriteResult, type CalendarWriteResult } from "@/integrations/calendar-writes"
import type { IntegrationProviderUi } from "@/integrations/provider-ui"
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

const FAILED: CalendarWriteResult = {
  action: "",
  detail: null,
  joinUrl: null,
  outcome: "failed",
  url: null,
}

type Approval<Args> = IntegrationWriteVariant<Args, CalendarWriteResult>["approval"]

export type CalendarWriteProvider = {
  eventReference: (value: unknown) => unknown
  // Null when the provider gives events no web link.
  linkLabel: string | null
  provider: IntegrationProviderUi
}

type CalendarWriteVariant<Args> = {
  approveLabel: string
  copy: IntegrationWriteCopySpec
  details: (args: Args | null) => FanOutDetail[]
  parseArgs: (value: unknown) => Args | null
  prompt: string
  renderSummary?: Approval<Args>["renderSummary"]
  validateArgs?: (value: unknown) => string | null
  visibleFields?: Approval<Args>["visibleFields"]
  view: (
    args: Args | null,
    result: CalendarWriteResult
  ) => Omit<MessageOutcomeView, "body" | "icons" | "linkLabel">
}

export function defineCalendarWriteVariant<Args>(
  { eventReference, linkLabel, provider }: CalendarWriteProvider,
  variant: CalendarWriteVariant<Args>
) {
  const { failedDescription } = integrationWriteCopy(provider, variant.copy)
  const outcome = (
    result: CalendarWriteResult,
    args: Args | null,
    description: string | null,
    state: MessageOutcome = result.outcome
  ) => (
    <MessageWriteOutcome
      description={description}
      outcome={state}
      url={linkLabel ? result.url : null}
      view={{
        ...variant.view(args, result),
        body: null,
        icons: CALENDAR_OUTCOME_ICONS,
        linkLabel: () => linkLabel ?? "",
      }}
    />
  )
  return defineIntegrationWriteVariant<Args, CalendarWriteResult>(provider, {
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
    parseResult: (value) => calendarWriteResult(value, eventReference),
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
