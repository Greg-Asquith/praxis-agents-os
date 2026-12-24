// apps/web/src/features/conversations/components/conversation/conversation-composer.tsx

import {
  useId,
  useRef,
  useState,
  type DragEvent,
  type KeyboardEvent,
  type SyntheticEvent,
} from "react"
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query"
import {
  ArrowUpIcon,
  CircleStopIcon,
  Loader2Icon,
  PaperclipIcon,
  PlusIcon,
  SlidersHorizontalIcon,
  UploadCloudIcon,
} from "lucide-react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { AgentIdentityIcon } from "@/features/agents/components/agent-identity-icon"
import { formatAgentModel } from "@/features/agents/components/agent-model-label"
import { agentSelectLabel } from "@/features/agents/components/agent-select-format"
import { AgentSelectItem } from "@/features/agents/components/agent-select-item"
import type { Agent } from "@/features/agents/types"
import {
  chatAttachmentAcceptValue,
  chatAttachmentRefusal,
  MAX_CHAT_ATTACHMENTS,
  uploadChatAttachment,
  type MessageAttachment,
} from "@/features/conversations/attachments"
import { useCancelAgentRunMutation } from "@/features/conversations/api/cancel-run"
import {
  ConversationContextPicker,
  NewConversationContextPicker,
} from "@/features/conversations/components/conversation/conversation-context-picker"
import {
  newConversationActiveContext,
  newConversationContextTargets,
  type NewConversationContextDraft,
} from "@/features/conversations/components/conversation/new-conversation-context"
import { useConversationWorkspace } from "@/features/conversations/conversation-workspace-context"
import type { PendingUserMessage } from "@/features/conversations/message-parts"
import { AttachmentChip } from "./attachment-chip"
import { filesQueryKeys } from "@/features/files/api/list-files"
import type { ModelCatalogResponse } from "@/features/models/types"
import { defaultContextQueryOptions } from "@/features/integrations/api/get-default-context"
import type { ActiveContextSelectionValue } from "@/features/integrations/types"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { getErrorMessage } from "@/lib/api/errors"
import { cn } from "@/lib/utils"

type ConversationComposerProps =
  | {
      mode: "create"
      agents: Agent[]
      modelCatalog: ModelCatalogResponse
      initialAttachment?: MessageAttachment
      initialAgentId?: string
      initialPrompt?: string
      conversationId?: never
      disabledReason?: string | null
      showDisclaimer?: boolean
    }
  | {
      mode: "turn"
      agents?: never
      agent: Agent
      modelCatalog: ModelCatalogResponse
      conversationId: string
      disabledReason?: string | null
      showDisclaimer?: boolean
    }

export type ComposerAttachment = {
  scope?: "platform"
  localId: string
  fileId: string | null
  mediaType: string
  name: string
  sizeBytes: number
  status: "uploading" | "ready"
  uploadPercent?: number
}

