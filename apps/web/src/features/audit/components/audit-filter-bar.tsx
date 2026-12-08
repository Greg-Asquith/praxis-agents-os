// apps/web/src/features/audit/components/audit-filter-bar.tsx

import { useEffect, useState } from "react"
import { CircleAlertIcon, RotateCcwIcon, SearchIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { DateRangePicker } from "@/components/ui/date-range-picker"
import { FilterMenu } from "@/components/ui/filter-menu"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  auditRangeDays,
  EMPTY_AUDIT_FILTERS,
  isAuditFilterEmpty,
  type AuditDateRange,
  type AuditFilterOption,
  type AuditFilters,
} from "@/features/audit/audit-filters"
import { SECURITY_EVENT_TYPES } from "@/features/audit/types"
import { formatDay } from "@/lib/days"
import { titleCaseToken } from "@/lib/format"

const ALL_FILTER_VALUE = "__all__"

const AUDIT_DATE_RANGE_OPTIONS: readonly { label: string; value: AuditDateRange }[] = [
  { label: "Today", value: "today" },
  { label: "Last 7 Days", value: "7" },
  { label: "Last 30 Days", value: "30" },
  { label: "All Time", value: "all" },
  { label: "Custom Range", value: "custom" },
]

export type SecurityFilters = {
  endpoint: string
  eventType: string
  ipAddress: string
  occurredAfter: string
  occurredBefore: string
  userEmail: string
}

export function AuditFilterBar({
  appOptions,
  filters,
  onFiltersChange,
  whoOptions,
}: {
  appOptions: readonly AuditFilterOption[]
  filters: AuditFilters
  onFiltersChange: (filters: AuditFilters) => void
  whoOptions: readonly AuditFilterOption[]
}) {
  const [searchText, setSearchText] = useState(filters.search)
  const [today] = useState(() => formatDay(new Date()))

  // Typing waits briefly before it reloads the log.
  useEffect(() => {
    if (searchText === filters.search) return
    const timer = window.setTimeout(() => {
      onFiltersChange({ ...filters, search: searchText })
    }, 300)
    return () => {
      window.clearTimeout(timer)
    }
  }, [filters, onFiltersChange, searchText])

  function updateFilter(changes: Partial<AuditFilters>) {
    onFiltersChange({ ...filters, search: searchText, ...changes })
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="relative min-w-56 flex-1">
        <SearchIcon
          aria-hidden="true"
          className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2"
        />
        <Input
          aria-label="Search the audit log"
          className="pl-8"
          onChange={(event) => {
            setSearchText(event.currentTarget.value)
          }}
          placeholder="Search by person, agent, app, or tool"
          type="search"
          value={searchText}
        />
      </div>
      <FilterMenu
        ariaLabel="Who"
        onChange={(who) => {
          updateFilter({ who })
        }}
        options={whoOptions}
        value={filters.who}
      />
      <FilterMenu
        ariaLabel="App"
        onChange={(app) => {
          updateFilter({ app })
        }}
        options={appOptions}
        value={filters.app}
      />
      <FilterMenu
        ariaLabel="Date range"
        onChange={(range) => {
          const previous = filters.range
          // Choosing the same range again keeps a custom range's days.
          if (range === previous) return
          // Custom Range starts from the days on screen, or the last 30 after All Time.
          const days =
            range === "custom" && previous !== "custom"
              ? auditRangeDays(previous === "all" ? "30" : previous)
              : null
          updateFilter({ range, customFrom: days?.from ?? "", customTo: days?.to ?? "" })
        }}
        options={AUDIT_DATE_RANGE_OPTIONS}
        value={filters.range}
      />
      {filters.range === "custom" ? (
        <DateRangePicker
          ariaLabel="Custom date range"
          latestDay={today}
          onChange={(days) => {
            updateFilter({ customFrom: days.from, customTo: days.to })
          }}
          value={{ from: filters.customFrom, to: filters.customTo }}
        />
      ) : null}
      <Button
        aria-pressed={filters.needsAttention}
        onClick={() => {
          updateFilter({ needsAttention: !filters.needsAttention })
        }}
        size="sm"
        type="button"
        variant={filters.needsAttention ? "secondary" : "outline"}
      >
        <CircleAlertIcon data-icon="inline-start" />
        Needs Attention
      </Button>
      {isAuditFilterEmpty({ ...filters, search: searchText }) ? null : (
        <Button
          onClick={() => {
            setSearchText("")
            onFiltersChange(EMPTY_AUDIT_FILTERS)
          }}
          size="sm"
          type="button"
          variant="ghost"
        >
          Clear Filters
        </Button>
      )}
    </div>
  )
}

