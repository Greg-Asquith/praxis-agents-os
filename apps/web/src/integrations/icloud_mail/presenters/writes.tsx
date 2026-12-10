// apps/web/src/integrations/icloud_mail/presenters/writes.tsx

import { FilePenLineIcon, type LucideIcon } from "lucide-react"

import { MessageWriteOutcome, type MessageOutcome } from "@/components/tool-ui/message-outcome"
import { MAIL_OUTCOME_ICONS } from "@/components/tool-ui/message-outcome-icons"
import { Button } from "@/components/ui/button"
import { doNotEmailProblem } from "@/integrations/do-not-email"
import {
  icloudMailWriteResult,
  parseICloudMailDraftArgs,
  parseICloudMailReplyArgs,
  staleReplyRecipients,
  type ICloudMailDraftArgs,
  type ICloudMailReplyArgs,
  type ICloudMailWriteResult,
} from "@/integrations/icloud_mail/lib/write-args"
import { icloudMailProvider } from "@/integrations/icloud_mail/provider"
import {
  mailRecipientRows,
  mailWriteDetails,
  parseMailSendArgs,
  type MailSendArgs,
} from "@/integrations/mail-writes"
import { integrationWriteCopy, type IntegrationWriteCopySpec } from "@/integrations/write-copy"
import {
  createIntegrationWritePresenter,
  defineIntegrationWriteVariant,
} from "@/integrations/write-presenter"

type MailArgs = ICloudMailDraftArgs | ICloudMailReplyArgs | MailSendArgs

type MailVariant<Args extends MailArgs> = {
  /** Replaces the sent-mail icon on a confirmed outcome. */
  appliedIcon?: LucideIcon
  copy: IntegrationWriteCopySpec
  /** Muted line under a confirmed outcome's title. */
  note: string
  parseArgs: (value: unknown) => Args | null
  prompt: string
  /** Names the card's check button, shown while `validateArgs` reports a problem. */
  reviewLabel?: string
  titles: Record<MessageOutcome, string>
  validateArgs?: (value: Args | null, retained: Args) => string | null
}

const CHECK_SENT = "Check Sent Messages in iCloud Mail before trying again."
const CHECK_DRAFTS = "Check Drafts in iCloud Mail before trying again."
const SENT_NOTE = "iCloud Mail accepted it for sending."
const DRAFT_NOTE = "Nothing was sent. Review and send it from iCloud Mail."

export const icloudMailWritePresenter = createIntegrationWritePresenter({
  variants: {
    icloud_mail_create_draft: mailVariant({
      appliedIcon: FilePenLineIcon,
      copy: { check: CHECK_DRAFTS, effect: "saved", object: "draft", verb: "Save" },
      note: DRAFT_NOTE,
      parseArgs: parseICloudMailDraftArgs,
      prompt: "The agent wants to save this draft in your iCloud Mail. Nothing is sent.",
      titles: {
        applied: "Draft saved",
        failed: "Draft not saved",
        unverified: "Draft not confirmed",
      },
    }),
    icloud_mail_edit_draft: mailVariant({
      appliedIcon: FilePenLineIcon,
      copy: { check: CHECK_DRAFTS, effect: "updated", object: "draft", verb: "Update" },
      note: DRAFT_NOTE,
      parseArgs: parseICloudMailDraftArgs,
      prompt: "The agent wants to change this draft in your iCloud Mail. Nothing is sent.",
      titles: {
        applied: "Draft updated",
        failed: "Draft not updated",
        unverified: "Update not confirmed",
      },
    }),
    icloud_mail_reply_to_message: mailVariant({
      copy: { check: CHECK_SENT, effect: "sent", object: "reply", verb: "Send" },
      note: SENT_NOTE,
      parseArgs: parseICloudMailReplyArgs,
      prompt: "Your reply is sent in the same conversation, without the quoted message.",
      reviewLabel: "Check Recipients",
      validateArgs: staleReplyRecipients,
      titles: {
        applied: "Reply sent",
        failed: "Reply not sent",
        unverified: "Reply not confirmed",
      },
    }),
    icloud_mail_send_message: mailVariant({
      copy: { check: CHECK_SENT, effect: "sent", object: "email", verb: "Send" },
      note: SENT_NOTE,
      parseArgs: parseMailSendArgs,
      prompt: "The agent wants to send this email from your iCloud Mail.",
      titles: { applied: "Email sent", failed: "Email not sent", unverified: "Send not confirmed" },
    }),
  },
})

// iCloud Mail has no web link for a message, so outcomes carry no Open button.
function mailVariant<Args extends MailArgs>(variant: MailVariant<Args>) {
  const { failedDescription } = integrationWriteCopy(icloudMailProvider, variant.copy)
  const outcome = (args: Args | null, description: string | null, state: MessageOutcome) => (
    <MessageWriteOutcome
      description={description}
      outcome={state}
      url={null}
      view={{
        body: args?.body ?? null,
        icons: variant.appliedIcon
          ? { ...MAIL_OUTCOME_ICONS, applied: variant.appliedIcon }
          : MAIL_OUTCOME_ICONS,
        linkLabel: () => "",
        note: variant.note,
        rows: args ? mailRecipientRows(args) : [],
        subject: args?.subject ?? null,
        titles: variant.titles,
      }}
    />
  )
  return defineIntegrationWriteVariant<Args, ICloudMailWriteResult>(icloudMailProvider, {
    approval: {
      parseArgs: variant.parseArgs,
      prompt: variant.prompt,
      ...(variant.reviewLabel
        ? {
            renderInvalidDraft: true,
            renderSummary: (value, retained, _onFieldEdit, disabled, controls) =>
              variant.validateArgs?.(variant.parseArgs(value), retained) ? (
                <Button
                  className="justify-self-start"
                  disabled={disabled || !controls.onReview}
                  onClick={controls.onReview}
                  type="button"
                  variant="outline"
                >
                  {variant.reviewLabel}
                </Button>
              ) : null,
          }
        : {}),
      validateArgs: (value, retained) =>
        doNotEmailProblem(value, "Remove them from the recipients to send this email.") ??
        variant.validateArgs?.(variant.parseArgs(value), retained) ??
        null,
    },
    copy: variant.copy,
    details: mailWriteDetails,
    parseResult: icloudMailWriteResult,
    renderFailure: (args, description, _result, disposition) =>
      outcome(args, description, disposition === "unconfirmed" ? "unverified" : "failed"),
    // An applied result's detail is a note, such as a Sent copy that couldn't be saved.
    renderOutcome: (result, args) => outcome(args, result.detail, result.outcome),
    renderUnverifiedOutcome: (_result, args) => outcome(args, null, "unverified"),
    settledUnverified: (result) => result.outcome === "unverified",
    settledFailure: (result) =>
      result.outcome === "failed" ? (result.detail ?? failedDescription) : null,
  })
}
