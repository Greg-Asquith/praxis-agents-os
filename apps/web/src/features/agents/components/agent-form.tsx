// apps/web/src/features/agents/components/agent-form.tsx

import { useId, useMemo, useRef, useState, type SyntheticEvent } from "react"

import { FormAlerts } from "@/components/forms/form-alerts"
import { FormWizard, type FormWizardNavigation } from "@/components/forms/form-wizard"
import { AgentAvailabilitySection } from "@/features/agents/components/agent-availability-section"
import { AgentBuiltinInstructionsSection } from "@/features/agents/components/agent-builtin-instructions-section"
import { AgentDefaultContextSection } from "@/features/agents/components/agent-default-context-section"
import { AgentDelegationSection } from "@/features/agents/components/agent-delegation-section"
import {
  buildAgentPayload,
  buildModelOptions,
  initialAgentFormState,
  isAgentFormDirty,
  setAllTools,
  simpleSelectionFromModel,
  validateAgentFormState,
  type AgentFormState,
  type AgentFormValidationEntry,
} from "@/features/agents/components/agent-form-model"
import {
  AGENT_CREATE_STEPS,
  AGENT_EDIT_STEPS,
  BUILTIN_AGENT_MANAGER_STEPS,
  BUILTIN_AGENT_MEMBER_STEPS,
  agentValidationEntriesForStep,
  stepForAgentField,
  type AgentWizardStepId,
} from "@/features/agents/components/agent-form-wizard-config"
import { AgentModelSection } from "@/features/agents/components/agent-model-section"
import { AgentProfileSection } from "@/features/agents/components/agent-profile-section"
import { AgentToolsSection } from "@/features/agents/components/agent-tools-section"
import type { RuntimeToolMode } from "@/features/agents/runtime-tools"
import type { Agent, AgentCreateRequest, AgentUpdateRequest } from "@/features/agents/types"
import type { ModelCatalogResponse } from "@/features/models/types"
import { useToolCatalogQuery } from "@/features/tools/api/list-tool-catalog"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { canManageWorkspace } from "@/features/workspaces/permissions"
import { getErrorMessage } from "@/lib/api/errors"
import { buildFieldErrors } from "@/lib/forms"

type AgentFormProps =
  | {
      mode: "create"
      agents: Agent[]
      cancelLabel: string
      isSubmitting: boolean
      modelCatalog: ModelCatalogResponse
      onSubmit: (payload: AgentCreateRequest) => Promise<void>
    }
  | {
      mode: "edit"
      agent: Agent
      agents: Agent[]
      cancelLabel: string
      isSubmitting: boolean
      modelCatalog: ModelCatalogResponse
      onSubmit: (payload: AgentUpdateRequest) => Promise<void>
    }

