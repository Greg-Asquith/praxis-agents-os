// apps/web/src/integrations/sharepoint/presenters/update-file.tsx

import { sharePointUpdateFileArgs } from "@/integrations/sharepoint/lib/write-args"
import { sharePointWritePresenter } from "@/integrations/sharepoint/presenters/write-presenter"

export const sharePointUpdateFilePresenter = sharePointWritePresenter({
  tool: "sharepoint_update_file",
  copy: { verb: "Update", object: "file", effect: "replaced" },
  approval: { approveLabel: "Approve & Replace", title: "Review file before replacing" },
  parseArgs: sharePointUpdateFileArgs,
  prompt:
    "SharePoint keeps the previous version. If someone changes the file first, nothing is replaced.",
})
