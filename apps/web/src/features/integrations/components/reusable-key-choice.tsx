// apps/web/src/features/integrations/components/reusable-key-choice.tsx

import { useState } from "react"
import { KeyRoundIcon } from "lucide-react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { FieldDescription, FieldLegend, FieldSeparator, FieldSet } from "@/components/ui/field"
import { useReusableKeysQuery } from "@/features/integrations/api/list-reusable-keys"
import { useReuseKeyMutation } from "@/features/integrations/api/reuse-key"
import { getErrorMessage } from "@/lib/api/errors"

export function ReusableKeyChoice({
  onConnected,
  providerKey,
}: {
  onConnected: () => void
  providerKey: string
}) {
  const keys = useReusableKeysQuery(providerKey).data ?? []
  const reuseMutation = useReuseKeyMutation()
  const [error, setError] = useState<string | null>(null)

  async function reuse(sourceConnectionId: string) {
    setError(null)
    try {
      await reuseMutation.mutateAsync(sourceConnectionId)
      onConnected()
    } catch (mutationError) {
      setError(getErrorMessage(mutationError))
    }
  }

  if (keys.length === 0) {
    return null
  }
  return (
    <>
      {/* A fieldset keeps its content's width unless told otherwise, which would stop truncation. */}
      <FieldSet className="min-w-0">
        <FieldLegend variant="label">Use A Key You&apos;ve Already Added</FieldLegend>
        <FieldDescription>
          Nothing is switched on yet. You choose what this workspace can use.
        </FieldDescription>
        {error ? (
          <Alert variant="destructive">
            <AlertTitle>Connection Not Added</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}
        <ul className="divide-y rounded-lg border">
          {keys.map((key) => (
            <li className="flex items-center gap-3 px-3 py-2" key={key.source_connection_id}>
              <KeyRoundIcon className="text-muted-foreground size-4 shrink-0" aria-hidden="true" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm" title={key.principal_label ?? key.label}>
                  {key.principal_label ?? key.label}
                </p>
                <p className="text-muted-foreground truncate text-xs">From {key.workspace_name}</p>
              </div>
              <Button
                disabled={reuseMutation.isPending}
                onClick={() => {
                  void reuse(key.source_connection_id)
                }}
                size="sm"
                type="button"
                variant="outline"
              >
                {reuseMutation.isPending && reuseMutation.variables === key.source_connection_id
                  ? "Connecting"
                  : "Use This Key"}
              </Button>
            </li>
          ))}
        </ul>
      </FieldSet>
      <FieldSeparator>Add A Different Key</FieldSeparator>
    </>
  )
}
