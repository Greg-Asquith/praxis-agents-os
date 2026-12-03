// apps/web/src/features/knowledge/components/integration-import-workflow.ts

import type {
  KbIntegrationSourcePreview,
  KbIntegrationSourceSearchResult,
} from "@/features/knowledge/types"

import { INTEGRATION_IMPORT_IS_PRIVATE_DEFAULT } from "./integration-import-form-model"

export type IntegrationImportPreviewSelection = {
  preview: KbIntegrationSourcePreview
  resourceId: string
}

export type IntegrationImportContainerSelection = {
  container: KbIntegrationSourceSearchResult
  resourceId: string
}

export type IntegrationImportWorkflowState = {
  containerSelection: IntegrationImportContainerSelection | null
  isPrivate: boolean
  keepInSync: boolean
  previewSelection: IntegrationImportPreviewSelection | null
  recursive: boolean
  title: string
}

export type IntegrationImportWorkflowAction =
  | { type: "choose-source" }
  | { type: "import-container"; selection: IntegrationImportContainerSelection }
  | { type: "rename"; title: string }
  | { type: "review"; selection: IntegrationImportPreviewSelection }
  | { type: "set-keep-in-sync"; keepInSync: boolean }
  | { type: "set-private"; isPrivate: boolean }
  | { type: "set-recursive"; recursive: boolean }

export function createIntegrationImportWorkflowState(): IntegrationImportWorkflowState {
  return {
    containerSelection: null,
    isPrivate: INTEGRATION_IMPORT_IS_PRIVATE_DEFAULT,
    keepInSync: false,
    previewSelection: null,
    recursive: false,
    title: "",
  }
}

export function integrationImportWorkflowReducer(
  state: IntegrationImportWorkflowState,
  action: IntegrationImportWorkflowAction
): IntegrationImportWorkflowState {
  switch (action.type) {
    case "choose-source":
      return {
        ...state,
        containerSelection: null,
        keepInSync: false,
        previewSelection: null,
        recursive: false,
        title: "",
      }
    case "import-container":
      return action.selection.container.browsable
        ? { ...state, containerSelection: action.selection, keepInSync: false, recursive: false }
        : state
    case "rename":
      return { ...state, title: action.title }
    case "review":
      return {
        ...state,
        previewSelection: action.selection,
        title: action.selection.preview.title,
      }
    case "set-keep-in-sync":
      return { ...state, keepInSync: action.keepInSync }
    case "set-private":
      return { ...state, isPrivate: action.isPrivate }
    case "set-recursive":
      return { ...state, recursive: action.recursive }
  }
}
