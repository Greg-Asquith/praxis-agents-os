// apps/web/src/components/tool-ui/message-outcome-icons.ts

import {
  CalendarCheckIcon,
  CalendarClockIcon,
  CalendarX2Icon,
  MailCheckIcon,
  MailQuestionIcon,
  MailXIcon,
  type LucideIcon,
} from "lucide-react"

import type { MessageOutcome } from "@/components/tool-ui/message-outcome"

export const MAIL_OUTCOME_ICONS: Record<MessageOutcome, LucideIcon> = {
  applied: MailCheckIcon,
  failed: MailXIcon,
  unverified: MailQuestionIcon,
}

export const CALENDAR_OUTCOME_ICONS: Record<MessageOutcome, LucideIcon> = {
  applied: CalendarCheckIcon,
  failed: CalendarX2Icon,
  unverified: CalendarClockIcon,
}

export function sameOutcomeIcon(icon: LucideIcon): Record<MessageOutcome, LucideIcon> {
  return { applied: icon, failed: icon, unverified: icon }
}
