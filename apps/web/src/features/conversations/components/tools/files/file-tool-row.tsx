// apps/web/src/features/conversations/components/tools/files/file-tool-row.tsx

import {
  CaptionsIcon,
  FileIcon,
  FilePlus2Icon,
  FilesIcon,
  ImageIcon,
  LayersIcon,
  SearchIcon,
  type LucideIcon,
} from "lucide-react"
import type { ReactNode } from "react"

import { FanOutSkeleton } from "@/components/tool-ui/fan-out-shell"
import { DeclinedResult } from "@/components/tool-ui/declined-result"
import { ToolResultCard, type ToolResultDetail } from "@/components/tool-ui/result-card"
import { ToolHeading } from "@/components/tool-ui/tool-heading"
import type { ToolApprovalDecisionControls } from "@/components/tool-ui/approval-card"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { ApprovalDecisionBlock } from "@/features/conversations/components/tool-rows/approval-decision-block"
import { FileEntityRow } from "@/features/conversations/components/tools/files/file-entity-row"
import { ImagePiecesRow } from "@/features/conversations/components/tools/files/image-pieces-row"
import { MessageAttachmentCard } from "@/features/conversations/components/messages/message-attachment-card"
import { MediaInputPreview } from "@/features/conversations/components/tools/files/media-input-preview"
import { ActivityStatusBadge } from "@/features/conversations/components/tool-rows/tool-activity-status"
import type { ToolActivity } from "@/features/conversations/message-parts"
import {
  type ReadFileContentToolResult,
  type ReadFileImageToolResult,
  type ReadFileStatusToolResult,
  type ReadFileUrlToolResult,
  EDIT_IMAGE_TOOL_NAME,
  fileEntityFromReadContentResult,
  fileEntityFromReadImageResult,
  fileEntityFromReadStatusResult,
  fileEntityFromReadUrlResult,
  fileEntityFromRuntimeFile,
  fileEntityFromWriteResult,
  generateImageResult,
  IMAGE_MAP_TOOL_NAME,
  isImageOutputTool,
  isImagePiecesTool,
  listFilesResult,
  LIST_FILES_TOOL_NAME,
  readFileContentResult,
  readFileImageResult,
  readFileStatusResult,
  READ_FILE_TOOL_NAME,
  readFileUrlResult,
  transcribeVideoResult,
  TRANSCRIBE_VIDEO_TOOL_NAME,
  writeFileResult,
  WRITE_FILE_TOOL_NAME,
  SPLIT_IMAGE_LAYERS_TOOL_NAME,
  UPSCALE_IMAGE_TOOL_NAME,
  VECTOR_IMAGE_TOOL_NAME,
  VIDEO_TO_IMAGE_TOOL_NAME,
} from "@/features/conversations/native-tools/file-tools"
import { approvalFallbackFields } from "@/components/tool-ui/approval-fallback-fields"
import { FileContentView } from "@/features/files/components/file-content-view"
import type { ToolUi } from "@/features/tools/types"
import { formatBytes, formatDateTime, formatDuration, pluralize } from "@/lib/format"
import { isRecord } from "@/lib/guards"

type FileToolRowProps = {
  activity: ToolActivity
  approvalDecision?: ToolApprovalDecisionControls
  defaultOpen: boolean
  label?: string
  ui?: ToolUi | null
}

