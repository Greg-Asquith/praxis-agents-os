// apps/web/src/features/conversations/components/tools/files/image-tool-display.ts

import { ImageIcon, LayersIcon, ScissorsIcon, type LucideIcon } from "lucide-react"

import {
  CUT_OUT_OBJECTS_TOOL_NAME,
  EDIT_IMAGE_TOOL_NAME,
  IMAGE_MAP_TOOL_NAME,
  IMAGE_TOOL_NAME,
  SPLIT_IMAGE_LAYERS_TOOL_NAME,
  UPSCALE_IMAGE_TOOL_NAME,
  VECTOR_IMAGE_TOOL_NAME,
  VIDEO_TO_IMAGE_TOOL_NAME,
} from "@/features/conversations/native-tools/file-tools"

type ImageToolDisplay = {
  approvalBadge: string
  approvalPrompt: string
  heading: string
  icon: LucideIcon
  runningLabel: string
  waitingLabel: string
}

const GENERATE_IMAGE_DISPLAY: ImageToolDisplay = {
  approvalBadge: "Creates New Image",
  approvalPrompt:
    "The agent wants to generate a new image and save it to workspace Files. Review the prompt before approving.",
  heading: "Generate Image",
  icon: ImageIcon,
  runningLabel: "Generating image…",
  waitingLabel: "Waiting to generate image…",
}

const IMAGE_TOOL_DISPLAY: Partial<Record<string, ImageToolDisplay>> = {
  [IMAGE_TOOL_NAME]: GENERATE_IMAGE_DISPLAY,
  [EDIT_IMAGE_TOOL_NAME]: {
    approvalBadge: "Creates Edited Image",
    approvalPrompt:
      "The agent wants to edit a workspace image and save the result to workspace Files. Review the source image and prompt before approving.",
    heading: "Edit Image",
    icon: ImageIcon,
    runningLabel: "Editing image…",
    waitingLabel: "Waiting to edit image…",
  },
  [VIDEO_TO_IMAGE_TOOL_NAME]: {
    ...GENERATE_IMAGE_DISPLAY,
    approvalPrompt:
      "The agent wants to create an image from a workspace video and save it to workspace Files. Review the source video and prompt before approving.",
    heading: "Generate Image from Video",
  },
  [UPSCALE_IMAGE_TOOL_NAME]: {
    approvalBadge: "Creates Larger Image",
    approvalPrompt:
      "The agent wants to enlarge a workspace image and save the result to workspace Files. Review the source image and size before approving.",
    heading: "Upscale Image",
    icon: ImageIcon,
    runningLabel: "Upscaling image…",
    waitingLabel: "Waiting to upscale image…",
  },
  [IMAGE_MAP_TOOL_NAME]: {
    approvalBadge: "Creates Image Map",
    approvalPrompt:
      "The agent wants to make a depth, surface, or object map of a workspace image and save it to workspace Files. Review the source image before approving.",
    heading: "Create Image Map",
    icon: ImageIcon,
    runningLabel: "Creating image map…",
    waitingLabel: "Waiting to create image map…",
  },
  [VECTOR_IMAGE_TOOL_NAME]: {
    ...GENERATE_IMAGE_DISPLAY,
    approvalBadge: "Creates SVG and PNG Preview",
    approvalPrompt:
      "The agent wants to generate an editable SVG with a PNG preview and save both to workspace Files. Review the prompt before approving.",
    heading: "Generate Vector Image",
  },
  [SPLIT_IMAGE_LAYERS_TOOL_NAME]: {
    approvalBadge: "Creates 3 to 6 Images",
    approvalPrompt:
      "The agent wants to split a workspace image into separate layers and save each to workspace Files. Review the source image before approving.",
    heading: "Split Image into Layers",
    icon: LayersIcon,
    runningLabel: "Splitting image into layers…",
    waitingLabel: "Waiting to split image…",
  },
  [CUT_OUT_OBJECTS_TOOL_NAME]: {
    approvalBadge: "Creates One Image per Object",
    approvalPrompt:
      "The agent wants to cut objects out of a workspace image and save each to workspace Files. Review the source image and objects before approving.",
    heading: "Cut Out Objects",
    icon: ScissorsIcon,
    runningLabel: "Cutting out objects…",
    waitingLabel: "Waiting to cut out objects…",
  },
}

export function imageToolDisplay(name: string): ImageToolDisplay {
  return IMAGE_TOOL_DISPLAY[name] ?? GENERATE_IMAGE_DISPLAY
}
