// apps/web/src/features/agents/components/agent-form-model.ts

import {
  modelDisplayName,
  providerDisplayName,
} from "@/features/agents/components/agent-model-label"
import type { RuntimeToolMode } from "@/features/agents/runtime-tools"
import type {
  Agent,
  AgentCreateRequest,
  AgentUpdateRequest,
  ToolPolicyValue,
} from "@/features/agents/types"
import { activeContextTargetsKey } from "@/features/integrations/active-context"
import type { DefaultContextTarget } from "@/features/integrations/types"
import type { ModelCatalogResponse, ModelType } from "@/features/models/types"
import type { ToolCatalogEntry, ToolCatalogPolicy } from "@/features/tools/types"
import { agentIdentityColorIndex } from "@/lib/agent-identity"
import type { FormValidationEntry } from "@/lib/forms"

const DEFAULT_MODEL_SELECTION = "Default"
export const NO_AGENT_SELECTION = "None"
export const IDENTITY_COLOR_AUTO = "Auto"
const THINKING_DEFAULT = "Default"
const AUTOMATIC_MODEL_TYPE_SELECTION = "automatic"
const CUSTOM_MODEL_TYPE_SELECTION = "custom"
const UNAVAILABLE_TOOL_POLICY: ToolCatalogPolicy = "auto"

const MODEL_TYPE_OPTIONS = [
  {
    value: "light",
    label: "Light",
    description: "Fastest and lowest cost, for simple tasks.",
  },
  {
    value: "standard",
    label: "Standard",
    description: "Fast and capable, best for most tasks.",
  },
  {
    value: "powerful",
    label: "Powerful",
    description: "Larger models for complex work, higher cost.",
  },
  {
    value: "max",
    label: "Max",
    description: "The most powerful model available, very high cost.",
  },
] as const satisfies readonly { value: ModelType; label: string; description: string }[]

export const THINKING_OPTIONS = [
  {
    value: THINKING_DEFAULT,
    label: "Model default",
    description: "Do not override the selected model's thinking behavior.",
  },
  {
    value: "true",
    label: "On",
    description: "Enable thinking with the provider default effort.",
  },
  {
    value: "false",
    label: "Off",
    description: "Disable thinking where the provider allows it.",
  },
  {
    value: "minimal",
    label: "Minimal",
    description: "Use the smallest supported thinking effort.",
  },
  {
    value: "low",
    label: "Low",
    description: "Use low thinking effort.",
  },
  {
    value: "medium",
    label: "Medium",
    description: "Use medium thinking effort.",
  },
  {
    value: "high",
    label: "High",
    description: "Use high thinking effort.",
  },
  {
    value: "xhigh",
    label: "Extra high",
    description: "Use the highest supported thinking effort.",
  },
] as const

type ThinkingSelection = (typeof THINKING_OPTIONS)[number]["value"]

export type AgentFormState = {
  // Every tool, including later ones; tools set to off become exclusions.
  allTools: boolean
  allowedAgentIds: string[]
  azureDeployment: string
  // Empty uses each person's default.
  defaultContextTargets: DefaultContextTarget[]
  description: string
  identityColor: string
  instructions: string
  isActive: "true" | "false"
  // The built-in agent saves only workspace instructions, model, policies, and availability.
  isBuiltin: boolean
  isFavorite: "true" | "false"
  maxSteps: string
  metadataJson: Record<string, unknown>
  modelSelection: string
  modelSettings: Record<string, unknown>
  name: string
  progressReviewsEnabled: "true" | "false"
  subagentsEnabled: boolean
  thinking: ThinkingSelection
  // Workspace policy, else the tool's own default; saved modes that match are not overrides.
  toolDefaultPolicies: Record<string, ToolCatalogPolicy>
  toolModes: Record<string, RuntimeToolMode>
}

export type AgentFormValidationEntry = FormValidationEntry

export type AgentFormFieldSetter = <K extends keyof AgentFormState>(
  field: K,
  value: AgentFormState[K]
) => void

export type ModelOption = {
  label: string
  value: string
}

export type ProviderOption = ModelOption

export type ModelTypeSelection =
  typeof AUTOMATIC_MODEL_TYPE_SELECTION | typeof CUSTOM_MODEL_TYPE_SELECTION | ModelType

export type ModelTypeOption = {
  description: string
  label: string
  value: Exclude<ModelTypeSelection, "custom">
}

export type SimpleModelSelection = {
  modelType: ModelTypeSelection
  provider: string | null
  selectedLabel: string
}

type ModelSelection = {
  azure_deployment: string | null
  model: string | null
  model_provider: string | null
}

