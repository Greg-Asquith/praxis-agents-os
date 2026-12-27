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

export function ArtifactTypeIcon({ className, type }: { className?: string; type: ArtifactType }) {
  const Icon = TYPE_ICONS[type]
  return <Icon aria-hidden="true" className={className} />
}

export function ArtifactTypeTile({
  size = "md",
  type,
}: {
  size?: "sm" | "md"
  type: ArtifactType
}) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "bg-muted/60 text-muted-foreground flex shrink-0 items-center justify-center rounded-md border",
        size === "sm" ? "size-9" : "size-10"
      )}
      data-artifact-type={type}
    >
      <ArtifactTypeIcon className="size-5" type={type} />
    </span>
  )
}
