// apps/web/src/integrations/google_drive/presenters/get-spreadsheet.tsx

import { GoogleSheetsSpreadsheetDetails } from "@/integrations/google_drive/components/spreadsheet-details"
import { parseSheetsSpreadsheet } from "@/integrations/google_drive/lib/sheets"
import { googleDriveProvider } from "@/integrations/google_drive/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"

export const googleSheetsGetSpreadsheetPresenter = defineIntegrationReadPresenter(
  googleDriveProvider,
  {
    ariaLabel: "Google Sheets spreadsheet details",
    emptyLabel: "No Google Sheets account returned this spreadsheet.",
    heading: "Google Sheets Spreadsheet",
    parseResult: parseSheetsSpreadsheet,
    progressLabel: "Getting spreadsheet…",
    render: (spreadsheet) => <GoogleSheetsSpreadsheetDetails spreadsheet={spreadsheet} />,
    tool: "google_drive_get_spreadsheet",
  }
)
