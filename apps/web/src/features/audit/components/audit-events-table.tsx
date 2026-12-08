// apps/web/src/features/audit/components/audit-events-table.tsx

import { useMemo } from "react"
import type { OnChangeFn, PaginationState } from "@tanstack/react-table"
import { FileClockIcon } from "lucide-react"

import {
  ACTIVATABLE_ROW_CLASS_NAME,
  handleRowKeyDown,
} from "@/components/data-table/row-activation"
import {
  paginationStateFromServer,
  paginationStateToServer,
} from "@/components/data-table/server-state"
import {
  createAppColumnHelper,
  useAppTable,
  useCellContext,
  useHeaderContext,
} from "@/components/data-table/table"
import { Button } from "@/components/ui/button"
import { EmptyState } from "@/components/ui/empty-state"
import { ResponsiveList, ResponsiveListItem } from "@/components/ui/responsive-list"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import {
  presentAuditEvent,
  type AuditEventPresentation,
  type AuditPresentationContext,
} from "@/features/audit/audit-event-presentation"
import { AuditOutcome } from "@/features/audit/components/audit-outcome"
import type { AuditEvent } from "@/features/audit/types"
import { formatDateTime } from "@/lib/format"

type AuditRow = { event: AuditEvent; view: AuditEventPresentation }

const columnHelper = createAppColumnHelper<AuditRow>()

const AUDIT_COLUMNS = columnHelper.columns([
  columnHelper.accessor((row) => row.event.occurred_at, {
    id: "time",
    header: ({ header }) => <header.ColumnHeader />,
    cell: ({ getValue }) => (
      <span className="text-muted-foreground whitespace-nowrap tabular-nums">
        {formatDateTime(getValue())}
      </span>
    ),
    meta: { label: "Date and Time" },
  }),
  columnHelper.accessor((row) => row.view.who, {
    id: "who",
    header: ({ header }) => <header.ColumnHeader />,
    cell: ({ row }) => (
      <div className="flex max-w-56 min-w-0 flex-col">
        <span className="truncate">{row.original.view.who}</span>
        <span className="text-muted-foreground truncate text-xs">
          {row.original.view.whoDetail}
        </span>
      </div>
    ),
    meta: { label: "Who" },
  }),
  columnHelper.accessor((row) => row.view.what, {
    id: "what",
    header: ({ header }) => <header.ColumnHeader />,
    cell: ({ getValue }) => (
      <span className="block max-w-md truncate" title={getValue()}>
        {getValue()}
      </span>
    ),
    meta: { label: "What Happened" },
  }),
  columnHelper.accessor((row) => row.view.app, {
    id: "app",
    header: ({ header }) => <header.ColumnHeader />,
    meta: { label: "App" },
  }),
  columnHelper.accessor((row) => row.view.outcome, {
    id: "outcome",
    header: ({ header }) => <header.ColumnHeader />,
    cell: ({ row }) => <AuditOutcome view={row.original.view} />,
    meta: { label: "Outcome" },
  }),
])

export function AuditEventsTable({
  events,
  hasFilters,
  isFetching,
  limit,
  offset,
  onPageChange,
  onSelectEvent,
  presentationContext,
  total,
}: {
  events: AuditEvent[]
  hasFilters: boolean
  isFetching: boolean
  limit: number
  offset: number
  onPageChange: (offset: number) => void
  onSelectEvent: (eventId: string) => void
  presentationContext: AuditPresentationContext
  total: number
}) {
  const rows = useMemo(
    () => events.map((event) => ({ event, view: presentAuditEvent(event, presentationContext) })),
    [events, presentationContext]
  )
  const pagination = paginationStateFromServer({ limit, offset }, total)
  const table = useAppTable({
    columns: AUDIT_COLUMNS,
    data: rows,
    manualPagination: true,
    manualSorting: true,
    onPaginationChange: ((updater) => {
      const nextPagination = typeof updater === "function" ? updater(pagination) : updater
      onPageChange(paginationStateToServer(nextPagination).offset)
    }) satisfies OnChangeFn<PaginationState>,
    rowCount: total,
    state: { pagination },
  })

  if (events.length === 0) {
    return (
      <EmptyState
        description={
          isFetching
            ? "Fetching the latest events."
            : hasFilters
              ? "Try a wider date range, or clear the filters."
              : "Choose a longer date range to see older events."
        }
        icon={<FileClockIcon className="size-5" />}
        size="compact"
        title={
          isFetching
            ? "Loading the Audit Log"
            : hasFilters
              ? "Nothing Matches These Filters"
              : "Nothing in the Last 7 Days"
        }
      />
    )
  }

  return (
    <table.AppTable>
      <div className="flex flex-col gap-3">
        <ResponsiveList>
          {rows.map(({ event, view }) => (
            <ResponsiveListItem key={event.id}>
              <div className="flex min-w-0 flex-col gap-2">
                <div className="flex min-w-0 items-start justify-between gap-3">
                  <p className="min-w-0 font-medium wrap-break-word">{view.what}</p>
                  <AuditOutcome view={view} />
                </div>
                <p className="text-muted-foreground text-xs">
                  {[view.who, view.whoDetail, view.app, formatDateTime(event.occurred_at)].join(
                    " · "
                  )}
                </p>
                <Button
                  className="w-full"
                  onClick={() => {
                    onSelectEvent(event.detail_event_id)
                  }}
                  type="button"
                  variant="outline"
                >
                  View Details
                </Button>
              </div>
            </ResponsiveListItem>
          ))}
        </ResponsiveList>

        <div className="hidden md:block">
          <Table>
            <TableHeader>
              {table.getHeaderGroups().map((headerGroup) => (
                <TableRow key={headerGroup.id}>
                  {headerGroup.headers.map((header) => (
                    <table.AppHeader header={header} key={header.id}>
                      {() => <AuditHeaderCell />}
                    </table.AppHeader>
                  ))}
                </TableRow>
              ))}
            </TableHeader>
            <TableBody>
              {table.getRowModel().rows.map((row) => (
                <TableRow
                  className={ACTIVATABLE_ROW_CLASS_NAME}
                  key={row.id}
                  onClick={() => {
                    onSelectEvent(row.original.event.detail_event_id)
                  }}
                  onKeyDown={(keyboardEvent) => {
                    handleRowKeyDown(keyboardEvent, () => {
                      onSelectEvent(row.original.event.detail_event_id)
                    })
                  }}
                  tabIndex={0}
                >
                  {row.getVisibleCells().map((cell) => (
                    <table.AppCell cell={cell} key={cell.id}>
                      {() => <AuditBodyCell />}
                    </table.AppCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>

        <table.Pagination ariaLabel="Audit log pagination" total={total} />
      </div>
    </table.AppTable>
  )
}

function AuditHeaderCell() {
  const header = useHeaderContext()
  return header.isPlaceholder ? <TableHead /> : <header.ColumnHeader />
}

function AuditBodyCell() {
  const cell = useCellContext()
  return (
    <TableCell>
      <cell.FlexRender />
    </TableCell>
  )
}
