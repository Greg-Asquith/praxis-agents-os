// apps/web/src/integrations/gmail/presenters/send.tsx

import { MessageWriteOutcome, type MessageOutcomeView } from "@/components/tool-ui/message-outcome"
import { MAIL_OUTCOME_ICONS } from "@/components/tool-ui/message-outcome-icons"
import { doNotEmailProblem } from "@/integrations/do-not-email"
import { parseGmailSentMessageId } from "@/integrations/gmail/lib/write-args"
import { gmailProvider } from "@/integrations/gmail/provider"
import { mailMergeWriteVariant } from "@/integrations/mail-merge-presenter"
import {
  mailRecipientRows,
  mailWriteDetails,
  parseMailSendArgs,
  type MailSendArgs,
} from "@/integrations/mail-writes"
import {
  createIntegrationWritePresenter,
  defineIntegrationWriteVariant,
} from "@/integrations/write-presenter"

export const gmailSendPresenter = createIntegrationWritePresenter({
  variants: {
    gmail_send_mail_merge: mailMergeWriteVariant(gmailProvider),
    gmail_send_message: defineIntegrationWriteVariant<MailSendArgs, string>(gmailProvider, {
      approval: {
        parseArgs: parseMailSendArgs,
        prompt: "The agent wants to send this email from the selected mailbox.",
        validateArgs: (value) =>
          doNotEmailProblem(value, "Remove them from the recipients to send this email."),
      },
      copy: { effect: "sent", object: "email", verb: "Send" },
      details: mailWriteDetails,
      parseResult: parseGmailSentMessageId,
      renderFailure: (args, description, _result, disposition) => (
        <MessageWriteOutcome
          description={description}
          outcome={disposition === "unconfirmed" ? "unverified" : "failed"}
          url={null}
          view={sentEmailView(args)}
        />
      ),
      renderOutcome: (_messageId, args) => (
        <MessageWriteOutcome
          description={null}
          outcome="applied"
          url={null}
          view={sentEmailView(args)}
        />
      ),
    }),
  },
})

function sentEmailView(args: MailSendArgs | null): MessageOutcomeView {
  return {
    body: args?.body ?? null,
    icons: MAIL_OUTCOME_ICONS,
    linkLabel: () => "Open in Gmail",
    note: "Gmail accepted the email for sending.",
    rows: args ? mailRecipientRows(args) : [],
    subject: args?.subject ?? null,
    titles: { applied: "Email sent", failed: "Email not sent", unverified: "Send not confirmed" },
  }
}