export function FileToolRow({
  activity,
  approvalDecision,
  defaultOpen,
  label = "Save File",
  ui = null,
}: FileToolRowProps) {
  if (
    activity.status === "awaiting_approval" &&
    activity.name === WRITE_FILE_TOOL_NAME &&
    approvalDecision
  ) {
    const fields = ui?.arg_fields ?? []
    const args = isRecord(activity.args) ? activity.args : {}
    const fileId = typeof args["file_id"] === "string" ? args["file_id"] : null
    const name = typeof args["name"] === "string" ? args["name"] : "this file"
    return (
      <ApprovalDecisionBlock
        activity={activity}
        approveLabel={ui?.approve_label ?? "Approve & Save"}
        controls={approvalDecision}
        fallbackFields={approvalFallbackFields(activity.args, fields)}
        fields={fields}
        iconToken={ui?.icon ?? "file-plus"}
        label={label}
        prompt={
          fileId
            ? "The agent wants to update an existing workspace file. Review the target and content details before approving."
            : `The agent wants to create ${name} in your workspace files.`
        }
        title={ui?.approval_title ?? "Save a File"}
      >
        <Badge className="w-fit" variant={fileId ? "warning" : "secondary"}>
          {fileId ? "Updates Existing File" : "Creates New File"}
        </Badge>
      </ApprovalDecisionBlock>
    )
  }
  if (
    activity.status === "awaiting_approval" &&
    (isImageOutputTool(activity.name) || isImagePiecesTool(activity.name)) &&
    approvalDecision
  ) {
    const fields = ui?.arg_fields ?? []
    const mediaKind = activity.name === VIDEO_TO_IMAGE_TOOL_NAME ? "video" : "image"
    // The source images show as previews above, so their fields aren't repeated.
    const visibleFields = fields.filter(
      (field) => field.key !== "file_ids" && field.key !== "file_id"
    )
    return (
      <ApprovalDecisionBlock
        activity={activity}
        approveLabel={ui?.approve_label ?? "Approve & Generate"}
        controls={approvalDecision}
        fallbackFields={approvalFallbackFields(activity.args, fields)}
        fields={visibleFields}
        iconToken={ui?.icon ?? "image"}
        label={label}
        prompt={imageApprovalPrompt(activity.name)}
        title={ui?.approval_title ?? imageToolHeading(activity.name)}
      >
        <div className="flex min-w-0 flex-col gap-3">
          <MediaInputPreview
            args={activity.args}
            {...(activity.name === EDIT_IMAGE_TOOL_NAME ? {} : { field: "file_id" })}
            kind={mediaKind}
          />
          <Badge className="w-fit" variant="secondary">
            {imageApprovalBadge(activity.name)}
          </Badge>
        </div>
      </ApprovalDecisionBlock>
    )
  }
  if (activity.status === "running" || activity.status === "awaiting_approval") {
    const state = filePendingState(activity.name)
    return state ? (
      <FanOutSkeleton
        heading={<ToolHeading icon={state.icon}>{state.heading}</ToolHeading>}
        label={activity.status === "running" ? state.runningLabel : state.waitingLabel}
        {...(activity.progressStage ? { summary: activity.progressStage } : {})}
        running={activity.status === "running"}
      />
    ) : null
  }
  if (
    activity.status === "failed" ||
    activity.status === "denied" ||
    activity.status === "unknown"
  ) {
    return <FileFailureRow activity={activity} />
  }
  if (activity.name === LIST_FILES_TOOL_NAME) {
    return <ListFilesRow activity={activity} defaultOpen={defaultOpen} />
  }
  if (isImageOutputTool(activity.name)) {
    return <GenerateImageRow activity={activity} />
  }
  if (isImagePiecesTool(activity.name)) {
    return <ImagePiecesRow activity={activity} />
  }
  if (activity.name === WRITE_FILE_TOOL_NAME) {
    return <WriteFileRow activity={activity} defaultOpen={defaultOpen} />
  }
  if (activity.name === TRANSCRIBE_VIDEO_TOOL_NAME) {
    return <TranscribeVideoRow activity={activity} defaultOpen={defaultOpen} />
  }
  if (activity.name === READ_FILE_TOOL_NAME) {
    return <ReadFileRow activity={activity} defaultOpen={defaultOpen} />
  }
  return null
}

function ListFilesRow({
  activity,
  defaultOpen,
}: Pick<FileToolRowProps, "activity" | "defaultOpen">) {
  const result = listFilesResult(activity.result)
  if (!result) {
    return null
  }

  const countLabel = `${String(result.total)} ${pluralize(result.total, "File")}`
  return (
    <ToolResultCard
      ariaLabel="Workspace files"
      defaultOpen={defaultOpen}
      details={[{ label: "Files", value: countLabel }]}
      heading={<ToolHeading icon={FilesIcon}>Workspace Files</ToolHeading>}
      trailing={<Badge variant="success">{countLabel}</Badge>}
    >
      <div className="grid min-w-0 gap-4">
        {result.files.length > 0 ? (
          <div className="divide-border divide-y" role="list">
            {result.files.map((file) => (
              <div key={file.id} role="listitem">
                <FileEntityRow file={fileEntityFromRuntimeFile(file)} />
              </div>
            ))}
          </div>
        ) : (
          <p className="text-muted-foreground px-4 py-6 text-center text-sm">
            No workspace files found.
          </p>
        )}
      </div>
    </ToolResultCard>
  )
}

function WriteFileRow({
  activity,
  defaultOpen,
}: Pick<FileToolRowProps, "activity" | "defaultOpen">) {
  const result = writeFileResult(activity.result)
  if (!result) {
    return null
  }

  const file = fileEntityFromWriteResult(result)
  return (
    <ToolResultCard
      ariaLabel={`Saved file ${result.name}`}
      defaultOpen={defaultOpen}
      details={[
        { label: "File", value: result.name },
        { label: "Size", value: formatBytes(result.bytes_written) },
      ]}
      heading={<ToolHeading icon={FilePlus2Icon}>Save File</ToolHeading>}
      trailing={<ActivityStatusBadge status={activity.status} />}
    >
      <FileEntityRow file={file} />
    </ToolResultCard>
  )
}