export function initialAgentFormState(
  agent: Agent | null,
  toolCatalog: ToolCatalogEntry[]
): AgentFormState {
  return {
    allTools: agent?.all_tools ?? false,
    allowedAgentIds: agent?.allowed_agent_ids ?? [],
    azureDeployment: agent?.azure_deployment ?? "",
    defaultContextTargets: agent?.default_active_context?.targets ?? [],
    description: agent?.description ?? "",
    identityColor: identityColorFromMetadata(agent?.metadata ?? null),
    instructions: agent?.instructions ?? "",
    isActive: agent?.is_active === false ? "false" : "true",
    isBuiltin: agent?.is_builtin ?? false,
    isFavorite: agent?.is_favorite ? "true" : "false",
    maxSteps: String(agent?.max_steps ?? 20),
    metadataJson: { ...(agent?.metadata ?? {}) },
    modelSelection: modelSelectionFromAgent(agent),
    modelSettings: { ...(agent?.model_settings ?? {}) },
    name: agent?.name ?? "",
    progressReviewsEnabled: agent?.progress_reviews_enabled === false ? "false" : "true",
    subagentsEnabled: agent?.subagents_enabled ?? false,
    thinking: thinkingSelectionFromSettings(agent?.model_settings ?? null),
    toolDefaultPolicies: toolDefaultPolicies(toolCatalog, agent),
    toolModes: initialToolModes(toolCatalog, agent),
  }
}

export function buildModelOptions(
  catalog: ModelCatalogResponse,
  agent: Agent | null
): ModelOption[] {
  const options: ModelOption[] = [
    {
      value: DEFAULT_MODEL_SELECTION,
      label: catalog.defaults.agent_model
        ? `Workspace default (${modelDisplayName(catalog, catalog.defaults.agent_model) ?? catalog.defaults.agent_model})`
        : "Workspace default",
    },
    ...catalog.models.map((model) => ({
      value: model.id,
      label: modelDisplayName(catalog, model.id) ?? model.id,
    })),
  ]

  const currentSelection = modelSelectionFromAgent(agent)
  if (
    currentSelection !== DEFAULT_MODEL_SELECTION &&
    !options.some((option) => option.value === currentSelection)
  ) {
    options.splice(1, 0, {
      value: currentSelection,
      label: `Current override (${currentSelection})`,
    })
  }

  return options
}

export function buildProviderOptions(catalog: ModelCatalogResponse): ProviderOption[] {
  return catalog.providers
    .filter((provider) => provider.configured && provider.model_count > 0)
    .map((provider) => ({ label: providerDisplayName(provider), value: provider.provider }))
}

export function buildModelTypeOptions(
  catalog: ModelCatalogResponse,
  providerName: string
): ModelTypeOption[] {
  const provider = catalog.providers.find((candidate) => candidate.provider === providerName)
  const options: ModelTypeOption[] = []

  if (catalog.defaults.agent_model) {
    options.push({
      value: AUTOMATIC_MODEL_TYPE_SELECTION,
      label: "Automatic (recommended)",
      description: `Workspace default (${modelDisplayName(catalog, catalog.defaults.agent_model) ?? catalog.defaults.agent_model}).`,
    })
  }

  for (const option of MODEL_TYPE_OPTIONS) {
    if (provider?.model_type_defaults[option.value]) {
      options.push(option)
    }
  }

  return options
}

export function modelSelectionForType(
  catalog: ModelCatalogResponse,
  providerName: string,
  modelType: Exclude<ModelTypeSelection, "custom">
): string | null {
  if (modelType === AUTOMATIC_MODEL_TYPE_SELECTION) {
    return DEFAULT_MODEL_SELECTION
  }

  const provider = catalog.providers.find((candidate) => candidate.provider === providerName)
  return provider?.model_type_defaults[modelType] ?? null
}

export function modelSelectionForProvider(
  catalog: ModelCatalogResponse,
  providerName: string,
  currentSelection: string
): string {
  const simpleSelection = simpleSelectionFromModel(catalog, currentSelection)
  const requestedType =
    simpleSelection.modelType === AUTOMATIC_MODEL_TYPE_SELECTION ||
    simpleSelection.modelType === CUSTOM_MODEL_TYPE_SELECTION
      ? "standard"
      : simpleSelection.modelType
  const provider = catalog.providers.find((candidate) => candidate.provider === providerName)

  return (
    provider?.model_type_defaults[requestedType] ??
    provider?.model_type_defaults.standard ??
    currentSelection
  )
}

