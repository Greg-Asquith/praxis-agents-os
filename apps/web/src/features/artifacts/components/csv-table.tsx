// apps/web/src/features/artifacts/components/csv-table.tsx

import { parseCsv } from "@/lib/csv"
import { cn } from "@/lib/utils"

// Shows the first rows of a CSV file, with the first row as headings.
export function CsvTable({
  className,
  content,
  maxRows = 100,
}: {
  className?: string
  content: string
  maxRows?: number
}) {
  const rows = withStableIds(parseCsv(content, maxRows + 1))
  const headings = rows[0]?.values ?? []
  const body = rows.slice(1)
  return (
    <div className={cn("overflow-auto", className)}>
      <table className="w-full min-w-max text-sm">
        <thead className="bg-muted/70 sticky top-0">
          <tr>
            {headings.map((heading) => (
              <th className="border-b px-3 py-2 text-left font-medium" key={heading.id}>
                {heading.value}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {body.map((row) => (
            <tr className="even:bg-muted/30 border-b last:border-b-0" key={row.id}>
              {row.values.map((cell) => (
                <td className="px-3 py-2 align-top" key={cell.id}>
                  {cell.value}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function withStableIds(rows: string[][]) {
  const rowOccurrences = new Map<string, number>()
  return rows.map((row) => {
    const rowKey = row.join("\u0000")
    const rowOccurrence = rowOccurrences.get(rowKey) ?? 0
    rowOccurrences.set(rowKey, rowOccurrence + 1)
    const cellOccurrences = new Map<string, number>()
    return {
      id: `${rowKey}:${String(rowOccurrence)}`,
      values: row.map((value) => {
        const occurrence = cellOccurrences.get(value) ?? 0
        cellOccurrences.set(value, occurrence + 1)
        return { id: `${value}:${String(occurrence)}`, value }
      }),
    }
  })
}
