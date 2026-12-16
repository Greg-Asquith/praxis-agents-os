// apps/web/src/features/integrations/components/connection-row.tsx

import { Suspense, useEffect, useRef, useState } from "react"
import { useQueryClient } from "@tanstack/react-query"
import {
  ChevronDownIcon,
  ChevronRightIcon,
  CircleAlertIcon,
  EllipsisIcon,
  ExternalLinkIcon,
  KeyRoundIcon,
  RefreshCwIcon,
  ShieldAlertIcon,
  Trash2Icon,
  WrenchIcon,
} from "lucide-react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { ConfirmDialog } from "@/components/ui/confirm-dialog"
import { appConfig } from "@/config/app"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Skeleton } from "@/components/ui/skeleton"
import { useRefreshConnectionMutation } from "@/features/integrations/api/refresh-connection"
import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import { useRemoveConnectionMutation } from "@/features/integrations/api/remove-connection"
import { useRetryDiscoveryMutation } from "@/features/integrations/api/retry-discovery"
import { useRevokeConnectionMutation } from "@/features/integrations/api/revoke-connection"
import { useTestConnectionMutation } from "@/features/integrations/api/test-connection"
import { ConnectOAuthButton } from "@/features/integrations/components/connect-oauth-button"
import { ConnectionLabelEditor } from "@/features/integrations/components/connection-label-editor"
import { ConnectionStatusBadge } from "@/features/integrations/components/connection-status-badge"
import {
  connectionStatusPresentation,
  credentialIsReplaceable,
} from "@/features/integrations/components/connection-status"
import { CredentialReplacementDialog } from "@/features/integrations/components/credential-replacement-dialog"
import { useReconnect } from "@/features/integrations/components/use-reconnect"
import { ResourceSelectionPanel } from "@/features/integrations/components/resource-selection-panel"
import {
  discoveryFinished,
  discoveryNeedsRecovery,
} from "@/features/integrations/components/resource-discovery"
import { connectionResourcesAreEditable } from "@/features/integrations/components/resource-selection-model"
import {
  integrationAuthModeLabel,
  integrationOwnershipDescription,
} from "@/features/integrations/format"
import type { IntegrationConnection, IntegrationProvider } from "@/features/integrations/types"
import { useCredentialLabel } from "@/integrations/registry"
import { getErrorMessage } from "@/lib/api/errors"
import { formatDateTime } from "@/lib/format"

// Signing in again can't clear these; the provider refused the client or an admin policy did.
const PROVIDER_BLOCKED_REASONS = new Set(["google_admin_blocked", "google_client_rejected"])
// The server accepts a reconnect of a working sign-in only from these.
const RECONNECTABLE_STATUSES = new Set(["active", "degraded", "needs_resource_selection"])