export function simpleSelectionFromModel(
  catalog: ModelCatalogResponse,
  modelSelection: string
): SimpleModelSelection {
  if (modelSelection === DEFAULT_MODEL_SELECTION) {
    return {
      modelType: AUTOMATIC_MODEL_TYPE_SELECTION,
      provider: providerFromQualifiedId(catalog.defaults.agent_model),
      selectedLabel: "Automatic (recommended)",
    }
  }

  const providerName = providerFromQualifiedId(modelSelection)
  const provider = catalog.providers.find((candidate) => candidate.provider === providerName)
  const modelType = MODEL_TYPE_OPTIONS.find(
    (option) => provider?.model_type_defaults[option.value] === modelSelection
  )?.value

  if (modelType) {
    return {
      modelType,
      provider: providerName,
      selectedLabel:
        MODEL_TYPE_OPTIONS.find((option) => option.value === modelType)?.label ?? modelType,
    }
  }

  const modelLabel = modelDisplayName(catalog, modelSelection) ?? modelSelection
  return {
    modelType: CUSTOM_MODEL_TYPE_SELECTION,
    provider: providerName,
    selectedLabel: `Custom (${modelLabel})`,
  }
}

function providerFromQualifiedId(qualifiedId: string | null): string | null {
  if (!qualifiedId) {
    return null
  }

  const separatorIndex = qualifiedId.indexOf(":")
  return separatorIndex > 0 ? qualifiedId.slice(0, separatorIndex) : null
}

export function buildAgentPayload(
  state: AgentFormState,
  mode: "create"
): AgentCreateRequest | string
export function buildAgentPayload(state: AgentFormState, mode: "edit"): AgentUpdateRequest | string
export function buildAgentPayload(
  state: AgentFormState,
  _mode: "create" | "edit"
): AgentCreateRequest | AgentUpdateRequest | string {
  const name = state.name.trim()
  const instructions = state.instructions.trim()
  const validationEntries = validateAgentFormState(state)
  const maxSteps = parseMaxSteps(state.maxSteps)
  const modelSelection = parseModelSelection(state.modelSelection, state.azureDeployment)

  const firstValidationEntry = validationEntries[0]
  if (firstValidationEntry) {
    return firstValidationEntry.message
  }
  if (typeof maxSteps === "string") {
    return maxSteps
  }
  if (typeof modelSelection === "string") {
    return modelSelection
  }

  const toolPayload = buildToolPayload(state)
  const modelSettings = buildModelSettings(state)
  const defaultActiveContext =
    state.defaultContextTargets.length > 0 ? { targets: state.defaultContextTargets } : null
  if (state.isBuiltin) {
    return {
      azure_deployment: modelSelection.azure_deployment,
      default_active_context: defaultActiveContext,
      instructions,
      is_active: state.isActive === "true",
      is_favorite: state.isFavorite === "true",
      model: modelSelection.model,
      model_provider: modelSelection.model_provider,
      model_settings: modelSettings,
      tool_policies: toolPayload.tool_policies,
    }
  }
  const basePayload = {
    allowed_agent_ids: state.allowedAgentIds,
    azure_deployment: modelSelection.azure_deployment,
    default_active_context: defaultActiveContext,
    description: optionalText(state.description),
    instructions,
    is_active: state.isActive === "true",
    is_favorite: state.isFavorite === "true",
    max_steps: maxSteps,
    metadata: buildMetadataJson(state),
    model: modelSelection.model,
    model_provider: modelSelection.model_provider,
    model_settings: modelSettings,
    name,
    progress_reviews_enabled: state.progressReviewsEnabled === "true",
    subagents_enabled: state.subagentsEnabled,
    ...toolPayload,
  }

  return basePayload
}

export function validateAgentFormState(state: AgentFormState): AgentFormValidationEntry[] {
  const entries: AgentFormValidationEntry[] = []

  if (!state.isBuiltin && !state.name.trim()) {
    entries.push({
      fieldId: "agent-name",
      label: "Name",
      message: "Name is required.",
    })
  }

  if (!state.isBuiltin && !state.instructions.trim()) {
    entries.push({
      fieldId: "agent-instructions",
      label: "Instructions",
      message: "Instructions are required.",
    })
  }

  const maxSteps = parseMaxSteps(state.maxSteps)
  if (typeof maxSteps === "string") {
    entries.push({
      fieldId: "agent-max-steps",
      label: "Max steps",
      message: maxSteps,
    })
  }

  const modelSelection = parseModelSelection(state.modelSelection, state.azureDeployment)
  if (typeof modelSelection === "string") {
    entries.push({
      fieldId: "agent-model",
      label: "Model",
      message: modelSelection,
    })
  }

  return entries
}

