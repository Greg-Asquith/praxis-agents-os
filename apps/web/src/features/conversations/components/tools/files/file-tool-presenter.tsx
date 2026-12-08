// apps/web/src/features/conversations/components/tools/files/file-tool-presenter.tsx

import { FileToolRow } from "@/features/conversations/components/tools/files/file-tool-row"
import {
  generateImageResult,
  imagePiecesResult,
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
} from "@/features/conversations/native-tools/file-tools"
import type { ToolActivity } from "@/features/conversations/message-parts"
import type { ToolRowPresenter } from "@/integrations/contract"

export const fileToolPresenter: ToolRowPresenter = {
  handlesApprovals: true,
  key: "file-tools",
  matches: fileToolRowMatches,
  render: ({ activity, approvalDecision, defaultOpen, label, ui }) => (
    <FileToolRow
      activity={activity}
      {...(approvalDecision ? { approvalDecision } : {})}
      defaultOpen={defaultOpen}
      label={label ?? activity.name}
      ui={ui ?? null}
    />
  ),
}

function fileToolRowMatches(activity: ToolActivity) {
  // Running and failed transcriptions keep the default row; only the saved transcript needs a card.
  if (activity.name === TRANSCRIBE_VIDEO_TOOL_NAME) {
    return activity.status === "completed" && transcribeVideoResult(activity.result) !== null
  }
  if (
    (activity.name === LIST_FILES_TOOL_NAME ||
      isImageOutputTool(activity.name) ||
      isImagePiecesTool(activity.name) ||
      activity.name === WRITE_FILE_TOOL_NAME ||
      activity.name === READ_FILE_TOOL_NAME) &&
    activity.status !== "completed"
  ) {
    return true
  }
  if (activity.name === LIST_FILES_TOOL_NAME) {
    return listFilesResult(activity.result) !== null
  }
  if (isImageOutputTool(activity.name)) {
    return generateImageResult(activity.result) !== null
  }
  if (isImagePiecesTool(activity.name)) {
    return imagePiecesResult(activity.result) !== null
  }
  if (activity.name === WRITE_FILE_TOOL_NAME) {
    return writeFileResult(activity.result) !== null
  }
  if (activity.name === READ_FILE_TOOL_NAME) {
    return (
      readFileUrlResult(activity.result) !== null ||
      readFileContentResult(activity.result) !== null ||
      readFileStatusResult(activity.result) !== null ||
      readFileImageResult(activity.result) !== null
    )
  }
  return false
}
