// apps/web/src/features/artifacts/components/artifact-type-tile.tsx

import {
  FileCode2Icon,
  FileTextIcon,
  ImageIcon,
  LayoutGridIcon,
  TableIcon,
  WorkflowIcon,
} from "lucide-react"

import type { ArtifactType } from "@/features/artifacts/types"
import { cn } from "@/lib/utils"

const TYPE_ICONS = {
  csv: TableIcon,
  html: FileCode2Icon,
  "image-ref": ImageIcon,
  markdown: FileTextIcon,
  mermaid: WorkflowIcon,
  widget: LayoutGridIcon,
} satisfies Record<ArtifactType, typeof FileCode2Icon>

export function ArtifactTypeTile({
  size = "md",
  type,
}: {
  size?: "sm" | "md" | "lg"
  type: ArtifactType
}) {
  const Icon = TYPE_ICONS[type]
  return (
    <span
      aria-hidden="true"
      className={cn(
        "bg-muted/60 text-muted-foreground flex shrink-0 items-center justify-center rounded-md border",
        { sm: "size-9", md: "size-10", lg: "size-14 rounded-lg" }[size]
      )}
      data-artifact-type={type}
    >
      <Icon className={size === "lg" ? "size-6" : "size-5"} />
    </span>
  )
}
