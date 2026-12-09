// apps/web/src/features/integrations/components/use-replacement-copies.ts

import { useState } from "react"

import { useConnectionCopiesQuery } from "@/features/integrations/api/list-connection-copies"
import type {
  ConnectionCopy,
  CredentialReplacement,
  IntegrationConnection,
} from "@/features/integrations/types"

export type ReplacementCopies = {
  copies: ConnectionCopy[]
  notUpdated: ConnectionCopy[]
  setUpdateCopies: (checked: boolean) => void
  updateCopies: boolean
  /** Returns true when the dialog should stay open to name the workspaces that weren't updated. */
  showResult: (result: CredentialReplacement) => boolean
}

export function useReplacementCopies(connection: IntegrationConnection | undefined) {
  const copiesQuery = useConnectionCopiesQuery(connection?.id ?? "", {
    enabled: connection?.owner_scope === "workspace",
  })
  const copies = connection ? (copiesQuery.data ?? []) : []
  const [checked, setChecked] = useState(true)
  const [notUpdated, setNotUpdated] = useState<ConnectionCopy[]>([])

  return {
    copies,
    notUpdated,
    setUpdateCopies: setChecked,
    updateCopies: checked && copies.length > 0,
    showResult: (result) => {
      setNotUpdated(result.copies_not_updated)
      return result.copies_not_updated.length > 0
    },
  } satisfies ReplacementCopies
}