export function AgentForm(props: AgentFormProps) {
  const formId = useId()
  const wizardNavigationRef = useRef<FormWizardNavigation<AgentWizardStepId>>(null)
  const agent = props.mode === "edit" ? props.agent : null
  const { data: toolCatalog } = useToolCatalogQuery()
  const { workspace } = useActiveWorkspace()
  const canManageBuiltin = canManageWorkspace(workspace.current_user_role)
  const steps = agent?.is_builtin
    ? canManageBuiltin
      ? BUILTIN_AGENT_MANAGER_STEPS
      : BUILTIN_AGENT_MEMBER_STEPS
    : props.mode === "create"
      ? AGENT_CREATE_STEPS
      : AGENT_EDIT_STEPS
  const initialState = useMemo(
    () => initialAgentFormState(agent, toolCatalog.tools),
    [agent, toolCatalog.tools]
  )
  const [state, setState] = useState<AgentFormState>(() => initialState)
  const [formError, setFormError] = useState<string | null>(null)
  const [validationStep, setValidationStep] = useState<AgentWizardStepId | null>(null)
  const [advancedOpen, setAdvancedOpen] = useState(
    () =>
      simpleSelectionFromModel(props.modelCatalog, initialState.modelSelection).modelType ===
      "custom"
  )
  const modelOptions = useMemo(
    () => buildModelOptions(props.modelCatalog, agent),
    [agent, props.modelCatalog]
  )
  const selectedModelOption =
    modelOptions.find((option) => option.value === state.modelSelection) ?? modelOptions[0]
  const isDirty = props.mode === "edit" ? isAgentFormDirty(state, initialState) : true
  const fullValidationEntries = useMemo(() => validateAgentFormState(state), [state])

  function setField<K extends keyof AgentFormState>(field: K, value: AgentFormState[K]) {
    setState((current) => ({ ...current, [field]: value }))
  }

  function setToolMode(toolName: string, mode: RuntimeToolMode) {
    setToolModes({ [toolName]: mode })
  }

  function setToolModes(modes: Record<string, RuntimeToolMode>) {
    setState((current) => ({
      ...current,
      toolModes: { ...current.toolModes, ...modes },
    }))
  }

  async function handleSubmit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)

    const nextValidationEntries = validateAgentFormState(state)
    if (nextValidationEntries.length > 0) {
      const earliestStep = stepForAgentField(nextValidationEntries[0]?.fieldId)
      if (earliestStep === "model" && hasAdvancedModelFieldError(nextValidationEntries)) {
        setAdvancedOpen(true)
      }
      setValidationStep(earliestStep)
      wizardNavigationRef.current?.goToStep(earliestStep)
      return
    }

    setValidationStep(null)

    try {
      if (props.mode === "create") {
        const payload = buildAgentPayload(state, "create")
        if (typeof payload === "string") {
          setFormError(payload)
          return
        }
        await props.onSubmit(payload)
      } else {
        const payload = buildAgentPayload(state, "edit")
        if (typeof payload === "string") {
          setFormError(payload)
          return
        }
        // Members can only favorite the built-in agent.
        await props.onSubmit(
          state.isBuiltin && !canManageBuiltin
            ? { is_favorite: state.isFavorite === "true" }
            : payload
        )
      }
    } catch (submitError) {
      setFormError(getErrorMessage(submitError))
    }
  }

  function validateStep(stepId: AgentWizardStepId) {
    const stepValidationEntries = agentValidationEntriesForStep(fullValidationEntries, stepId)
    if (stepId === "model" && hasAdvancedModelFieldError(stepValidationEntries)) {
      setAdvancedOpen(true)
    }
    setValidationStep(stepId)
    return stepValidationEntries.length === 0
  }

  return (
    <form
      id={formId}
      noValidate
      onSubmit={(event) => {
        void handleSubmit(event)
      }}
    >
      <FormWizard
        cancelLabel={props.cancelLabel}
        cancelTo="/agents"
        disableSubmit={props.mode === "edit" && !isDirty}
        form={formId}
        isSubmitting={props.isSubmitting}
        navigationRef={wizardNavigationRef}
        pendingLabel={props.mode === "create" ? "Creating" : "Saving"}
        steps={steps}
        submitLabel={props.mode === "create" ? "Create Agent" : "Save Changes"}
        validateStep={validateStep}
      >
        {(activeStepId) => {
          const validationEntries =
            validationStep === activeStepId
              ? agentValidationEntriesForStep(fullValidationEntries, activeStepId)
              : []
          const fieldErrors = buildFieldErrors(validationEntries)

          return (
            <div className="flex flex-col gap-6">
              <FormAlerts
                error={formError}
                errorTitle="Agent not saved"
                validationEntries={validationEntries}
              />
              {activeStepId === "profile" && agent?.is_builtin ? (
                <AgentBuiltinInstructionsSection
                  baseInstructions={agent.base_instructions ?? ""}
                  setField={setField}
                  state={state}
                />
              ) : null}
              {activeStepId === "profile" && !agent?.is_builtin ? (
                <AgentProfileSection
                  fieldErrors={{
                    instructions: fieldErrors["agent-instructions"],
                    name: fieldErrors["agent-name"],
                  }}
                  setField={setField}
                  state={state}
                />
              ) : null}
              {activeStepId === "model" ? (
                <AgentModelSection
                  advancedOpen={advancedOpen}
                  fieldErrors={{
                    maxSteps: fieldErrors["agent-max-steps"],
                    modelSelection: fieldErrors["agent-model"],
                  }}
                  modelCatalog={props.modelCatalog}
                  modelOptions={modelOptions}
                  onAdvancedOpenChange={setAdvancedOpen}
                  selectedModelLabel={selectedModelOption?.label ?? "Workspace default"}
                  setField={setField}
                  state={state}
                />
              ) : null}
              {activeStepId === "tools" ? (
                <>
                  <AgentToolsSection
                    locked={state.isBuiltin}
                    onAllToolsChange={(enabled) => {
                      setState((current) => setAllTools(current, toolCatalog.tools, enabled))
                    }}
                    onToolModeChange={setToolMode}
                    onToolModesChange={setToolModes}
                    state={state}
                    toolCatalog={toolCatalog.tools}
                  />
                  <AgentDefaultContextSection
                    collapsible={props.mode === "create"}
                    onChange={(targets) => {
                      setField("defaultContextTargets", targets)
                    }}
                    targets={state.defaultContextTargets}
                  />
                </>
              ) : null}
              {activeStepId === "collaboration" ? (
                <AgentDelegationSection
                  agents={props.agents}
                  allowedAgentIds={state.allowedAgentIds}
                  currentAgentId={agent?.id ?? null}
                  onAllowedAgentIdsChange={(allowedAgentIds) => {
                    setField("allowedAgentIds", allowedAgentIds)
                  }}
                  onSubagentsEnabledChange={(enabled) => {
                    setField("subagentsEnabled", enabled)
                  }}
                  subagentsEnabled={state.subagentsEnabled}
                />
              ) : null}
              {activeStepId === "availability" && props.mode === "edit" ? (
                <AgentAvailabilitySection
                  isActive={state.isActive}
                  isFavorite={state.isFavorite}
                  onActiveChange={(isActive) => {
                    setField("isActive", isActive)
                  }}
                  onFavoriteChange={(isFavorite) => {
                    setField("isFavorite", isFavorite)
                  }}
                  showStatus={!state.isBuiltin || canManageBuiltin}
                />
              ) : null}
            </div>
          )
        }}
      </FormWizard>
    </form>
  )
}

function hasAdvancedModelFieldError(entries: AgentFormValidationEntry[]) {
  return entries.some(
    (entry) => entry.fieldId === "agent-model" || entry.fieldId === "agent-max-steps"
  )
}
