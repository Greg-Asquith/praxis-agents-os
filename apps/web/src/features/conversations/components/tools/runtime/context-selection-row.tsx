// apps/web/src/features/conversations/components/tools/runtime/context-selection-row.tsx

import type { ReactNode } from "react"
import { Layers3Icon, Link2Icon, PlugZapIcon } from "lucide-react"

import { ToolHeading } from "@/components/tool-ui/tool-heading"
import { ToolResultCard, type ToolResultDetail } from "@/components/tool-ui/result-card"
import { Badge } from "@/components/ui/badge"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import type {
  AvailableContextResult,
  ContextAccount,
  ContextGroupOption,
  SelectedContextResult,
  UnavailableAccount,
} from "@/features/conversations/native-tools/context-selection"
import { ProviderMark } from "@/features/integrations/components/provider-mark"
import { formatIntegrationResourceValue } from "@/features/integrations/format"
import { pluralize } from "@/lib/format"
import { cn } from "@/lib/utils"

const UNAVAILABLE_LABELS: Record<string, string> = {
  connection_needs_credential: "Needs Reconnecting",
  connection_needs_reauth: "Needs Reconnecting",
  resource_disabled: "Turned Off",
}

export function SelectedContextRow({
  defaultOpen,
  result,
}: {
  defaultOpen: boolean
  result: SelectedContextResult
}) {
  const { accounts, groupNames, unavailable } = result
  const names = uniqueList(accounts.map(accountName))
  const serviceNames = [...new Set(accounts.map((account) => account.providerName))]
  const services = serviceNames.join(", ")
  const [firstProviderKey, ...otherProviderKeys] = new Set(
    accounts.map((account) => account.providerKey)
  )
  const isPersonal = accounts.some((account) => account.isPersonal)
  return (
    <ToolResultCard
      ariaLabel={`Selected ${[...groupNames, names].join(", ")}`}
      defaultOpen={defaultOpen}
      details={[
        ...(groupNames.length > 0
          ? [{ label: "Context Group", value: groupNames.join(", ") }]
          : []),
        { label: pluralize(accounts.length, "Account"), value: names },
        {
          label: pluralize(serviceNames.length, "Service"),
          summary: false,
          value: services,
        },
        {
          label: "Applies To",
          summary: false,
          value: "This conversation, until you change it in the context picker",
        },
      ]}
      heading={
        firstProviderKey && otherProviderKeys.length === 0 ? (
          <span className="inline-flex min-w-0 items-center gap-2">
            <ProviderMark className="shrink-0" providerKey={firstProviderKey} />
            <span className="truncate">Select Account</span>
          </span>
        ) : (
          <ToolHeading icon={Link2Icon}>Select Account</ToolHeading>
        )
      }
      trailing={
        <span className="flex shrink-0 items-center gap-1.5 pr-1.5">
          {isPersonal ? <Badge variant="secondary">Personal</Badge> : null}
          {unavailable.length > 0 ? (
            <Badge variant="warning">{String(unavailable.length)} Not Available</Badge>
          ) : (
            <Badge className={cn(isPersonal && "hidden sm:inline-flex")} variant="success">
              Selected
            </Badge>
          )}
        </span>
      }
      {...(groupNames.length > 0 ? {} : { summary: `${names} · ${services}` })}
    >
      <ContextTable
        accounts={accounts}
        groups={[]}
        label="Selected accounts"
        unavailable={unavailable}
      />
    </ToolResultCard>
  )
}

