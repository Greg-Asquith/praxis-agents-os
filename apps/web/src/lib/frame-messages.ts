// apps/web/src/lib/frame-messages.ts

import {
  EDITOR_BLOCKS,
  EDITOR_TABLE_ACTIONS,
  EDITOR_TOGGLES,
  type EditorCommand,
  type EditorFormats,
} from "@/lib/editor-commands"
import { isOneOf, isRecord } from "@/lib/guards"
import { MERGE_COLUMN } from "@/lib/merge-placeholder"

// The email frames run on their own opaque-origin routes, so every message is
// checked against the window it came from and a channel id the card picks.
export const EMAIL_EDITOR_FRAME_PATH = "/editor-frame.html"
export const EMAIL_PREVIEW_FRAME_PATH = "/preview-frame.html"

export type ParentMessage =
  | {
      type: "load"
      channel: string
      html: string
      readOnly: boolean
      // Mail merge columns, which turn placeholders into chips; null for an email.
      placeholders: string[] | null
    }
  | { type: "readOnly"; channel: string; value: boolean }
  | { type: "command"; channel: string; command: EditorCommand }
  | { type: "placeholders"; channel: string; columns: string[] }
  | { type: "insertPlaceholder"; channel: string; column: string }

export type FrameMessage =
  | { type: "ready" }
  | { type: "change"; html: string }
  | { type: "formats"; formats: EditorFormats }
  | { type: "height"; px: number }

type FrameMessageBody = Exclude<FrameMessage, { type: "ready" }>

const TOGGLES = new Set(EDITOR_TOGGLES)
const BLOCKS = new Set(EDITOR_BLOCKS)
const TABLE_ACTIONS = new Set(EDITOR_TABLE_ACTIONS)

// A message the card accepts from its frame, or null for anything else.
export function readFrameMessage(
  event: MessageEvent,
  frame: Window | null,
  channel: string
): FrameMessage | null {
  if (frame === null || event.source !== frame || !isRecord(event.data)) {
    return null
  }
  const data = event.data
  if (data["type"] === "ready") {
    return { type: "ready" }
  }
  if (data["channel"] !== channel) {
    return null
  }
  return frameMessageBody(data)
}

function frameMessageBody(data: Record<string, unknown>): FrameMessageBody | null {
  if (data["type"] === "change" && typeof data["html"] === "string") {
    return { type: "change", html: data["html"] }
  }
  if (data["type"] === "height" && typeof data["px"] === "number" && data["px"] >= 0) {
    return { type: "height", px: data["px"] }
  }
  if (data["type"] === "formats" && isRecord(data["formats"])) {
    return { type: "formats", formats: parseFormats(data["formats"]) }
  }
  return null
}

function parseFormats(value: Record<string, unknown>): EditorFormats {
  const flag = (key: string) => value[key] === true
  return {
    block: isOneOf(BLOCKS, value["block"]) ? value["block"] : "p",
    bold: flag("bold"),
    canRedo: flag("canRedo"),
    canUndo: flag("canUndo"),
    inTable: flag("inTable"),
    insertOrderedList: flag("insertOrderedList"),
    insertUnorderedList: flag("insertUnorderedList"),
    italic: flag("italic"),
    link: typeof value["link"] === "string" ? value["link"] : null,
    underline: flag("underline"),
  }
}

// A message the frame accepts from the card. The first load fixes the channel.
export function readParentMessage(
  event: MessageEvent,
  parent: Window,
  channel: string | null
): ParentMessage | null {
  if (event.source !== parent || !isRecord(event.data)) {
    return null
  }
  const data = event.data
  const messageChannel = data["channel"]
  if (typeof messageChannel !== "string" || (channel !== null && messageChannel !== channel)) {
    return null
  }
  if (data["type"] === "load" && typeof data["html"] === "string") {
    return {
      type: "load",
      channel: messageChannel,
      html: data["html"],
      readOnly: data["readOnly"] === true,
      placeholders: Array.isArray(data["placeholders"]) ? columnList(data["placeholders"]) : null,
    }
  }
  if (channel === null) {
    return null
  }
  if (data["type"] === "readOnly" && typeof data["value"] === "boolean") {
    return { type: "readOnly", channel, value: data["value"] }
  }
  if (data["type"] === "placeholders" && Array.isArray(data["columns"])) {
    return { type: "placeholders", channel, columns: columnList(data["columns"]) }
  }
  if (data["type"] === "insertPlaceholder" && isColumn(data["column"])) {
    return { type: "insertPlaceholder", channel, column: data["column"] }
  }
  const command = data["type"] === "command" ? parseCommand(data["command"]) : null
  return command ? { type: "command", channel, command } : null
}

function isColumn(value: unknown): value is string {
  return typeof value === "string" && MERGE_COLUMN.test(value)
}

function columnList(values: unknown[]): string[] {
  return values.filter(isColumn)
}

function parseCommand(value: unknown): EditorCommand | null {
  if (!isRecord(value)) {
    return null
  }
  const name = value["name"]
  if (isOneOf(TOGGLES, name) || name === "undo" || name === "redo") {
    return { name }
  }
  if (name === "block" && isOneOf(BLOCKS, value["value"])) {
    return { name, value: value["value"] }
  }
  if (name === "color" && typeof value["value"] === "string") {
    return { name, value: value["value"] }
  }
  if (name === "link" && typeof value["href"] === "string") {
    return { name, href: value["href"] }
  }
  if (name === "table" && isOneOf(TABLE_ACTIONS, value["action"])) {
    return { name, action: value["action"] }
  }
  return null
}