export function isAgentFormDirty(current: AgentFormState, initial: AgentFormState) {
  return (
    current.name !== initial.name ||
    current.description !== initial.description ||
    current.instructions !== initial.instructions ||
    current.modelSelection !== initial.modelSelection ||
    current.azureDeployment !== initial.azureDeployment ||
    current.allTools !== initial.allTools ||
    current.subagentsEnabled !== initial.subagentsEnabled ||
    current.maxSteps !== initial.maxSteps ||
    current.progressReviewsEnabled !== initial.progressReviewsEnabled ||
    current.isActive !== initial.isActive ||
    current.isFavorite !== initial.isFavorite ||
    current.thinking !== initial.thinking ||
    current.identityColor !== initial.identityColor ||
    activeContextTargetsKey(current.defaultContextTargets) !==
      activeContextTargetsKey(initial.defaultContextTargets) ||
    !stringArraysEqual(current.allowedAgentIds, initial.allowedAgentIds) ||
    !toolModesEqual(current.toolModes, initial.toolModes) ||
    JSON.stringify(current.modelSettings) !== JSON.stringify(initial.modelSettings)
  )
}

export function setAllTools(
  state: AgentFormState,
  catalog: ToolCatalogEntry[],
  enabled: boolean
): AgentFormState {
  const toolModes: Record<string, RuntimeToolMode> = enabled
    ? hiddenSelectedModes(state, catalog)
    : {}
  for (const tool of catalog) {
    toolModes[tool.name] = enabled ? enabledToolMode(state, tool) : "off"
  }
  return { ...state, allTools: enabled, toolModes }
}

// Keep selected tools missing from the catalog so their saved overrides survive enabling all tools.
function hiddenSelectedModes(
  state: AgentFormState,
  catalog: ToolCatalogEntry[]
): Record<string, RuntimeToolMode> {
  const catalogNames = new Set(catalog.map((tool) => tool.name))
  return Object.fromEntries(
    Object.entries(state.toolModes).filter(
      ([toolName, mode]) => mode !== "off" && !catalogNames.has(toolName)
    )
  )
}

// Keep a tool's current mode so policy overrides survive enabling all tools.
function enabledToolMode(state: AgentFormState, tool: ToolCatalogEntry): RuntimeToolMode {
  const current = state.toolModes[tool.name] ?? "off"
  return current === "off" ? (state.toolDefaultPolicies[tool.name] ?? tool.default_policy) : current
}

function initialToolModes(
  catalog: ToolCatalogEntry[],
  agent: Agent | null
): Record<string, RuntimeToolMode> {
  if (agent?.all_tools) {
    return initialAllToolModes(catalog, agent)
  }

  const policies = agent?.tool_policies ?? {}
  const catalogByName = new Map(catalog.map((tool) => [tool.name, tool]))
  const toolModes: Record<string, RuntimeToolMode> = {}

  for (const toolName of agent?.tool_names ?? []) {
    const tool = catalogByName.get(toolName)
    const defaultPolicy = tool
      ? (tool.workspace_policy ?? tool.default_policy)
      : UNAVAILABLE_TOOL_POLICY
    toolModes[toolName] = policies[toolName] ?? defaultPolicy
  }

  for (const tool of catalog) {
    if (!Object.hasOwn(toolModes, tool.name)) {
      toolModes[tool.name] = "off"
    }
  }

  return toolModes
}

// Derive from exclusions, not the resolved tool_names snapshot, so newer catalog tools stay on.
function initialAllToolModes(
  catalog: ToolCatalogEntry[],
  agent: Agent
): Record<string, RuntimeToolMode> {
  const policies = agent.tool_policies ?? {}
  const toolModes: Record<string, RuntimeToolMode> = {}

  for (const toolName of agent.excluded_tool_names) {
    toolModes[toolName] = "off"
  }
  for (const tool of catalog) {
    if (!Object.hasOwn(toolModes, tool.name)) {
      toolModes[tool.name] = policies[tool.name] ?? tool.workspace_policy ?? tool.default_policy
    }
  }
  // Hidden tools keep only a saved override.
  for (const [toolName, policy] of Object.entries(policies)) {
    if (!Object.hasOwn(toolModes, toolName)) {
      toolModes[toolName] = policy
    }
  }

  return toolModes
}

function stringArraysEqual(left: string[], right: string[]) {
  if (left.length !== right.length) {
    return false
  }

  return left.every((value, index) => value === right[index])
}