export function ConversationComposer(props: ConversationComposerProps) {
  const queryClient = useQueryClient()
  const cancelRunMutation = useCancelAgentRunMutation()
  const attachmentInputId = useId()
  const attachmentInputRef = useRef<HTMLInputElement | null>(null)
  const dragDepthRef = useRef(0)
  const { addPendingUserMessage, removePendingUserMessage, stream } = useConversationWorkspace()
  const activeAgents =
    props.mode === "create" ? props.agents.filter((agent) => agent.is_active) : []
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(() => {
    if (
      props.mode === "create" &&
      props.initialAgentId &&
      activeAgents.some((agent) => agent.id === props.initialAgentId)
    ) {
      return props.initialAgentId
    }
    return null
  })
  const { workspace } = useActiveWorkspace()
  const effectiveSelectedAgentId = selectedAgentId ?? activeAgents[0]?.id ?? ""
  const defaultContextQuery = useQuery({
    ...defaultContextQueryOptions(effectiveSelectedAgentId || null),
    enabled: props.mode === "create",
  })
  const [activeContextDraft, setActiveContextDraft] = useState<NewConversationContextDraft>(null)
  const activeContext = newConversationContextTargets(
    activeContextDraft,
    workspace.id,
    defaultContextQuery.data
  )
  const initialPrompt = props.mode === "create" ? (props.initialPrompt ?? "") : ""
  const [prompt, setPrompt] = useState(initialPrompt)
  const [attachments, setAttachments] = useState<ComposerAttachment[]>(() =>
    props.mode === "create" && props.initialAttachment
      ? [composerAttachmentFromUploaded(props.initialAttachment.fileId, props.initialAttachment)]
      : []
  )
  const [isDraggingFiles, setIsDraggingFiles] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const promptText = prompt.trim()
  const selectedAgent = activeAgents.find((agent) => agent.id === effectiveSelectedAgentId)
  const composerAgent = props.mode === "create" ? selectedAgent : props.agent
  const selectedModelLabel = composerAgent
    ? formatAgentModel(composerAgent, props.modelCatalog)
    : null
  const isCreateWithoutAgent = props.mode === "create" && activeAgents.length === 0
  const videoToolsAvailable = props.modelCatalog.video_tools_available
  const isCurrentStreamBlocking =
    props.mode === "create"
      ? stream.isCreatingConversation
      : stream.isStreaming && stream.conversationId === props.conversationId
  const hasUploadingAttachments = attachments.some(
    (attachment) => attachment.status === "uploading"
  )
  const inputDisabledReason =
    props.disabledReason ??
    (isCreateWithoutAgent ? "No active agents are available." : null) ??
    (isCurrentStreamBlocking ? "The current turn is still running." : null)
  const sendDisabledReason =
    inputDisabledReason ?? (hasUploadingAttachments ? "Files are still uploading." : null)
  const isDisabled =
    Boolean(sendDisabledReason) ||
    isCurrentStreamBlocking ||
    !promptText ||
    (props.mode === "create" && !effectiveSelectedAgentId)
  const canStopStream =
    stream.isStreaming &&
    stream.runId !== null &&
    (stream.status === "queued" || stream.status === "running") &&
    (props.mode === "create"
      ? stream.isCreatingConversation
      : stream.conversationId === props.conversationId)

  function handleActiveContextChange(targets: ActiveContextSelectionValue[]) {
    setActiveContextDraft({ targets, workspaceId: workspace.id })
  }

  function handleSubmit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault()
    void submitMessage()
  }

  async function submitMessage() {
    if (isDisabled || !promptText) {
      return
    }

    const clientMessageId = createClientMessageId()
    const sentAttachments = attachments
    const readyAttachments = sentAttachments
      .filter((attachment) => attachment.status === "ready" && attachment.fileId)
      .map((attachment) => ({
        ...(attachment.scope ? { scope: attachment.scope } : {}),
        fileId: attachment.fileId ?? "",
        mediaType: attachment.mediaType,
        name: attachment.name,
        sizeBytes: attachment.sizeBytes,
      }))
    const pendingMessage: PendingUserMessage = {
      attachments: readyAttachments,
      clientMessageId,
      conversationId: props.mode === "turn" ? props.conversationId : null,
      createdAt: new Date().toISOString(),
      text: promptText,
    }

    setError(null)
    setPrompt("")
    setAttachments([])
    addPendingUserMessage(pendingMessage)

    try {
      if (props.mode === "create") {
        await stream.sendFirstMessage({
          active_context: newConversationActiveContext(
            activeContextDraft,
            workspace.id,
            defaultContextQuery.data
          ),
          agent_id: effectiveSelectedAgentId,
          attachments: readyAttachments.map((attachment) => attachment.fileId),
          client_message_id: clientMessageId,
          user_prompt: promptText,
        })
      } else {
        await stream.sendTurn({
          conversationId: props.conversationId,
          payload: {
            attachments: readyAttachments.map((attachment) => attachment.fileId),
            client_message_id: clientMessageId,
            user_prompt: promptText,
          },
        })
      }
      removePendingUserMessage(clientMessageId)
    } catch (submitError) {
      removePendingUserMessage(clientMessageId)
      setPrompt(promptText)
      setAttachments(sentAttachments)
      setError(getErrorMessage(submitError))
    }
  }

  async function handleStopRun() {
    if (!canStopStream || stream.runId === null) {
      return
    }

    setError(null)
    try {
      await cancelRunMutation.mutateAsync({
        runId: stream.runId,
        conversationId: props.mode === "turn" ? props.conversationId : stream.conversationId,
      })
    } catch (stopError) {
      setError(getErrorMessage(stopError))
    }
  }

  function handleAttachmentFiles(files: FileList | File[] | null) {
    if (!files || files.length === 0) {
      return
    }

    const selectedFiles = Array.from(files)
    const refusal = selectedFiles
      .map((file) => chatAttachmentRefusal(file, videoToolsAvailable))
      .find((message) => message !== null)
    if (refusal) {
      setError(refusal)
      if (attachmentInputRef.current) {
        attachmentInputRef.current.value = ""
      }
      return
    }
    if (attachments.length + selectedFiles.length > MAX_CHAT_ATTACHMENTS) {
      setError(`Attach up to ${String(MAX_CHAT_ATTACHMENTS)} files per message.`)
      if (attachmentInputRef.current) {
        attachmentInputRef.current.value = ""
      }
      return
    }

    setError(null)
    selectedFiles.forEach((file) => {
      void uploadAttachment(file)
    })
    if (attachmentInputRef.current) {
      attachmentInputRef.current.value = ""
    }
  }

  async function uploadAttachment(file: File) {
    const localId = createClientMessageId()
    const initialAttachment: ComposerAttachment = {
      fileId: null,
      localId,
      mediaType: file.type || "application/octet-stream",
      name: file.name,
      sizeBytes: file.size,
      status: "uploading",
    }
    setAttachments((current) => [...current, initialAttachment])
    try {
      const uploaded = await uploadChatAttachment(file, (fraction) => {
        const uploadPercent = Math.floor(fraction * 100)
        setAttachments((current) =>
          current.map((attachment) =>
            attachment.localId === localId && attachment.uploadPercent !== uploadPercent
              ? { ...attachment, uploadPercent }
              : attachment
          )
        )
      })
      setAttachments((current) =>
        current.map((attachment) =>
          attachment.localId === localId
            ? composerAttachmentFromUploaded(localId, uploaded)
            : attachment
        )
      )
      void invalidateUploadedFileQueries(queryClient, uploaded.fileId)
    } catch (uploadError) {
      setAttachments((current) => current.filter((attachment) => attachment.localId !== localId))
      setError(getErrorMessage(uploadError))
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault()
      event.currentTarget.form?.requestSubmit()
    }
  }

  function handlePromptDragEnter(event: DragEvent<HTMLDivElement>) {
    if (inputDisabledReason || !isFileDrag(event)) {
      return
    }

    event.preventDefault()
    dragDepthRef.current += 1
    setIsDraggingFiles(true)
  }

  function handlePromptDragLeave(event: DragEvent<HTMLDivElement>) {
    if (!isDraggingFiles && !isFileDrag(event)) {
      return
    }

    event.preventDefault()
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1)
    if (dragDepthRef.current === 0) {
      setIsDraggingFiles(false)
    }
  }

  function handlePromptDragOver(event: DragEvent<HTMLDivElement>) {
    if (!isFileDrag(event)) {
      return
    }

    event.preventDefault()
    event.dataTransfer.dropEffect = inputDisabledReason ? "none" : "copy"
  }

  function handlePromptDrop(event: DragEvent<HTMLDivElement>) {
    if (!isFileDrag(event)) {
      return
    }

    event.preventDefault()
    dragDepthRef.current = 0
    setIsDraggingFiles(false)

    if (inputDisabledReason) {
      return
    }

    handleAttachmentFiles(event.dataTransfer.files)
  }

  return (
    <form className="flex flex-col gap-2" onSubmit={handleSubmit}>
      {error ? (
        <Alert variant="destructive">
          <AlertTitle>{canStopStream ? "Run not stopped" : "Message not sent"}</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      <div
        className={cn(
          "bg-card focus-within:border-ring/60 focus-within:ring-ring/20 relative rounded-2xl border shadow-xs transition-[border-color,box-shadow] focus-within:ring-3",
          isDraggingFiles && "border-ring ring-ring/40 ring-3"
        )}
        onDragEnter={handlePromptDragEnter}
        onDragLeave={handlePromptDragLeave}
        onDragOver={handlePromptDragOver}
        onDrop={handlePromptDrop}
      >
        {attachments.length > 0 ? (
          <div className="flex flex-wrap gap-2 px-3 pt-3">
            {attachments.map((attachment) => (
              <AttachmentChip
                attachment={attachment}
                key={attachment.localId}
                onRemove={() => {
                  setAttachments((current) =>
                    current.filter((item) => item.localId !== attachment.localId)
                  )
                }}
              />
            ))}
          </div>
        ) : null}

        <label className="sr-only" htmlFor="conversation-prompt">
          {props.mode === "create" ? "First message" : "Message"}
        </label>
        <Textarea
          id="conversation-prompt"
          aria-description="Enter sends. Shift+Enter adds a line."
          className={cn(
            "max-h-52 min-h-11 resize-none border-0 bg-transparent px-4 py-2.5 shadow-none focus-visible:border-transparent focus-visible:ring-0 dark:bg-transparent",
            inputDisabledReason ? "rounded-t-2xl rounded-b-none" : "rounded-2xl"
          )}
          disabled={Boolean(inputDisabledReason)}
          onChange={(event) => {
            setPrompt(event.currentTarget.value)
          }}
          onKeyDown={handleKeyDown}
          placeholder={
            inputDisabledReason ??
            (props.mode === "create"
              ? "Start with a focused prompt for the selected agent."
              : "Send a follow-up prompt.")
          }
          ref={initialPrompt ? focusAtEnd : null}
          rows={2}
          value={prompt}
        />

        <div className="flex min-w-0 items-center gap-1 px-2.5 pb-2">
          <input
            accept={chatAttachmentAcceptValue(videoToolsAvailable)}
            aria-label="Attach Files"
            className="sr-only"
            id={attachmentInputId}
            multiple
            onChange={(event) => {
              handleAttachmentFiles(event.currentTarget.files)
            }}
            ref={attachmentInputRef}
            type="file"
          />
          <Popover>
            <PopoverTrigger
              render={
                <Button
                  aria-label="Message options"
                  className="sm:hidden"
                  size="icon"
                  title="Message options"
                  type="button"
                  variant="ghost"
                />
              }
            >
              <SlidersHorizontalIcon className="size-4" />
            </PopoverTrigger>
            <PopoverContent
              align="start"
              className="w-[min(22rem,calc(100vw-2rem))] gap-3 p-3"
              side="top"
              sideOffset={8}
            >
              <PopoverHeader>
                <PopoverTitle>Message options</PopoverTitle>
                <PopoverDescription>
                  Choose files, agent, and context for this message.
                </PopoverDescription>
              </PopoverHeader>

              <Button
                className="w-full justify-start"
                disabled={
                  Boolean(inputDisabledReason) || attachments.length >= MAX_CHAT_ATTACHMENTS
                }
                onClick={() => {
                  attachmentInputRef.current?.click()
                }}
                type="button"
                variant="outline"
              >
                <PaperclipIcon data-icon="inline-start" />
                Attach files
                {attachments.length > 0 ? (
                  <span className="text-muted-foreground ml-auto text-xs">
                    {attachments.length} of {MAX_CHAT_ATTACHMENTS}
                  </span>
                ) : null}
              </Button>

              <div className="grid gap-1.5">
                <span className="text-muted-foreground px-0.5 text-xs font-medium">Agent</span>
                {props.mode === "create" ? (
                  <ComposerAgentSelect
                    activeAgents={activeAgents}
                    disabled={activeAgents.length === 0 || isCurrentStreamBlocking}
                    id="conversation-agent-mobile"
                    modelCatalog={props.modelCatalog}
                    onValueChange={setSelectedAgentId}
                    selectedAgent={selectedAgent}
                    value={effectiveSelectedAgentId}
                    wide
                  />
                ) : (
                  <div className="bg-muted/50 flex min-w-0 items-center gap-2 rounded-lg border px-2.5 py-2 text-sm">
                    <AgentIdentityIcon
                      agentId={props.agent.id}
                      decorative
                      metadata={props.agent.metadata}
                      name={props.agent.name}
                      size="sm"
                    />
                    <span className="min-w-0 flex-1 truncate">{props.agent.name}</span>
                  </div>
                )}
              </div>

              <div className="grid gap-1.5">
                <span className="text-muted-foreground px-0.5 text-xs font-medium">
                  Active context
                </span>
                <div className="**:data-[slot=popover-trigger]:max-w-none [&>div]:w-full">
                  {props.mode === "create" ? (
                    <NewConversationContextPicker
                      agent={selectedAgent}
                      defaultContext={defaultContextQuery.data}
                      disabled={isCurrentStreamBlocking}
                      onChange={handleActiveContextChange}
                      value={activeContext}
                    />
                  ) : (
                    <ConversationContextPicker conversationId={props.conversationId} />
                  )}
                </div>
              </div>

              {selectedModelLabel ? (
                <div className="flex min-w-0 items-center justify-between gap-3 border-t pt-2 text-xs">
                  <span className="text-muted-foreground">Model</span>
                  <span className="truncate">{selectedModelLabel}</span>
                </div>
              ) : null}
            </PopoverContent>
          </Popover>

          <Button
            aria-label="Attach Files"
            className="hidden sm:inline-flex"
            disabled={Boolean(inputDisabledReason) || attachments.length >= MAX_CHAT_ATTACHMENTS}
            onClick={() => {
              attachmentInputRef.current?.click()
            }}
            size="icon"
            type="button"
            variant="ghost"
          >
            <PlusIcon className="size-4" />
          </Button>

          {props.mode === "create" ? (
            <ComposerAgentSelect
              activeAgents={activeAgents}
              disabled={activeAgents.length === 0 || isCurrentStreamBlocking}
              id="conversation-agent"
              modelCatalog={props.modelCatalog}
              onValueChange={setSelectedAgentId}
              selectedAgent={selectedAgent}
              value={effectiveSelectedAgentId}
            />
          ) : (
            <div className="hidden min-w-0 items-center gap-1.5 px-2 text-sm sm:flex">
              <AgentIdentityIcon
                agentId={props.agent.id}
                decorative
                metadata={props.agent.metadata}
                name={props.agent.name}
                size="sm"
              />
              <span className="max-w-48 truncate">{props.agent.name}</span>
            </div>
          )}

          <div className="hidden min-w-0 items-center sm:flex">
            {props.mode === "create" ? (
              <NewConversationContextPicker
                agent={selectedAgent}
                defaultContext={defaultContextQuery.data}
                disabled={isCurrentStreamBlocking}
                onChange={handleActiveContextChange}
                value={activeContext}
              />
            ) : (
              <ConversationContextPicker conversationId={props.conversationId} />
            )}
          </div>

          <div className="flex min-w-0 items-center gap-1.5 px-1 text-sm sm:hidden">
            {composerAgent ? (
              <>
                <AgentIdentityIcon
                  agentId={composerAgent.id}
                  decorative
                  metadata={composerAgent.metadata}
                  name={composerAgent.name}
                  size="sm"
                />
                <span className="max-w-32 truncate">{composerAgent.name}</span>
              </>
            ) : (
              <span className="text-muted-foreground truncate">No active agents</span>
            )}
          </div>

          <span className="min-w-0 flex-1" />
          {selectedModelLabel ? (
            <span className="text-muted-foreground mr-2 hidden max-w-[40%] truncate text-xs sm:inline">
              {selectedModelLabel}
            </span>
          ) : null}

          {stream.status === "queued" ? (
            <span aria-live="polite" className="text-muted-foreground mr-2 text-xs">
              Starting up...
            </span>
          ) : null}

          {canStopStream ? (
            <Button
              aria-label="Stop"
              className="rounded-full"
              disabled={cancelRunMutation.isPending}
              onClick={() => {
                void handleStopRun()
              }}
              size="icon"
              title="Stop the Current Run"
              type="button"
              variant="outline"
            >
              {cancelRunMutation.isPending ? (
                <Loader2Icon className="size-4 animate-spin" />
              ) : (
                <CircleStopIcon className="size-4" />
              )}
            </Button>
          ) : (
            <Button
              aria-label="Send"
              className="rounded-full"
              disabled={isDisabled}
              size="icon"
              title="Send Message (Enter)"
              type="submit"
            >
              <ArrowUpIcon className="size-4" />
            </Button>
          )}
        </div>

        {isDraggingFiles ? (
          <div
            aria-hidden="true"
            className="border-ring/70 bg-background/80 text-foreground pointer-events-none absolute inset-0 flex items-center justify-center rounded-2xl border border-dashed backdrop-blur-[1px]"
          >
            <div className="bg-background flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium shadow-sm">
              <UploadCloudIcon className="text-muted-foreground size-4" />
              Drop files to attach
            </div>
          </div>
        ) : null}
      </div>

      {props.showDisclaimer !== false ? (
        <p className="text-muted-foreground text-center text-xs">
          Agents can make mistakes. Review important results.
        </p>
      ) : null}
    </form>
  )
}

function ComposerAgentSelect({
  activeAgents,
  disabled,
  id,
  modelCatalog,
  onValueChange,
  selectedAgent,
  value,
  wide = false,
}: {
  activeAgents: Agent[]
  disabled: boolean
  id: string
  modelCatalog: ModelCatalogResponse
  onValueChange: (value: string | null) => void
  selectedAgent: Agent | undefined
  value: string
  wide?: boolean
}) {
  return (
    <Select disabled={disabled} onValueChange={onValueChange} value={value}>
      <SelectTrigger
        aria-label="Agent"
        className={cn(
          "gap-1.5 px-2",
          wide
            ? "w-full justify-between"
            : "hover:bg-muted hidden max-w-48 border-0 shadow-none focus-visible:border-transparent sm:flex"
        )}
        id={id}
        size={wide ? "default" : "sm"}
      >
        <SelectValue placeholder="Select an agent">
          {() =>
            selectedAgent ? (
              <>
                <AgentIdentityIcon
                  agentId={selectedAgent.id}
                  decorative
                  metadata={selectedAgent.metadata}
                  name={selectedAgent.name}
                  size="sm"
                />
                <span className="truncate">{selectedAgent.name}</span>
              </>
            ) : (
              "No active agents"
            )
          }
        </SelectValue>
      </SelectTrigger>
      <SelectContent align="start" className="max-w-[calc(100vw-2rem)] min-w-72">
        <SelectGroup>
          {activeAgents.length === 0 ? (
            <SelectItem value="" disabled>
              No active agents
            </SelectItem>
          ) : (
            activeAgents.map((agent) => {
              const secondary = formatAgentModel(agent, modelCatalog)
              return (
                <SelectItem
                  className="cursor-pointer"
                  key={agent.id}
                  label={agentSelectLabel(agent, secondary)}
                  value={agent.id}
                >
                  <AgentSelectItem agent={agent} secondary={secondary} />
                </SelectItem>
              )
            })
          )}
        </SelectGroup>
      </SelectContent>
    </Select>
  )
}

// Puts the cursor after text that was typed in for the person, ready to finish or send.
function focusAtEnd(textarea: HTMLTextAreaElement | null) {
  textarea?.focus()
  textarea?.setSelectionRange(textarea.value.length, textarea.value.length)
}

function isFileDrag(event: DragEvent<HTMLElement>) {
  return Array.from(event.dataTransfer.types).includes("Files")
}

function createClientMessageId() {
  return globalThis.crypto.randomUUID()
}

function composerAttachmentFromUploaded(
  localId: string,
  attachment: MessageAttachment
): ComposerAttachment {
  return {
    ...(attachment.scope ? { scope: attachment.scope } : {}),
    fileId: attachment.fileId,
    localId,
    mediaType: attachment.mediaType,
    name: attachment.name ?? attachment.mediaType,
    sizeBytes: attachment.sizeBytes ?? 0,
    status: "ready",
  }
}

async function invalidateUploadedFileQueries(queryClient: QueryClient, fileId: string) {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: filesQueryKeys.lists() }),
    queryClient.invalidateQueries({ queryKey: filesQueryKeys.folders() }),
    queryClient.invalidateQueries({ queryKey: filesQueryKeys.detail(fileId) }),
    queryClient.invalidateQueries({ queryKey: filesQueryKeys.revisions(fileId) }),
  ])
}
