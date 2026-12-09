// apps/web/src/features/integrations/components/api-key-connect-dialog.tsx

import { useState, type SyntheticEvent } from "react"
import { KeyRoundIcon } from "lucide-react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { useConnectApiKeyMutation } from "@/features/integrations/api/connect-api-key"
import { useReplaceCredentialMutation } from "@/features/integrations/api/replace-credential"
import {
  validateApiKeyConnectForm,
  type ApiKeyConnectFormState,
} from "@/features/integrations/components/api-key-connect-form-model"
import { ReplacementCopiesField } from "@/features/integrations/components/replacement-copies"
import { ReusableKeyChoice } from "@/features/integrations/components/reusable-key-choice"
import { useReplacementCopies } from "@/features/integrations/components/use-replacement-copies"
import type { IntegrationConnection, IntegrationProvider } from "@/features/integrations/types"
import { useCredentialLabel } from "@/integrations/registry"
import { getErrorMessage } from "@/lib/api/errors"
import { buildFieldErrors } from "@/lib/forms"

const EMPTY_FORM: ApiKeyConnectFormState = { account: "", apiKey: "", label: "" }

export function ApiKeyConnectForm({
  onCancel,
  onConnected,
  provider,
  replacementConnection,
}: {
  onCancel: () => void
  onConnected: () => void
  provider: IntegrationProvider
  replacementConnection?: IntegrationConnection
}) {
  const credentialLabel = useCredentialLabel(provider.provider_key)
  const personal = provider.owner_scope === "user"
  const asksForAccount = !replacementConnection && provider.required_form_fields.includes("account")
  const [form, setForm] = useState<ApiKeyConnectFormState>(() => ({
    ...EMPTY_FORM,
    label: replacementConnection?.label ?? "",
  }))
  const connectMutation = useConnectApiKeyMutation(form.apiKey)
  const replacementCopies = useReplacementCopies(replacementConnection)
  const replacementMutation = useReplaceCredentialMutation(replacementConnection?.id ?? "", {
    api_key: form.apiKey,
    update_copies: replacementCopies.updateCopies,
  })
  const activeMutation = replacementConnection ? replacementMutation : connectMutation
  const [error, setError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  async function handleSubmit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    const validation = validateApiKeyConnectForm(form, credentialLabel, asksForAccount)
    setFieldErrors(buildFieldErrors(validation))
    if (validation.length > 0) {
      setForm((current) => ({ ...current, apiKey: "" }))
      return
    }

    try {
      if (replacementConnection) {
        const result = await replacementMutation.mutateAsync()
        if (replacementCopies.showResult(result)) {
          return
        }
      } else {
        await connectMutation.mutateAsync({
          label: form.label.trim(),
          provider_key: provider.provider_key,
          ...(asksForAccount ? { account: form.account.trim() } : {}),
        })
      }
      onConnected()
    } catch (mutationError) {
      setError(getErrorMessage(mutationError))
    } finally {
      setForm((current) => ({ ...current, apiKey: "" }))
      connectMutation.reset()
      replacementMutation.reset()
    }
  }

  return (
    <>
      <DialogHeader>
        <DialogTitle>
          {replacementConnection
            ? `Replace ${credentialLabel}`
            : `Connect ${provider.display_name}`}
        </DialogTitle>
        <DialogDescription>
          {replacementConnection
            ? `Enter a new ${credentialLabel} for ${replacementConnection.label}. It will be checked in the background without changing the connection.`
            : `Give this account a recognisable name, then enter the ${credentialLabel}. It is stored securely and cannot be viewed again.${personal ? " Only you can use this connection." : ""}`}
        </DialogDescription>
      </DialogHeader>
      <form
        id={`connect-${provider.provider_key}-api-key`}
        onSubmit={(event) => {
          void handleSubmit(event)
        }}
      >
        <FieldGroup>
          {replacementConnection || personal ? null : (
            <ReusableKeyChoice onConnected={onConnected} providerKey={provider.provider_key} />
          )}
          {error ? (
            <Alert variant="destructive">
              <AlertTitle>
                {replacementConnection ? "Credential not replaced" : "Connection not added"}
              </AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : null}
          {replacementConnection ? null : (
            <Field data-invalid={Boolean(fieldErrors["integration-connection-label"]) || undefined}>
              <FieldLabel htmlFor={`connection-label-${provider.provider_key}`}>
                Connection Name
              </FieldLabel>
              <Input
                aria-invalid={Boolean(fieldErrors["integration-connection-label"]) || undefined}
                id={`connection-label-${provider.provider_key}`}
                maxLength={120}
                onChange={(event) => {
                  const label = event.currentTarget.value
                  setForm((current) => ({ ...current, label }))
                }}
                placeholder="Client account"
                value={form.label}
              />
              <FieldError>{fieldErrors["integration-connection-label"]}</FieldError>
            </Field>
          )}
          {asksForAccount ? (
            <Field data-invalid={Boolean(fieldErrors["integration-account"]) || undefined}>
              <FieldLabel htmlFor={`account-${provider.provider_key}`}>Email Address</FieldLabel>
              <Input
                aria-invalid={Boolean(fieldErrors["integration-account"]) || undefined}
                autoComplete="email"
                id={`account-${provider.provider_key}`}
                maxLength={254}
                onChange={(event) => {
                  const account = event.currentTarget.value
                  setForm((current) => ({ ...current, account }))
                }}
                type="email"
                value={form.account}
              />
              <FieldError>{fieldErrors["integration-account"]}</FieldError>
            </Field>
          ) : null}
          <Field data-invalid={Boolean(fieldErrors["integration-api-key"]) || undefined}>
            <FieldLabel htmlFor={`api-key-${provider.provider_key}`}>{credentialLabel}</FieldLabel>
            <Input
              aria-invalid={Boolean(fieldErrors["integration-api-key"]) || undefined}
              autoComplete="off"
              id={`api-key-${provider.provider_key}`}
              onChange={(event) => {
                const apiKey = event.currentTarget.value
                setForm((current) => ({ ...current, apiKey }))
              }}
              type="password"
              value={form.apiKey}
            />
            <FieldDescription>
              <KeyRoundIcon className="mr-1 inline size-3.5" aria-hidden="true" />
              {credentialLabel} required.
            </FieldDescription>
            <FieldError>{fieldErrors["integration-api-key"]}</FieldError>
          </Field>
          <ReplacementCopiesField disabled={activeMutation.isPending} state={replacementCopies} />
        </FieldGroup>
      </form>
      <DialogFooter>
        <Button
          disabled={activeMutation.isPending}
          onClick={onCancel}
          type="button"
          variant="outline"
        >
          {replacementCopies.notUpdated.length > 0 ? "Done" : "Cancel"}
        </Button>
        {replacementCopies.notUpdated.length > 0 ? null : (
          <Button
            disabled={activeMutation.isPending}
            form={`connect-${provider.provider_key}-api-key`}
            type="submit"
          >
            {activeMutation.isPending
              ? replacementConnection
                ? "Replacing"
                : "Connecting"
              : replacementConnection
                ? `Replace ${credentialLabel}`
                : "Connect"}
          </Button>
        )}
      </DialogFooter>
    </>
  )
}
