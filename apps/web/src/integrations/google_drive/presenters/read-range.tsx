// apps/web/src/integrations/google_drive/presenters/read-range.tsx

import { GoogleSheetsRangeTable } from "@/integrations/google_drive/components/range-table"
import { parseSheetsRange } from "@/integrations/google_drive/lib/sheets"
import { googleDriveProvider } from "@/integrations/google_drive/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"
import { compactDetails, stringDetail } from "@/integrations/tool-details"

export const googleSheetsReadRangePresenter = defineIntegrationReadPresenter(googleDriveProvider, {
  ariaLabel: "Google Sheets range",
  details: (args) => compactDetails([stringDetail(args, "range", "Range")]),
  emptyLabel: "No Google Sheets account returned this range.",
  heading: "Read Google Sheets Range",
  parseResult: parseSheetsRange,
  progressLabel: "Reading cells…",
  render: (range) => <GoogleSheetsRangeTable range={range} />,
  tool: "google_drive_read_spreadsheet_range",
})
