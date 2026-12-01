// apps/web/src/features/knowledge/components/integration-import-source-picker.tsx

import { useEffect, useReducer, useRef, useState, type ReactNode } from "react"
import { useQueries } from "@tanstack/react-query"
import { LinkIcon, SearchIcon } from "lucide-react"

import { FormAlerts } from "@/components/forms/form-alerts"
import { useDebouncedValue } from "@/components/tool-ui/use-debounced-value"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
} from "@/components/ui/select"
import { integrationResourcesForConnectionQueryOptions } from "@/features/integrations/api/list-resources"
import type {
  IntegrationConnection,
  IntegrationProvider,
  IntegrationResource,
} from "@/features/integrations/types"
import { useIntegrationSourceBrowseQuery } from "@/features/knowledge/api/browse-integration-sources"
import { usePreviewIntegrationSourceMutation } from "@/features/knowledge/api/preview-integration-source"
import { useIntegrationSourceSearchQuery } from "@/features/knowledge/api/search-integration-sources"
import {
  integrationBrowseListing,
  integrationBrowsePathReducer,
} from "@/features/knowledge/components/integration-browse-model"
import {
  availableKnowledgeSourceResources,
  integrationImportErrorMessage,
  integrationImportResourceState,
  validateIntegrationImportForm,
} from "@/features/knowledge/components/integration-import-form-model"
import type {
  IntegrationImportContainerSelection,
  IntegrationImportPreviewSelection,
} from "@/features/knowledge/components/integration-import-workflow"
import {
  IntegrationSourceBrowser,
  IntegrationSourceList,
  IntegrationSourceListSkeleton,
  SOURCE_ROW_CLASS,
} from "@/features/knowledge/components/integration-source-list"
import type { KbIntegrationSourceReference } from "@/features/knowledge/types"
import { getErrorMessage } from "@/lib/api/errors"
import type { FormValidationEntry } from "@/lib/forms"

const SEARCH_DEBOUNCE_MS = 300

type LocationGroup = { connection: IntegrationConnection; resources: IntegrationResource[] }

