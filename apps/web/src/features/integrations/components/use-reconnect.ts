// apps/web/src/features/integrations/components/use-reconnect.ts

import { useStartOAuthMutation } from "@/features/integrations/api/start-oauth"
import type { IntegrationProvider } from "@/features/integrations/types"

export type ReconnectTarget = {
  connectionId: string
  connectionLabel: string
  provider: IntegrationProvider
}

// Sends the person to the provider; a working connection keeps its sign-in until they return.
export function useReconnect({ connectionId, connectionLabel, provider }: ReconnectTarget) {
  const mutation = useStartOAuthMutation()

  async function reconnect() {
    const response = await mutation.mutateAsync({
      connection_id: connectionId,
      label: connectionLabel,
      next_path: integrationDetailReturnPath(provider.provider_key),
      owner_scope: provider.owner_scope,
      provider_key: provider.provider_key,
    })
    window.location.assign(response.authorization_url)
  }

  return { isPending: mutation.isPending, reconnect }
}

export function integrationDetailReturnPath(providerKey: string) {
  return `/integrations/${encodeURIComponent(providerKey)}?integration_status=connected`
}