function toolModesEqual(
  left: Record<string, RuntimeToolMode>,
  right: Record<string, RuntimeToolMode>
) {
  const keys = new Set([...Object.keys(left), ...Object.keys(right)])
  for (const key of keys) {
    if (left[key] !== right[key]) {
      return false
    }
  }
  return true
}

function modelSelectionFromAgent(agent: Agent | null) {
  if (!agent?.model_provider || !agent.model) {
    return DEFAULT_MODEL_SELECTION
  }

  return `${agent.model_provider}:${agent.model}`
}

function thinkingSelectionFromSettings(
  modelSettings: Record<string, unknown> | null
): ThinkingSelection {
  const value = modelSettings?.["thinking"]
  if (value === true) {
    return "true"
  }
  if (value === false) {
    return "false"
  }
  if (typeof value === "string" && isThinkingSelection(value)) {
    return value
  }

  return THINKING_DEFAULT
}

function isThinkingSelection(value: string): value is ThinkingSelection {
  return THINKING_OPTIONS.some((option) => option.value === value)
}

function toolDefaultPolicies(
  catalog: ToolCatalogEntry[],
  agent: Agent | null
): Record<string, ToolCatalogPolicy> {
  const defaults: Record<string, ToolCatalogPolicy> = Object.fromEntries(
    catalog.map((tool) => [tool.name, tool.workspace_policy ?? tool.default_policy])
  )
  // Hidden tools have no catalog default; treat their shown mode as the default so an
  // inherited policy is not saved as an override.
  for (const toolName of agent?.tool_names ?? []) {
    if (!Object.hasOwn(defaults, toolName) && !agent?.tool_policies?.[toolName]) {
      defaults[toolName] = UNAVAILABLE_TOOL_POLICY
    }
  }
  return defaults
}

function buildToolPayload(state: AgentFormState) {
  const selectedNames: string[] = []
  const excludedNames: string[] = []
  const toolPolicies: Record<string, ToolPolicyValue> = {}

  for (const [toolName, mode] of Object.entries(state.toolModes)) {
    if (mode === "off") {
      excludedNames.push(toolName)
      continue
    }

    selectedNames.push(toolName)
    if (state.toolDefaultPolicies[toolName] !== mode) {
      toolPolicies[toolName] = mode
    }
  }

  return {
    all_tools: state.allTools,
    excluded_tool_names: state.allTools ? excludedNames : [],
    tool_names: state.allTools ? [] : selectedNames,
    tool_policies: Object.keys(toolPolicies).length > 0 ? toolPolicies : null,
  }
}

function identityColorFromMetadata(metadata: Record<string, unknown> | null): string {
  const colorIndex = agentIdentityColorIndex(metadata)
  return colorIndex === null ? IDENTITY_COLOR_AUTO : String(colorIndex + 1)
}

function buildMetadataJson(state: AgentFormState) {
  const metadata = { ...state.metadataJson }

  if (state.identityColor === IDENTITY_COLOR_AUTO) {
    delete metadata["identity_color"]
  } else {
    metadata["identity_color"] = Number(state.identityColor)
  }

  return Object.keys(metadata).length > 0 ? metadata : null
}

function buildModelSettings(state: AgentFormState) {
  const modelSettings = { ...state.modelSettings }

  if (state.thinking === THINKING_DEFAULT) {
    delete modelSettings["thinking"]
  } else if (state.thinking === "true") {
    modelSettings["thinking"] = true
  } else if (state.thinking === "false") {
    modelSettings["thinking"] = false
  } else {
    modelSettings["thinking"] = state.thinking
  }

  return Object.keys(modelSettings).length > 0 ? modelSettings : null
}

function parseMaxSteps(rawValue: string): number | null | string {
  const value = rawValue.trim()
  if (!value) {
    return null
  }

  const parsed = Number(value)
  if (!Number.isInteger(parsed) || parsed < 1 || parsed > 100) {
    return "Max steps must be a whole number from 1 to 100."
  }

  return parsed
}

function parseModelSelection(value: string, azureDeployment: string): ModelSelection | string {
  if (value === DEFAULT_MODEL_SELECTION) {
    return { azure_deployment: null, model: null, model_provider: null }
  }

  const separatorIndex = value.indexOf(":")
  if (separatorIndex <= 0 || separatorIndex === value.length - 1) {
    return "Model selection is invalid."
  }

  const provider = value.slice(0, separatorIndex)
  const model = value.slice(separatorIndex + 1)
  return {
    azure_deployment: provider === "azure" ? optionalText(azureDeployment) : null,
    model,
    model_provider: provider,
  }
}

function optionalText(value: string) {
  const normalized = value.trim()
  return normalized ? normalized : null
}