export function IntegrationImportSourcePicker({
  connections,
  errorTitle,
  isPrivate,
  onContainerSelected,
  onPendingChange,
  onPreviewLoaded,
  open,
  provider,
}: {
  connections: IntegrationConnection[]
  errorTitle: string
  isPrivate: boolean
  onContainerSelected: (selection: IntegrationImportContainerSelection) => void
  onPendingChange: (pending: boolean) => void
  onPreviewLoaded: (selection: IntegrationImportPreviewSelection) => void
  open: boolean
  provider: IntegrationProvider
}) {
  const resourceQueries = useQueries({
    queries: connections.map((connection) => ({
      ...integrationResourcesForConnectionQueryOptions(connection.id),
      enabled: open,
    })),
  })
  const locationGroups: LocationGroup[] = connections
    .map((connection, index) => ({
      connection,
      resources: availableKnowledgeSourceResources(
        resourceQueries[index]?.data ?? [],
        provider.knowledge_source_resource_types
      ),
    }))
    .filter((group) => group.resources.length > 0)
  const resources = locationGroups.flatMap((group) => group.resources)
  const resourcesError = resourceQueries.find((query) => query.isError)?.error ?? null
  const [resourceId, setResourceId] = useState("")
  const selectedResource = resources.find((resource) => resource.id === resourceId) ?? resources[0]
  const selectedResourceId = selectedResource?.id ?? ""
  const canBrowse = provider.knowledge_source_browse_supported
  const [browsePath, dispatchBrowse] = useReducer(integrationBrowsePathReducer, [])
  const [text, setText] = useState("")
  const trimmedText = text.trim()
  const link = /^https?:\/\//i.test(trimmedText) ? trimmedText : null
  const searchText = useDebouncedValue(trimmedText, SEARCH_DEBOUNCE_MS)
  // A provider without folders lists its sources through an empty search.
  const isSearching = link === null && (trimmedText !== "" || !canBrowse)
  const [validationEntries, setValidationEntries] = useState<FormValidationEntry[]>([])
  const [previewError, setPreviewError] = useState<string | null>(null)
  const searchQuery = useIntegrationSourceSearchQuery(
    open && isSearching && searchText === trimmedText && selectedResourceId
      ? { integrationResourceId: selectedResourceId, query: searchText }
      : null
  )
  const browseQuery = useIntegrationSourceBrowseQuery(
    open && canBrowse && selectedResourceId
      ? {
          integrationResourceId: selectedResourceId,
          parent: browsePath.at(-1)?.reference ?? null,
        }
      : null
  )
  const browseListing = integrationBrowseListing(browseQuery.data?.pages ?? [])
  const previewMutation = usePreviewIntegrationSourceMutation()
  const isPending = previewMutation.isPending
  const requestGenerationRef = useRef(0)
  const listError = isSearching
    ? searchQuery.isError
      ? integrationImportErrorMessage(getErrorMessage(searchQuery.error))
      : null
    : browseQuery.isError
      ? integrationImportErrorMessage(getErrorMessage(browseQuery.error))
      : null

  useEffect(() => {
    onPendingChange(isPending)
    return () => {
      onPendingChange(false)
    }
  }, [isPending, onPendingChange])

  async function loadPreview(source: string | KbIntegrationSourceReference) {
    const validation = validateIntegrationImportForm({
      integrationResourceId: selectedResourceId,
      isPrivate,
      source,
      title: "",
    })
    if (validation.length > 0) {
      setValidationEntries(validation)
      return
    }
    setPreviewError(null)
    setValidationEntries([])
    const requestResourceId = selectedResourceId
    const requestGeneration = requestGenerationRef.current
    try {
      const preview = await previewMutation.mutateAsync({
        integration_resource_id: requestResourceId,
        source,
      })
      if (requestGenerationRef.current === requestGeneration) {
        onPreviewLoaded({ preview, resourceId: requestResourceId })
      }
    } catch (mutationError) {
      if (requestGenerationRef.current === requestGeneration) {
        setPreviewError(integrationImportErrorMessage(getErrorMessage(mutationError)))
      }
    }
  }

  const resourceState = integrationImportResourceState({
    hasError: resourcesError !== null && resources.length === 0,
    isLoading: resources.length === 0 && resourceQueries.some((query) => query.isPending),
    resourceCount: resources.length,
  })
  if (resourceState === "loading") {
    return <IntegrationSourceListSkeleton />
  }
  if (resourceState === "error") {
    return (
      <Alert variant="destructive">
        <AlertTitle>Connected Locations Unavailable</AlertTitle>
        <AlertDescription>
          {integrationImportErrorMessage(getErrorMessage(resourcesError))}
        </AlertDescription>
      </Alert>
    )
  }
  if (resourceState === "empty") {
    return (
      <Alert>
        <AlertTitle>Nothing Available to Import From</AlertTitle>
        <AlertDescription>
          Reconnect {provider.display_name} or wait for resource discovery to finish, then try
          again.
        </AlertDescription>
      </Alert>
    )
  }

  function locationSwitcher(label: ReactNode) {
    return resources.length > 1 ? (
      <Select
        disabled={isPending}
        value={selectedResourceId}
        onValueChange={(value) => {
          if (value !== null) {
            requestGenerationRef.current += 1
            setResourceId(value)
            dispatchBrowse({ type: "reset" })
            setValidationEntries([])
            setPreviewError(null)
          }
        }}
      >
        <SelectTrigger
          aria-label="Change Location"
          className="text-foreground hover:bg-muted gap-1 border-transparent px-1.5 font-medium dark:bg-transparent"
          id="knowledge-integration-resource"
          size="sm"
        >
          {label}
        </SelectTrigger>
        <SelectContent align="start">
          {locationGroups.map((group) => (
            <SelectGroup key={group.connection.id}>
              {locationGroups.length > 1 ? (
                <SelectLabel>{group.connection.label}</SelectLabel>
              ) : null}
              {group.resources.map((resource) => (
                <SelectItem key={resource.id} value={resource.id}>
                  {resource.display_name}
                </SelectItem>
              ))}
            </SelectGroup>
          ))}
        </SelectContent>
      </Select>
    ) : null
  }

  return (
    <div className="flex min-h-96 min-w-0 flex-col gap-3">
      <form
        className="relative"
        onSubmit={(event) => {
          event.preventDefault()
          if (link !== null) {
            void loadPreview(link)
          }
        }}
        role="search"
      >
        <SearchIcon
          aria-hidden
          className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2"
        />
        <Input
          aria-label={`Search ${provider.display_name} or paste a link`}
          className="h-9 pl-8"
          id="knowledge-integration-url"
          maxLength={2000}
          onChange={(event) => {
            setText(event.target.value)
            setValidationEntries([])
            setPreviewError(null)
          }}
          onPaste={(event) => {
            const pasted = event.clipboardData.getData("text").trim()
            // A link pasted into the empty field opens without another step.
            if (trimmedText === "" && /^https?:\/\/\S+$/i.test(pasted)) {
              void loadPreview(pasted)
            }
          }}
          placeholder="Search or paste a link"
          value={text}
        />
      </form>

      <FormAlerts
        error={previewError ?? listError}
        errorTitle={errorTitle}
        validationEntries={validationEntries}
      />

      {link !== null ? (
        <div className="-mx-2.5 flex">
          <button
            className={SOURCE_ROW_CLASS}
            disabled={isPending}
            onClick={() => void loadPreview(link)}
            type="button"
          >
            <LinkIcon aria-hidden className="text-muted-foreground size-4 shrink-0" />
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-medium">
                {isPending ? "Opening…" : "Open This Link"}
              </span>
              <span className="text-muted-foreground block truncate text-xs">{link}</span>
            </span>
          </button>
        </div>
      ) : isSearching ? (
        <>
          {resources.length > 1 ? (
            <div className="text-muted-foreground flex min-h-7 items-center gap-1 text-sm">
              In {locationSwitcher(selectedResource?.display_name)}
            </div>
          ) : null}
          {searchQuery.data ? (
            searchQuery.data.items.length > 0 ? (
              <IntegrationSourceList
                className="max-h-80"
                isPending={isPending}
                items={searchQuery.data.items}
                onPreview={(item) => void loadPreview(item.reference)}
              />
            ) : (
              <p className="text-muted-foreground py-10 text-center text-sm">
                {searchText
                  ? "No sources match. Try another title, or paste the link."
                  : "Nothing to import here."}
              </p>
            )
          ) : searchQuery.isError ? null : (
            <IntegrationSourceListSkeleton />
          )}
        </>
      ) : (
        <IntegrationSourceBrowser
          hasMore={browseQuery.hasNextPage}
          hiddenCount={browseListing.hiddenCount}
          isError={browseQuery.isError}
          isLoading={browseQuery.isPending}
          isLoadingMore={browseQuery.isFetchingNextPage}
          isPending={isPending}
          items={browseListing.items}
          locationSwitcher={locationSwitcher(null)}
          onGoTo={(depth) => {
            setPreviewError(null)
            dispatchBrowse({ depth, type: "go-to" })
          }}
          onImportContainer={(container) => {
            setPreviewError(null)
            onContainerSelected({ container, resourceId: selectedResourceId })
          }}
          onLoadMore={() => void browseQuery.fetchNextPage()}
          onOpen={(item) => {
            setPreviewError(null)
            dispatchBrowse({ item, type: "open" })
          }}
          onPreview={(item) => void loadPreview(item.reference)}
          path={browsePath}
          rootTitle={selectedResource?.display_name ?? provider.display_name}
        />
      )}
    </div>
  )
}