export function SecurityFilterBar({
  filters,
  onFiltersChange,
}: {
  filters: SecurityFilters
  onFiltersChange: (filters: SecurityFilters) => void
}) {
  function updateFilter(field: keyof SecurityFilters, value: string) {
    onFiltersChange({ ...filters, [field]: value })
  }

  return (
    <div className="grid gap-3 lg:grid-cols-6">
      <FilterSelect
        label="Event"
        options={SECURITY_EVENT_TYPES}
        placeholder="All events"
        value={filters.eventType}
        onChange={(value) => {
          updateFilter("eventType", value)
        }}
      />
      <TextInput
        label="User email"
        placeholder="person@example.com"
        value={filters.userEmail}
        onChange={(value) => {
          updateFilter("userEmail", value)
        }}
      />
      <TextInput
        label="IP address"
        placeholder="127.0.0.1"
        value={filters.ipAddress}
        onChange={(value) => {
          updateFilter("ipAddress", value)
        }}
      />
      <TextInput
        label="Endpoint"
        placeholder="/api/v1/auth/login"
        value={filters.endpoint}
        onChange={(value) => {
          updateFilter("endpoint", value)
        }}
      />
      <DateTimeInput
        label="From"
        value={filters.occurredAfter}
        onChange={(value) => {
          updateFilter("occurredAfter", value)
        }}
      />
      <DateTimeInput
        label="To"
        value={filters.occurredBefore}
        onChange={(value) => {
          updateFilter("occurredBefore", value)
        }}
      />
      <div className="lg:col-span-6">
        <Button
          disabled={isSecurityFilterEmpty(filters)}
          onClick={() => {
            onFiltersChange({
              endpoint: "",
              eventType: "",
              ipAddress: "",
              occurredAfter: "",
              occurredBefore: "",
              userEmail: "",
            })
          }}
          size="sm"
          type="button"
          variant="outline"
        >
          <RotateCcwIcon data-icon="inline-start" />
          Reset
        </Button>
      </div>
    </div>
  )
}

function FilterSelect({
  label,
  onChange,
  options,
  placeholder,
  value,
}: {
  label: string
  onChange: (value: string) => void
  options: readonly string[]
  placeholder: string
  value: string
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <span className="text-sm leading-none font-medium">{label}</span>
      <Select
        value={value || ALL_FILTER_VALUE}
        onValueChange={(nextValue) => {
          onChange(!nextValue || nextValue === ALL_FILTER_VALUE ? "" : nextValue)
        }}
      >
        <SelectTrigger aria-label={label} className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent align="start">
          <SelectGroup>
            <SelectLabel>{label}</SelectLabel>
            <SelectItem value={ALL_FILTER_VALUE}>{placeholder}</SelectItem>
            {options.map((option) => (
              <SelectItem key={option} value={option}>
                {titleCaseToken(option, option)}
              </SelectItem>
            ))}
          </SelectGroup>
        </SelectContent>
      </Select>
    </div>
  )
}

function TextInput({
  label,
  onChange,
  placeholder,
  value,
}: {
  label: string
  onChange: (value: string) => void
  placeholder: string
  value: string
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <span className="text-sm leading-none font-medium">{label}</span>
      <Input
        aria-label={label}
        placeholder={placeholder}
        value={value}
        onChange={(event) => {
          onChange(event.currentTarget.value)
        }}
      />
    </div>
  )
}

function DateTimeInput({
  label,
  onChange,
  value,
}: {
  label: string
  onChange: (value: string) => void
  value: string
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <span className="text-sm leading-none font-medium">{label}</span>
      <Input
        aria-label={label}
        type="datetime-local"
        value={value}
        onChange={(event) => {
          onChange(event.currentTarget.value)
        }}
      />
    </div>
  )
}

function isSecurityFilterEmpty(filters: SecurityFilters) {
  return Object.values(filters).every((value) => value === "")
}
