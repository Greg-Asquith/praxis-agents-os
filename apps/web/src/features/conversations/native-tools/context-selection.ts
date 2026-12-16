// apps/web/src/features/conversations/native-tools/context-selection.ts

import { isNonNegativeInteger, isRecord, optionalString, parseList } from "@/lib/guards"

export const LIST_AVAILABLE_CONTEXT_TOOL_NAME = "list_available_context"
export const SET_ACTIVE_CONTEXT_TOOL_NAME = "set_active_context"

export type ContextAccount = {
  id: string
  name: string
  providerKey: string
  providerName: string
  connection: string | null
  isPersonal: boolean
  isReadOnly: boolean
  isSelected: boolean
}

export type ContextGroupOption = {
  id: string
  name: string
  accountNames: string[]
  isSelected: boolean
}

export type AvailableContextResult = {
  accounts: ContextAccount[]
  groups: ContextGroupOption[]
  totalAccounts: number
  totalGroups: number
}

export type UnavailableAccount = {
  name: string
  providerName: string
  reason: string | null
}

export type SelectedContextResult = {
  accounts: ContextAccount[]
  groupNames: string[]
  unavailable: UnavailableAccount[]
}

function parseAccount(value: unknown): ContextAccount | null {
  if (!isRecord(value)) return null
  const { id, name, provider, provider_name: providerName } = value
  if (
    typeof id !== "string" ||
    typeof name !== "string" ||
    typeof provider !== "string" ||
    typeof providerName !== "string"
  ) {
    return null
  }
  return {
    id,
    name,
    providerKey: provider,
    providerName,
    connection: optionalString(value["connection"]),
    isPersonal: value["personal"] === true,
    isReadOnly: value["read_only"] === true,
    isSelected: value["selected"] === true,
  }
}

function parseGroup(value: unknown): ContextGroupOption | null {
  if (!isRecord(value) || typeof value["id"] !== "string" || typeof value["name"] !== "string") {
    return null
  }
  const accountNames = parseList(value["accounts"], optionalString)
  if (!accountNames) return null
  return {
    id: value["id"],
    name: value["name"],
    accountNames,
    isSelected: value["selected"] === true,
  }
}

function parseUnavailable(value: unknown): UnavailableAccount | null {
  if (!isRecord(value)) return null
  const { name, provider_name: providerName } = value
  return typeof name === "string" && typeof providerName === "string"
    ? { name, providerName, reason: optionalString(value["reason"]) }
    : null
}

function parseName(value: unknown): string | null {
  return isRecord(value) ? optionalString(value["name"]) : null
}

/** Returns what the agent asked for, as the labelled filters that the card shows. */
export function availableContextFilters(args: unknown): { label: string; value: string }[] {
  if (!isRecord(args)) return []
  const search = optionalString(args["search"])
  const service = optionalString(args["provider"])
  return [
    ...(search ? [{ label: "Search", value: search }] : []),
    ...(service ? [{ label: "Service", value: service }] : []),
  ]
}

export function availableContextResult(value: unknown): AvailableContextResult | null {
  if (!isRecord(value)) return null
  const accounts = parseList(value["accounts"], parseAccount)
  const groups = parseList(value["groups"], parseGroup)
  const { total_accounts: totalAccounts, total_groups: totalGroups } = value
  if (
    !accounts ||
    !groups ||
    !isNonNegativeInteger(totalAccounts) ||
    !isNonNegativeInteger(totalGroups)
  ) {
    return null
  }
  return { accounts, groups, totalAccounts, totalGroups }
}

export function selectedContextResult(value: unknown): SelectedContextResult | null {
  if (!isRecord(value)) return null
  const accounts = parseList(value["accounts"], parseAccount)
  const groupNames = parseList(value["groups"], parseName)
  const unavailable = parseList(value["unavailable"], parseUnavailable)
  return accounts && groupNames && unavailable ? { accounts, groupNames, unavailable } : null
}