export function ConnectionRow({
  canEdit,
  canManageCredentials,
  connection,
  provider,
}: {
  canEdit: boolean
  canManageCredentials: boolean
  connection: IntegrationConnection
  provider: IntegrationProvider
}) {
  const credentialLabel = useCredentialLabel(provider.provider_key)
  const testMutation = useTestConnectionMutation()
  const queryClient = useQueryClient()
  const refreshMutation = useRefreshConnectionMutation()
  const discoveryMutation = useRetryDiscoveryMutation()
  const removeMutation = useRemoveConnectionMutation()
  const revokeMutation = useRevokeConnectionMutation()
  const reconnect = useReconnect({
    connectionId: connection.id,
    connectionLabel: connection.label,
    provider,
  })
  const [expanded, setExpanded] = useState(connection.status === "needs_resource_selection")
  const [confirmRevoke, setConfirmRevoke] = useState(false)
  const [confirmRemove, setConfirmRemove] = useState(false)
  const [replacementOpen, setReplacementOpen] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const discoveryStalled = discoveryNeedsRecovery(connection)
  // Members can reconnect personal accounts even when credential metadata is hidden.
  const authMode =
    connection.credential?.auth_mode ??
    (connection.owner_scope === "user" && provider.auth_modes.length === 1
      ? provider.auth_modes[0]
      : undefined)
  const status = connectionStatusPresentation({
    authMode,
    credentialLabel,
    discoveryStalled,
    status: connection.status,
    supportsDiscovery: provider.requires_discovery,
  })
  const canUseLifecycleActions = canEdit && connection.status !== "revoked"
  const isOAuth = authMode === "oauth"
  const needsSignIn = status.action === "reauthenticate" && canEdit && isOAuth
  const canReconnectFromMenu = isOAuth && RECONNECTABLE_STATUSES.has(connection.status)
  const canEditResources = connectionResourcesAreEditable(canEdit, connection.status)
  const previousStatus = useRef(connection.status)
  const replacementTriggerRef = useRef<HTMLButtonElement>(null)
  const actionsTriggerRef = useRef<HTMLButtonElement>(null)
  const replacementLabel =
    connection.credential?.auth_mode === "service_account"
      ? "Replace Service Account Key"
      : `Replace ${credentialLabel}`
  // A working connection keeps the action in the menu; one that needs a key shows the button.
  const canReplaceFromMenu =
    canManageCredentials &&
    status.action !== "replace_credential" &&
    credentialIsReplaceable({
      authMode: connection.credential?.auth_mode,
      status: connection.status,
    })
  const hasMultipleAuthModes =
    Object.values(provider.configured_auth_modes).filter(Boolean).length > 1

  useEffect(() => {
    if (discoveryFinished(previousStatus.current, connection.status)) {
      void queryClient.invalidateQueries({
        queryKey: integrationsQueryKeys.resources(connection.id),
      })
    }
    previousStatus.current = connection.status
  }, [connection.id, connection.status, queryClient])

  async function runAction(action: () => Promise<unknown>) {
    setError(null)
    try {
      await action()
    } catch (actionError) {
      setError(getErrorMessage(actionError))
    }
  }

  async function revoke() {
    await runAction(() => revokeMutation.mutateAsync(connection.id))
    setConfirmRevoke(false)
  }

  function handleReplacementOpenChange(nextOpen: boolean) {
    setReplacementOpen(nextOpen)
    if (!nextOpen) {
      requestAnimationFrame(() => {
        ;(replacementTriggerRef.current ?? actionsTriggerRef.current)?.focus()
      })
    }
  }

  return (
    <div className="overflow-hidden rounded-lg border">
      <div className="flex flex-col gap-3 p-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex min-w-0 flex-1 items-start gap-2.5">
          {provider.requires_discovery ? (
            <Button
              aria-expanded={expanded}
              aria-label={`${expanded ? "Hide" : "Show"} resources for ${connection.label}`}
              onClick={() => {
                setExpanded((current) => !current)
              }}
              size="icon-xs"
              type="button"
              variant="ghost"
            >
              {expanded ? <ChevronDownIcon /> : <ChevronRightIcon />}
            </Button>
          ) : null}
          <div className="flex min-w-0 flex-1 flex-col gap-1.5">
            <div className="flex min-w-0 flex-wrap items-center gap-2">
              <ConnectionLabelEditor
                canEdit={canEdit}
                connectionId={connection.id}
                label={connection.label}
              />
              <ConnectionStatusBadge
                connection={connection}
                discoveryStalled={discoveryStalled}
                supportsDiscovery={provider.requires_discovery}
              />
            </div>
            <p className="text-muted-foreground text-xs">
              {integrationOwnershipDescription(connection.owner_scope)} · Added{" "}
              {formatDateTime(connection.created_at)}
              {hasMultipleAuthModes && connection.credential
                ? ` · ${connection.credential.auth_mode === "api_key" ? credentialLabel : integrationAuthModeLabel(connection.credential.auth_mode, provider)}`
                : ""}
            </p>
            {connection.duplicate_of_connection_ids.length > 0 ? (
              <p className="text-warning-text flex items-center gap-1 text-xs">
                <ShieldAlertIcon className="size-3.5" aria-hidden="true" />
                This account is also connected elsewhere in this workspace.
              </p>
            ) : null}
            {needsSignIn ? (
              <p className="text-destructive flex items-center gap-1 text-xs">
                <CircleAlertIcon className="size-3.5" aria-hidden="true" />
                {PROVIDER_BLOCKED_REASONS.has(connection.status_reason ?? "")
                  ? `${provider.oauth_account_name} blocked this connection. Ask the person who manages ${appConfig.shortName} to check its ${provider.oauth_account_name} setup.`
                  : `${provider.oauth_account_name} no longer accepts this account's saved sign-in. Agents can't use it until you reconnect.`}
              </p>
            ) : error ? (
              <Alert className="mt-1" variant="destructive">
                <AlertTitle>Connection action failed</AlertTitle>
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            ) : null}
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2 pl-8 sm:pl-0">
          {status.action === "select_resources" ? (
            <Button
              onClick={() => {
                setExpanded(true)
              }}
              size="sm"
              type="button"
              variant="outline"
            >
              Choose Resources
            </Button>
          ) : null}
          {status.action === "retry_test" && canEdit ? (
            <Button
              disabled={testMutation.isPending}
              onClick={() => void runAction(() => testMutation.mutateAsync(connection.id))}
              size="sm"
              type="button"
              variant="outline"
            >
              Try Again
            </Button>
          ) : null}
          {status.action === "retry_discovery" && canEdit ? (
            <Button
              disabled={discoveryMutation.isPending}
              onClick={() => void runAction(() => discoveryMutation.mutateAsync(connection.id))}
              size="sm"
              type="button"
              variant="outline"
            >
              <RefreshCwIcon
                className={
                  discoveryMutation.isPending ? "animate-spin motion-reduce:animate-none" : ""
                }
                data-icon="inline-start"
              />
              {discoveryMutation.isPending ? "Restarting" : "Try Again"}
            </Button>
          ) : null}
          {needsSignIn ? (
            <ConnectOAuthButton
              connectionId={connection.id}
              connectionLabel={connection.label}
              provider={provider}
            />
          ) : null}
          {status.action === "replace_credential" && canManageCredentials ? (
            <Button
              onClick={() => {
                setReplacementOpen(true)
              }}
              ref={replacementTriggerRef}
              size="sm"
              type="button"
              variant="outline"
            >
              {replacementLabel}
            </Button>
          ) : null}
          {canEdit && connection.status === "revoked" ? (
            <Button
              onClick={() => {
                setConfirmRemove(true)
              }}
              size="sm"
              variant="outline"
            >
              <Trash2Icon data-icon="inline-start" />
              Remove
            </Button>
          ) : null}
          {canUseLifecycleActions ? (
            <DropdownMenu>
              <DropdownMenuTrigger
                render={
                  <Button
                    aria-label={`Actions for ${connection.label}`}
                    ref={actionsTriggerRef}
                    size="icon-sm"
                    variant="ghost"
                  />
                }
              >
                <EllipsisIcon />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem
                  disabled={testMutation.isPending}
                  onClick={() => void runAction(() => testMutation.mutateAsync(connection.id))}
                >
                  <WrenchIcon />
                  {isOAuth ? "Check Connection" : "Check Stored Credential"}
                </DropdownMenuItem>
                {canReconnectFromMenu ? (
                  <DropdownMenuItem
                    disabled={reconnect.isPending}
                    onClick={() => void runAction(reconnect.reconnect)}
                  >
                    <ExternalLinkIcon />
                    Reconnect
                  </DropdownMenuItem>
                ) : null}
                {isOAuth && !needsSignIn ? (
                  <DropdownMenuItem
                    disabled={refreshMutation.isPending}
                    onClick={() => void runAction(() => refreshMutation.mutateAsync(connection.id))}
                  >
                    <RefreshCwIcon />
                    Refresh Access
                  </DropdownMenuItem>
                ) : null}
                {canReplaceFromMenu ? (
                  <DropdownMenuItem
                    onClick={() => {
                      setReplacementOpen(true)
                    }}
                  >
                    <KeyRoundIcon />
                    {replacementLabel}
                  </DropdownMenuItem>
                ) : null}
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onClick={() => {
                    setConfirmRevoke(true)
                  }}
                  variant="destructive"
                >
                  <Trash2Icon />
                  Disconnect
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          ) : null}
        </div>
      </div>
      {expanded && provider.requires_discovery ? (
        <Suspense fallback={<Skeleton className="m-4 h-40" />}>
          <ResourceSelectionPanel
            canEdit={canEditResources}
            connection={connection}
            tableScopesSupported={provider.table_scopes_supported}
          />
        </Suspense>
      ) : null}
      <ConfirmDialog
        confirmLabel="Remove"
        confirmPendingLabel="Removing"
        description={`Remove '${connection.label}' from ${connection.owner_scope === "user" ? "your connections" : "the workspace for everyone"}? ${appConfig.shortName} keeps the audit history.`}
        isPending={removeMutation.isPending}
        onConfirm={async () => {
          await runAction(() => removeMutation.mutateAsync(connection.id))
          setConfirmRemove(false)
        }}
        onOpenChange={setConfirmRemove}
        open={confirmRemove}
        title="Remove disconnected account?"
      />
      <ConfirmDialog
        confirmIcon={<Trash2Icon data-icon="inline-start" />}
        confirmLabel="Disconnect"
        confirmPendingLabel="Disconnecting"
        description={
          <>
            Disconnect '{connection.label}'? Agents will lose access to its resources.
            {isOAuth && provider.oauth_access_url ? (
              <>
                {" "}
                {appConfig.shortName} deletes its saved sign-in. To remove {appConfig.shortName}{" "}
                from your {provider.oauth_account_name} account completely, open your{" "}
                <a
                  className="text-foreground underline underline-offset-4"
                  href={provider.oauth_access_url}
                  rel="noreferrer"
                  target="_blank"
                >
                  {provider.oauth_account_name} account's connections page
                </a>
                . That can stop every {provider.oauth_account_name} product you've connected to{" "}
                {appConfig.shortName}.
              </>
            ) : null}
          </>
        }
        isPending={revokeMutation.isPending}
        onConfirm={revoke}
        onOpenChange={setConfirmRevoke}
        open={confirmRevoke}
        title="Disconnect this account?"
      />
      {replacementOpen ? (
        <CredentialReplacementDialog
          connection={connection}
          onOpenChange={handleReplacementOpenChange}
          open={replacementOpen}
          provider={provider}
        />
      ) : null}
    </div>
  )
}
