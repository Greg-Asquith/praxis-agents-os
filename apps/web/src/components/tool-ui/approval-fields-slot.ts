// apps/web/src/components/tool-ui/approval-fields-slot.ts

import { createContext, type ReactNode } from "react"

// The card's own fields, for a summary that places them itself, such as in a modal.
export const ApprovalFieldsSlot = createContext<ReactNode>(null)
