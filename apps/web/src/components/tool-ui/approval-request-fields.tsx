// apps/web/src/components/tool-ui/approval-request-fields.tsx

import { use, useEffect, useRef, useState, type ChangeEvent } from "react"
import { ChevronDownIcon } from "lucide-react"

import { EmailEditor } from "@/components/editor/email-editor"
import { MarkdownEditor } from "@/components/editor/markdown-editor"
import { ApprovalStaticField } from "@/components/tool-ui/approval-static-field"
import { EntityFieldInput } from "@/components/tool-ui/entity-field-input"
import type {
  ApprovalDecision,
  ApprovalFallbackField,
  ApprovalField,
} from "@/components/tool-ui/approval-types"
import type {
  EditedKeyValue,
  EditedRecords,
  EditedValue,
  EditedValues,
} from "@/components/tool-ui/edited-values"
import {
  editableScalarOrListValue,
  isEditedScalar,
  isScalarOrListField,
  isStringList,
} from "@/components/tool-ui/field-edit-values"
import {
  resolveToolField,
  type ToolFieldFormat,
  type ToolFieldWidth,
} from "@/components/tool-ui/field-resolution"
import {
  fieldLabelClass,
  fieldWellClass,
  readOnlyFieldWellClass,
} from "@/components/tool-ui/field-styles"
import { KeyValueFieldInput } from "@/components/tool-ui/keyvalue-field-input"
import { ListFieldInput } from "@/components/tool-ui/list-field-input"
import { RecordsFieldInput } from "@/components/tool-ui/records-field-input"
import {
  recordRowsValidity,
  withoutNullRecordCells,
} from "@/components/tool-ui/records-field-values"
import { ScalarFieldInput } from "@/components/tool-ui/scalar-field-input"
import {
  availableFieldOptions,
  fieldOptionLabel,
  reconcileFieldOptionEdits,
} from "@/components/tool-ui/field-options"
import { Button } from "@/components/ui/button"
import { Field, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { isRecord } from "@/lib/guards"
import { cn } from "@/lib/utils"
import { ToolConversationContext } from "@/components/tool-ui/tool-conversation-context"

const NOOP_ENTITY_VALIDITY = () => undefined

export function ApprovalRequestFields({
  activityId,
  args,
  decision,
  disabled,
  fallbackFields,
  fields,
  onEditsChange,
  onEntityValidityChange = NOOP_ENTITY_VALIDITY,
  toolName = "",
}: {
  activityId: string
  args: unknown
  decision: ApprovalDecision
  disabled: boolean
  fallbackFields: ApprovalFallbackField[]
  fields: ApprovalField[]
  onEditsChange: (edits: EditedValues) => void
  onEntityValidityChange?: (key: string, valid: boolean) => void
  toolName?: string
}) {
  const [revealedFields, setRevealedFields] = useState<Set<string>>(() => new Set())
  const [clearedEntityFields, setClearedEntityFields] = useState<Set<string>>(() => new Set())
  const focusFieldKey = useRef<string | null>(null)
  const conversationId = use(ToolConversationContext)

  if (fields.length === 0 || !isRecord(args)) {
    return fallbackFields.length > 0 ? (
      <div className="grid min-w-0 gap-3 sm:grid-flow-dense sm:grid-cols-6">
        {fallbackFields.map((field) => (
          <div className={fieldSpanClass(field.format)} key={field.key}>
            <ApprovalStaticField field={field} />
          </div>
        ))}
      </div>
    ) : null
  }

  const lockedRecord = resolveLockedRecord(args, decision.edits)
  const applyFieldEdit = (key: string, nextValue: EditedValue) => {
    const dependentKeys = new Set(
      fields
        .filter((candidate) => candidate.depends_on?.includes(key))
        .map((candidate) => candidate.key)
    )
    setClearedEntityFields((current) => {
      const next = new Set(current)
      next.delete(key)
      for (const dependentKey of dependentKeys) {
        next.add(dependentKey)
      }
      return next
    })
    onEditsChange(
      reconcileFieldOptionEdits(
        fields,
        args,
        Object.fromEntries(
          Object.entries({ ...decision.edits, [key]: nextValue }).filter(
            ([candidateKey]) => !dependentKeys.has(candidateKey)
          )
        ),
        key
      )
    )
  }
  return (
    <div className="grid min-w-0 gap-3 sm:grid-flow-dense sm:grid-cols-6">
      {fields.map((field) => {
        // Only the provider's own approval editor shows and changes structured arguments.
        if (field.format === "structured") return null
        const options = availableFieldOptions(field, lockedRecord, fields)
        const rawValue = args[field.key]
        const originalValue = editableValue(field, rawValue)
        const optionalEntity =
          (field.format === "entity" || field.format === "entity_list") && field.secondary
        const editable =
          field.editable && (originalValue !== null || (optionalEntity && rawValue == null))
        const value = clearedEntityFields.has(field.key)
          ? field.format === "entity_list"
            ? []
            : null
          : Object.hasOwn(decision.edits, field.key)
            ? decision.edits[field.key]
            : originalValue
        const isEmptySecondary =
          field.secondary && field.format !== "boolean" && isEmptyEditedValue(value)
        const isRevealed = revealedFields.has(field.key)

        if (decision.decision !== "pending") {
          const resolved = resolveApprovalField(field, lockedRecord[field.key])
          return resolved ? (
            <div className={fieldSpanClass(field.format, field.width)} key={field.key}>
              <ApprovalStaticField field={resolved} />
            </div>
          ) : null
        }
        if (field.secondary && rawValue == null && !editable) {
          return null
        }
        if (isEmptySecondary && !isRevealed && !field.show_empty) {
          return editable ? (
            <Button
              className={cn(
                "text-muted-foreground w-fit px-0",
                fieldSpanClass(field.format, field.width)
              )}
              disabled={disabled}
              key={field.key}
              onClick={() => {
                focusFieldKey.current = field.key
                setRevealedFields((current) => new Set(current).add(field.key))
              }}
              size="sm"
              type="button"
              variant="ghost"
            >
              + Add {field.label}
            </Button>
          ) : null
        }
        if (!editable) {
          const resolved = resolveApprovalField(field, rawValue)
          return resolved ? (
            <div className={fieldSpanClass(field.format, field.width)} key={field.key}>
              <ApprovalStaticField field={resolved} />
            </div>
          ) : null
        }
        if ((field.format === "entity" || field.format === "entity_list") && !conversationId) {
          return (
            <UnavailableEntityField
              field={field}
              key={field.key}
              onValidityChange={onEntityValidityChange}
            />
          )
        }

        const id = `${activityId}-${field.key}-edit`
        const focusRef = (node: HTMLElement | null) => {
          if (node && focusFieldKey.current === field.key) {
            focusFieldKey.current = null
            node.focus()
          }
        }
        return (
          <Field
            className={cn("gap-1", fieldSpanClass(field.format, field.width))}
            data-disabled={disabled}
            orientation={field.format === "boolean" ? "horizontal" : "vertical"}
            key={field.key}
          >
            <div className="flex items-center justify-between gap-2">
              <FieldLabel
                className={fieldLabelClass}
                htmlFor={field.format === "records" || field.format === "markdown" ? undefined : id}
                id={`${id}-label`}
              >
                {field.label}
              </FieldLabel>
              {field.secondary && isRevealed ? (
                <Button
                  className="h-auto px-1 py-0 text-xs"
                  disabled={disabled}
                  onClick={() => {
                    if (optionalEntity) applyFieldEdit(field.key, null)
                    else onEditsChange(withoutEdit(decision.edits, field.key))
                    setRevealedFields((current) => {
                      const next = new Set(current)
                      next.delete(field.key)
                      return next
                    })
                  }}
                  size="sm"
                  type="button"
                  variant="ghost"
                >
                  Remove
                </Button>
              ) : null}
            </div>
            {(field.format === "entity" || field.format === "entity_list") && conversationId ? (
              <EntityFieldInput
                conversationId={conversationId}
                dependentArgs={lockedRecord}
                disabled={disabled}
                field={field}
                id={id}
                inputRef={focusRef}
                onChange={(nextValue) => {
                  applyFieldEdit(field.key, nextValue)
                }}
                onValidityChange={onEntityValidityChange}
                toolName={toolName}
                value={value}
              />
            ) : field.options.length > 0 && typeof value === "string" ? (
              <Select<string>
                disabled={disabled || options.length === 0}
                onValueChange={(nextValue) => {
                  if (nextValue !== null) {
                    applyFieldEdit(field.key, nextValue)
                  }
                }}
                value={options.includes(value) ? value : null}
              >
                <SelectTrigger className={cn(fieldWellClass, "h-8")} id={id} ref={focusRef}>
                  <SelectValue placeholder={field.placeholder || "Choose an option"} />
                </SelectTrigger>
                <SelectContent align="start">
                  <SelectGroup>
                    {options.map((option) => (
                      <SelectItem
                        key={option}
                        label={fieldOptionLabel(option, field.option_labels)}
                        value={option}
                      >
                        {fieldOptionLabel(option, field.option_labels)}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
            ) : field.format === "list" && isStringList(value) ? (
              <ListFieldInput
                ariaLabel={field.label}
                disabled={disabled}
                id={id}
                onChange={(nextValue) => {
                  applyFieldEdit(field.key, nextValue)
                }}
                {...(field.placeholder ? { placeholder: field.placeholder } : {})}
                value={value}
              />
            ) : field.format === "keyvalue" && isEditedKeyValue(value) ? (
              <KeyValueFieldInput
                disabled={disabled}
                id={id}
                lockedEntries={lockedKeyValueEntries(rawValue)}
                onChange={(nextValue) => {
                  applyFieldEdit(field.key, nextValue)
                }}
                value={value}
              />
            ) : field.format === "records" && isEditedRecords(value, field) ? (
              <RecordsFieldInput
                columns={field.columns ?? []}
                disabled={disabled}
                id={id}
                labelId={`${id}-label`}
                minRows={field.min_rows}
                onChange={(nextValue) => {
                  applyFieldEdit(field.key, nextValue)
                }}
                value={value}
              />
            ) : ["number", "boolean", "datetime"].includes(field.format) ? (
              <ScalarFieldInput
                disabled={disabled}
                format={field.format}
                id={id}
                onChange={(nextValue) => {
                  applyFieldEdit(field.key, nextValue)
                }}
                onClear={() => {
                  onEditsChange(withoutEdit(decision.edits, field.key))
                }}
                focusRef={focusRef}
                rawValue={rawValue}
                value={value}
              />
            ) : field.format === "html" && typeof value === "string" ? (
              <EmailEditor
                disabled={disabled}
                id={id}
                label={field.label}
                onChange={(nextValue) => {
                  applyFieldEdit(field.key, nextValue)
                }}
                value={value}
              />
            ) : field.format === "markdown" && typeof value === "string" ? (
              <MarkdownEditor
                className="mdx-scroll"
                disabled={disabled}
                focusRef={focusRef}
                id={id}
                label={field.label}
                onChange={(nextValue) => {
                  applyFieldEdit(field.key, nextValue)
                }}
                value={value}
              />
            ) : typeof value === "string" && (field.format === "multiline" || value.length > 80) ? (
              <Textarea
                className={cn(fieldWellClass, "field-sizing-content max-h-96 min-h-24")}
                disabled={disabled}
                id={id}
                onChange={changeHandler(field.key, applyFieldEdit)}
                placeholder={field.placeholder || undefined}
                ref={focusRef}
                value={value}
              />
            ) : typeof value === "string" ? (
              <Input
                className={fieldWellClass}
                disabled={disabled}
                id={id}
                onChange={changeHandler(field.key, applyFieldEdit)}
                placeholder={field.placeholder || undefined}
                ref={focusRef}
                value={value}
              />
            ) : null}
          </Field>
        )
      })}
      {fallbackFields.length > 0 ? (
        <details className="group min-w-0 rounded-md border sm:col-span-2">
          <summary className="focus-visible:ring-ring flex cursor-pointer list-none items-center justify-between gap-3 rounded-md px-3 py-2 text-xs font-medium outline-none focus-visible:ring-2 focus-visible:ring-offset-2 [&::-webkit-details-marker]:hidden">
            <span>
              Other Options
              <span className="text-muted-foreground ml-1.5 font-normal">
                ({String(fallbackFields.length)})
              </span>
            </span>
            <ChevronDownIcon
              aria-hidden="true"
              className="text-muted-foreground size-3.5 transition-transform group-open:rotate-180"
            />
          </summary>
          <div className="grid min-w-0 gap-3 border-t p-3">
            {fallbackFields.map((field) => (
              <ApprovalStaticField field={field} key={field.key} />
            ))}
          </div>
        </details>
      ) : null}
    </div>
  )
}

function UnavailableEntityField({
  field,
  onValidityChange,
}: {
  field: ApprovalField
  onValidityChange: (key: string, valid: boolean) => void
}) {
  useEffect(() => {
    onValidityChange(field.key, false)
    return () => {
      onValidityChange(field.key, true)
    }
  }, [field.key, onValidityChange])

  return (
    <Field className={cn("gap-1", fieldSpanClass(field.format, field.width))} data-disabled>
      <FieldLabel className={fieldLabelClass}>{field.label}</FieldLabel>
      <div className={cn(readOnlyFieldWellClass, "text-muted-foreground flex items-center")}>
        Target unavailable
      </div>
      <p className="text-destructive text-xs">
        This target cannot be verified outside its conversation.
      </p>
    </Field>
  )
}

const FIELD_SPANS: Record<Exclude<ToolFieldWidth, "auto">, string> = {
  full: "sm:col-span-6",
  half: "sm:col-span-3",
  third: "sm:col-span-2",
}
const FULL_WIDTH_FORMATS: readonly ToolFieldFormat[] = [
  "multiline",
  "markdown",
  "html",
  "list",
  "keyvalue",
  "records",
  "entity",
  "entity_list",
]

// Six columns let a tool lay fields out in halves or thirds; auto keeps each format's default.
function fieldSpanClass(format: ToolFieldFormat, width: ToolFieldWidth = "auto"): string {
  if (width !== "auto") return FIELD_SPANS[width]
  return FULL_WIDTH_FORMATS.includes(format) ? FIELD_SPANS.full : FIELD_SPANS.half
}

function editableValue(field: ApprovalField, value: unknown): EditedValue | null {
  const { format } = field
  if (isScalarOrListField(field)) return editableScalarOrListValue(field, value)
  if (format === "keyvalue" && isRecord(value)) {
    return Object.fromEntries(
      Object.entries(value).filter((entry): entry is [string, string | number | boolean] =>
        isEditedScalar(entry[1])
      )
    )
  }
  if (format === "records") {
    const rows = withoutNullRecordCells(value)
    return isEditedRecords(rows, field) ? rows.map((row) => ({ ...row })) : null
  }
  if (format === "entity" && isRecord(value)) {
    return value
  }
  if (format === "entity_list" && Array.isArray(value) && value.every(isRecord)) {
    return value
  }
  return null
}

function resolveApprovalField(field: ApprovalField, value: unknown): ApprovalFallbackField | null {
  const resolved = resolveToolField(field, value)
  if (resolved === null || (!resolved.value.trim() && field.secondary)) {
    return null
  }
  // A decided choice reads the same as it did in the picker.
  return typeof value === "string" && field.options.includes(value)
    ? { ...resolved, value: fieldOptionLabel(value, field.option_labels) }
    : resolved
}

function changeHandler(key: string, applyFieldEdit: (key: string, value: EditedValue) => void) {
  return (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    applyFieldEdit(key, event.currentTarget.value)
  }
}

function isEmptyEditedValue(value: unknown): boolean {
  if (value == null) return true
  if (typeof value === "string") {
    return !value.trim()
  }
  if (Array.isArray(value)) {
    return value.length === 0
  }
  return typeof value === "object" && Object.keys(value).length === 0
}

function isEditedKeyValue(value: unknown): value is EditedKeyValue {
  return value !== null && typeof value === "object" && !Array.isArray(value)
}

function isEditedRecords(value: unknown, field: ApprovalField): value is EditedRecords {
  return recordRowsValidity(value, field.columns, field.min_rows).isRecords
}

function lockedKeyValueEntries(value: unknown): string[] {
  if (!isRecord(value)) {
    return []
  }
  return Object.entries(value).flatMap(([key, item]) => (isEditedScalar(item) ? [] : [key]))
}

function withoutEdit(edits: EditedValues, key: string): EditedValues {
  return Object.fromEntries(Object.entries(edits).filter(([editKey]) => editKey !== key))
}

function resolveLockedRecord(
  args: Record<string, unknown>,
  edits: EditedValues
): Record<string, unknown> {
  const resolved = { ...args }
  for (const [key, edit] of Object.entries(edits)) {
    const original = args[key]
    if (isEditedKeyValue(edit) && isRecord(original)) {
      const complexEntries = Object.entries(original).filter(([, value]) => !isEditedScalar(value))
      resolved[key] = { ...edit, ...Object.fromEntries(complexEntries) }
    } else {
      resolved[key] = edit
    }
  }
  return resolved
}