function TranscribeVideoRow({
  activity,
  defaultOpen,
}: Pick<FileToolRowProps, "activity" | "defaultOpen">) {
  const result = transcribeVideoResult(activity.result)
  if (!result) {
    return null
  }
  return (
    <ToolResultCard
      ariaLabel={`Saved transcript ${result.name}`}
      defaultOpen={defaultOpen}
      details={[
        { label: "Transcript", value: result.name },
        { label: "Length", value: formatDuration(result.duration_ms, "milliseconds") },
        { label: "Words", value: result.word_count.toLocaleString() },
      ]}
      heading={<ToolHeading icon={CaptionsIcon}>Transcribe Video</ToolHeading>}
      trailing={<ActivityStatusBadge status={activity.status} />}
    >
      <FileEntityRow file={{ fileId: result.file_id, name: result.name }} />
    </ToolResultCard>
  )
}

function GenerateImageRow({ activity }: Pick<FileToolRowProps, "activity">) {
  const result = generateImageResult(activity.result)
  if (!result) {
    return null
  }
  return (
    <ToolResultCard
      ariaLabel={`Generated image ${result.name}`}
      defaultOpen
      details={[
        { label: "Image", value: result.name },
        { label: "Dimensions", value: `${String(result.width)} x ${String(result.height)}` },
        { label: "Size", value: formatBytes(result.size_bytes) },
      ]}
      heading={<ToolHeading icon={ImageIcon}>{imageToolHeading(activity.name)}</ToolHeading>}
      trailing={<ActivityStatusBadge status={activity.status} />}
    >
      <MessageAttachmentCard
        attachment={{
          fileId: result.file_id,
          mediaType: result.media_type,
          name: result.name,
          sizeBytes: result.size_bytes,
        }}
      />
    </ToolResultCard>
  )
}

function ReadFileRow({
  activity,
  defaultOpen,
}: Pick<FileToolRowProps, "activity" | "defaultOpen">) {
  const urlResult = readFileUrlResult(activity.result)
  if (urlResult) {
    return <ReadFileUrlRow activity={activity} defaultOpen={defaultOpen} result={urlResult} />
  }
  const contentResult = readFileContentResult(activity.result)
  if (contentResult) {
    return (
      <ReadFileContentRow activity={activity} defaultOpen={defaultOpen} result={contentResult} />
    )
  }
  const statusResult = readFileStatusResult(activity.result)
  if (statusResult) {
    return <ReadFileStatusRow activity={activity} defaultOpen={defaultOpen} result={statusResult} />
  }
  const imageResult = readFileImageResult(activity.result)
  if (imageResult) {
    return <ReadFileImageRow activity={activity} defaultOpen={defaultOpen} result={imageResult} />
  }
  return null
}

function ReadFileUrlRow({
  activity,
  defaultOpen,
  result,
}: Pick<FileToolRowProps, "activity" | "defaultOpen"> & { result: ReadFileUrlToolResult }) {
  return (
    <ReadFileCard
      activity={activity}
      defaultOpen={defaultOpen}
      details={[
        { label: "File", value: result.name },
        { label: "Link Available Until", value: formatDateTime(result.expires_at) },
      ]}
      heading="Load File"
      icon={FileIcon}
    >
      <FileEntityRow file={fileEntityFromReadUrlResult(result)} />
    </ReadFileCard>
  )
}

function ReadFileContentRow({
  activity,
  defaultOpen,
  result,
}: Pick<FileToolRowProps, "activity" | "defaultOpen"> & { result: ReadFileContentToolResult }) {
  const file = fileEntityFromReadContentResult(result)
  const bytesRead = result.end_offset - result.offset
  return (
    <ReadFileCard
      activity={activity}
      defaultOpen={defaultOpen}
      details={[
        ...(result.name ? [{ label: "File", value: result.name }] : []),
        {
          label: "Content Read",
          value: `${formatBytes(bytesRead)} of ${formatBytes(result.total_bytes)}`,
        },
        {
          label: "Range",
          value: `${String(result.offset)}–${String(result.end_offset)} bytes`,
        },
        ...(result.expires_at
          ? [{ label: "Kept Until", value: formatDateTime(result.expires_at), summary: false }]
          : []),
      ]}
      heading="Read File"
      icon={SearchIcon}
    >
      <div className="grid min-w-0 gap-3">
        {file ? <FileEntityRow file={file} /> : null}
        {result.truncated ? (
          <p className="text-muted-foreground text-xs">
            This view is truncated. More content is available.
          </p>
        ) : null}
        {result.hint ? <p className="text-muted-foreground text-xs">{result.hint}</p> : null}
        <FileContentBlock
          mediaType={result.media_type ?? null}
          name={result.name ?? null}
          value={result.content}
        />
      </div>
    </ReadFileCard>
  )
}