export function AvailableContextRow({
  defaultOpen,
  filters,
  result,
}: {
  defaultOpen: boolean
  filters: ToolResultDetail[]
  result: AvailableContextResult
}) {
  const { accounts, groups, totalAccounts, totalGroups } = result
  const found = [
    ...(totalAccounts > 0
      ? [`${String(totalAccounts)} ${pluralize(totalAccounts, "Account")}`]
      : []),
    ...(totalGroups > 0
      ? [`${String(totalGroups)} ${pluralize(totalGroups, "Context Group")}`]
      : []),
  ]
  const listed = accounts.length + groups.length
  const total = totalAccounts + totalGroups
  const services = uniqueList(accounts.map((account) => account.providerName))
  const summary =
    filters.map((filter) => `${filter.label}: ${filter.value}`).join(" · ") ||
    services ||
    "No connected accounts to choose from"
  return (
    <ToolResultCard
      ariaLabel={`List Accounts: ${found.join(", ") || "none found"}`}
      defaultOpen={defaultOpen}
      details={[
        ...filters,
        { label: "Found", value: found.join(", ") },
        ...(listed < total
          ? [
              {
                label: "Listed",
                value: `The first ${String(listed)}. To use another, ask for it by name.`,
              },
            ]
          : []),
        ...groups.map((group) => ({
          label: `Accounts in ${group.name}`,
          value: group.accountNames.join(", "),
        })),
      ]}
      expandable={found.length > 0}
      heading={<ToolHeading icon={Link2Icon}>List Accounts</ToolHeading>}
      summary={summary}
      trailing={
        <Badge className="mr-1.5" variant="outline">
          {listed < total
            ? `First ${String(listed)} of ${String(total)}`
            : (found[0] ?? "None Found")}
        </Badge>
      }
    >
      <ContextTable
        accounts={accounts}
        groups={groups}
        label="Accounts you can use"
        unavailable={[]}
      />
    </ToolResultCard>
  )
}

function ContextTable({
  accounts,
  groups,
  label,
  unavailable,
}: {
  accounts: ContextAccount[]
  groups: ContextGroupOption[]
  label: string
  unavailable: UnavailableAccount[]
}) {
  return (
    <Table aria-label={label} className="table-fixed">
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead>Account</TableHead>
          <TableHead className="hidden w-1/3 sm:table-cell">Service</TableHead>
          <TableHead className={cn("sm:w-48", unavailable.length > 0 ? "w-40" : "w-28")}>
            <span className="sr-only">Status</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {unavailable.map((account, index) => (
          <ContextTableRow
            icon={<PlugZapIcon aria-hidden className="text-muted-foreground size-4 shrink-0" />}
            key={`${account.name}:${String(index)}`}
            name={account.name}
            service={account.providerName}
          >
            <Badge variant="warning">
              {UNAVAILABLE_LABELS[account.reason ?? ""] ?? "Not Available"}
            </Badge>
          </ContextTableRow>
        ))}
        {groups.map((group) => (
          <ContextTableRow
            icon={<Layers3Icon aria-hidden className="text-muted-foreground size-4 shrink-0" />}
            key={group.id}
            name={group.name}
            service={`Context Group · ${String(group.accountNames.length)} ${pluralize(group.accountNames.length, "account")}`}
          >
            {group.isSelected ? <Badge variant="success">Selected</Badge> : null}
          </ContextTableRow>
        ))}
        {accounts.map((account) => (
          <ContextTableRow
            icon={<ProviderMark className="shrink-0" providerKey={account.providerKey} />}
            key={account.id}
            name={accountName(account)}
            service={serviceLabel(account)}
          >
            {account.isPersonal ? <Badge variant="secondary">Personal</Badge> : null}
            {account.isReadOnly ? <Badge variant="outline">Read Only</Badge> : null}
            {account.isSelected ? <Badge variant="success">Selected</Badge> : null}
          </ContextTableRow>
        ))}
      </TableBody>
    </Table>
  )
}

function ContextTableRow({
  children,
  icon,
  name,
  service,
}: {
  children: ReactNode
  icon: ReactNode
  name: string
  service: string
}) {
  return (
    <TableRow>
      <TableCell>
        <span className="flex min-w-0 items-center gap-2">
          {icon}
          <span className="min-w-0">
            <span className="block truncate" title={name}>
              {name}
            </span>
            <span className="text-muted-foreground block truncate text-xs sm:hidden">
              {service}
            </span>
          </span>
        </span>
      </TableCell>
      <TableCell className="text-muted-foreground hidden sm:table-cell">
        <span className="block truncate" title={service}>
          {service}
        </span>
      </TableCell>
      <TableCell>
        <span className="flex flex-wrap justify-end gap-1">{children}</span>
      </TableCell>
    </TableRow>
  )
}

// The connection tells two sign-ins apart, unless it only repeats the account.
function serviceLabel({ connection, name, providerName }: ContextAccount) {
  return connection && connection !== name && connection !== providerName
    ? `${providerName} · ${connection}`
    : providerName
}

function accountName(account: ContextAccount) {
  return formatIntegrationResourceValue(account.providerKey, account.name)
}

function uniqueList(values: string[]) {
  return [...new Set(values)].join(", ")
}
