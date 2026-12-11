// apps/web/src/features/agents/components/agent-builtin-instructions-section.tsx

import { MarkdownEditor } from "@/components/editor/markdown-editor"
import { FormSection } from "@/components/forms/form-section"
import { MarkdownContent } from "@/components/markdown/markdown-content"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import type {
  AgentFormFieldSetter,
  AgentFormState,
} from "@/features/agents/components/agent-form-model"

export function AgentBuiltinInstructionsSection({
  baseInstructions,
  setField,
  state,
}: {
  baseInstructions: string
  setField: AgentFormFieldSetter
  state: AgentFormState
}) {
  return (
    <FormSection
      description="This agent follows instructions that come with the platform. Add anything specific to your workspace, such as your tone of voice or the clients you work with."
      eyebrow="Instructions"
      title="Workspace instructions"
    >
      <FieldGroup>
        <Field>
          <FieldLabel>Workspace instructions</FieldLabel>
          <MarkdownEditor
            id="agent-instructions"
            className="scroll-mt-20"
            label="Workspace instructions"
            onChange={(instructions) => {
              setField("instructions", instructions)
            }}
            value={state.instructions}
          />
          <FieldDescription>Optional. The agent follows these after its own.</FieldDescription>
        </Field>
        <details className="rounded-md border">
          <summary className="hover:bg-muted/50 cursor-pointer px-3 py-2 text-sm font-medium">
            Instructions from the platform
          </summary>
          <div className="max-h-96 overflow-auto border-t px-3 py-2">
            <MarkdownContent content={baseInstructions} />
          </div>
        </details>
      </FieldGroup>
    </FormSection>
  )
}