function ReadFileStatusRow({
  activity,
  defaultOpen,
  result,
}: Pick<FileToolRowProps, "activity" | "defaultOpen"> & { result: ReadFileStatusToolResult }) {
  return (
    <ReadFileCard
      activity={activity}
      defaultOpen={defaultOpen}
      details={[
        { label: "File", value: result.name },
        { label: "File Status", value: result.status },
      ]}
      heading="Check File"
      icon={FileIcon}
    >
      <div className="grid min-w-0 gap-3">
        <FileEntityRow file={fileEntityFromReadStatusResult(result)} />
        <p className="text-muted-foreground text-sm whitespace-pre-wrap">{result.message}</p>
      </div>
    </ReadFileCard>
  )
}

function ReadFileImageRow({
  activity,
  defaultOpen,
  result,
}: Pick<FileToolRowProps, "activity" | "defaultOpen"> & { result: ReadFileImageToolResult }) {
  return (
    <ReadFileCard
      activity={activity}
      defaultOpen={defaultOpen}
      details={[{ label: "Image", value: result.name }]}
      heading="Read Image"
      icon={ImageIcon}
    >
      <div className="grid min-w-0 gap-3">
        <FileEntityRow file={fileEntityFromReadImageResult(result)} />
        <p className="text-muted-foreground text-sm">The image was shared with the agent.</p>
      </div>
    </ReadFileCard>
  )
}

function ReadFileCard({
  activity,
  children,
  defaultOpen,
  details,
  heading,
  icon,
}: Pick<FileToolRowProps, "activity" | "defaultOpen"> & {
  children: ReactNode
  details: ToolResultDetail[]
  heading: string
  icon: LucideIcon
}) {
  return (
    <ToolResultCard
      ariaLabel={heading}
      defaultOpen={defaultOpen}
      details={details}
      heading={<ToolHeading icon={icon}>{heading}</ToolHeading>}
      trailing={<ActivityStatusBadge status={activity.status} />}
    >
      {children}
    </ToolResultCard>
  )
}

function FileFailureRow({ activity }: Pick<FileToolRowProps, "activity">) {
  const state = filePendingState(activity.name)
  if (!state) {
    return null
  }
  const failureMessage =
    typeof activity.result === "string" && activity.result.trim()
      ? activity.result
      : "The file action did not finish. No result was confirmed."
  return (
    <ToolResultCard
      ariaLabel={`${state.heading} ${activity.status === "denied" ? "declined" : "failed"}`}
      defaultOpen
      details={[{ label: "Action", value: state.heading }]}
      heading={<ToolHeading icon={state.icon}>{state.heading}</ToolHeading>}
      trailing={<ActivityStatusBadge status={activity.status} />}
    >
      {activity.status === "denied" ? (
        <DeclinedResult
          description="This file action was declined. Nothing was changed."
          reason={activity.decisionReason}
        />
      ) : (
        <Alert variant="destructive">
          <AlertTitle>What Went Wrong</AlertTitle>
          <AlertDescription className="whitespace-pre-wrap">{failureMessage}</AlertDescription>
        </Alert>
      )}
    </ToolResultCard>
  )
}

function FileContentBlock({
  mediaType,
  name,
  value,
}: {
  mediaType?: string | null
  name?: string | null
  value: string
}) {
  return (
    <div className="border-border overflow-hidden rounded-lg border">
      <p className="bg-muted/25 border-b px-3 py-2 text-xs font-medium">Content</p>
      <FileContentView content={value} mediaType={mediaType ?? null} name={name ?? null} />
    </div>
  )
}

function filePendingState(name: string) {
  if (name === LIST_FILES_TOOL_NAME) {
    return {
      heading: "Workspace Files",
      icon: FilesIcon,
      runningLabel: "Listing files…",
      waitingLabel: "Waiting to list files…",
    }
  }
  if (name === WRITE_FILE_TOOL_NAME) {
    return {
      heading: "Save File",
      icon: FilePlus2Icon,
      runningLabel: "Saving file…",
      waitingLabel: "Waiting to save file…",
    }
  }
  if (name === READ_FILE_TOOL_NAME) {
    return {
      heading: "Read File",
      icon: SearchIcon,
      runningLabel: "Reading file…",
      waitingLabel: "Waiting to read file…",
    }
  }
  if (name === UPSCALE_IMAGE_TOOL_NAME) {
    return {
      heading: imageToolHeading(name),
      icon: ImageIcon,
      runningLabel: "Upscaling image…",
      waitingLabel: "Waiting to upscale image…",
    }
  }
  if (name === IMAGE_MAP_TOOL_NAME) {
    return {
      heading: imageToolHeading(name),
      icon: ImageIcon,
      runningLabel: "Creating image map…",
      waitingLabel: "Waiting to create image map…",
    }
  }
  if (isImagePiecesTool(name)) {
    const layered = name === SPLIT_IMAGE_LAYERS_TOOL_NAME
    return {
      heading: imageToolHeading(name),
      icon: LayersIcon,
      runningLabel: layered ? "Splitting image into layers…" : "Cutting out objects…",
      waitingLabel: layered ? "Waiting to split image…" : "Waiting to cut out objects…",
    }
  }
  if (isImageOutputTool(name)) {
    return {
      heading: imageToolHeading(name),
      icon: ImageIcon,
      runningLabel: name === EDIT_IMAGE_TOOL_NAME ? "Editing image…" : "Generating image…",
      waitingLabel:
        name === EDIT_IMAGE_TOOL_NAME ? "Waiting to edit image…" : "Waiting to generate image…",
    }
  }
  return null
}

function imageApprovalBadge(name: string) {
  if (name === EDIT_IMAGE_TOOL_NAME) {
    return "Creates Edited Image"
  }
  if (name === UPSCALE_IMAGE_TOOL_NAME) {
    return "Creates Larger Image"
  }
  if (name === IMAGE_MAP_TOOL_NAME) {
    return "Creates Image Map"
  }
  if (name === VECTOR_IMAGE_TOOL_NAME) {
    return "Creates SVG and PNG Preview"
  }
  if (isImagePiecesTool(name)) {
    return name === SPLIT_IMAGE_LAYERS_TOOL_NAME
      ? "Creates 3 to 6 Images"
      : "Creates One Image per Object"
  }
  return "Creates New Image"
}

function imageToolHeading(name: string) {
  if (name === EDIT_IMAGE_TOOL_NAME) {
    return "Edit Image"
  }
  if (name === UPSCALE_IMAGE_TOOL_NAME) {
    return "Upscale Image"
  }
  if (name === IMAGE_MAP_TOOL_NAME) {
    return "Create Image Map"
  }
  if (name === VECTOR_IMAGE_TOOL_NAME) {
    return "Generate Vector Image"
  }
  if (name === SPLIT_IMAGE_LAYERS_TOOL_NAME) {
    return "Split Image into Layers"
  }
  if (isImagePiecesTool(name)) {
    return "Cut Out Objects"
  }
  if (name === VIDEO_TO_IMAGE_TOOL_NAME) {
    return "Generate Image from Video"
  }
  return "Generate Image"
}

function imageApprovalPrompt(name: string) {
  if (name === EDIT_IMAGE_TOOL_NAME) {
    return "The agent wants to edit a workspace image and save the result to workspace Files. Review the source image and prompt before approving."
  }
  if (name === UPSCALE_IMAGE_TOOL_NAME) {
    return "The agent wants to enlarge a workspace image and save the result to workspace Files. Review the source image and size before approving."
  }
  if (name === IMAGE_MAP_TOOL_NAME) {
    return "The agent wants to make a depth, surface, or object map of a workspace image and save it to workspace Files. Review the source image before approving."
  }
  if (name === VECTOR_IMAGE_TOOL_NAME) {
    return "The agent wants to generate an editable SVG with a PNG preview and save both to workspace Files. Review the prompt before approving."
  }
  if (name === SPLIT_IMAGE_LAYERS_TOOL_NAME) {
    return "The agent wants to split a workspace image into separate layers and save each to workspace Files. Review the source image before approving."
  }
  if (isImagePiecesTool(name)) {
    return "The agent wants to cut objects out of a workspace image and save each to workspace Files. Review the source image and objects before approving."
  }
  if (name === VIDEO_TO_IMAGE_TOOL_NAME) {
    return "The agent wants to create an image from a workspace video and save it to workspace Files. Review the source video and prompt before approving."
  }
  return "The agent wants to generate a new image and save it to workspace Files. Review the prompt before approving."
}
