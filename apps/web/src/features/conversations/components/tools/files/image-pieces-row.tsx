// apps/web/src/features/conversations/components/tools/files/image-pieces-row.tsx

import { useQuery } from "@tanstack/react-query"
import { EyeIcon, EyeOffIcon, ImageOffIcon, Loader2Icon } from "lucide-react"
import { useState } from "react"

import { ToolResultCard } from "@/components/tool-ui/result-card"
import { ToolHeading } from "@/components/tool-ui/tool-heading"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { ActivityStatusBadge } from "@/features/conversations/components/tool-rows/tool-activity-status"
import { imageToolDisplay } from "@/features/conversations/components/tools/files/image-tool-display"
import { FileEntityRow } from "@/features/conversations/components/tools/files/file-entity-row"
import type { ToolActivity } from "@/features/conversations/message-parts"
import {
  imagePiecesResult,
  SPLIT_IMAGE_LAYERS_TOOL_NAME,
  type ImagePiece,
} from "@/features/conversations/native-tools/file-tools"
import { filePreviewQueryOptions } from "@/features/files/api/preview-file"
import { pluralize } from "@/lib/format"
import { cn } from "@/lib/utils"

// A grey check pattern, so transparent areas read as empty and not as white.
const TRANSPARENCY_GRID =
  "bg-[repeating-conic-gradient(var(--muted)_0_25%,transparent_0_50%)] bg-[length:16px_16px]"

export function ImagePiecesRow({ activity }: { activity: ToolActivity }) {
  const result = imagePiecesResult(activity.result)
  const [hidden, setHidden] = useState<ReadonlySet<string>>(() => new Set())
  if (!result) {
    return null
  }
  const layered = activity.name === SPLIT_IMAGE_LAYERS_TOOL_NAME
  const display = imageToolDisplay(activity.name)
  const noun = layered ? "Layer" : "Cut-Out"
  const countLabel = `${String(result.images.length)} ${pluralize(result.images.length, noun)}`

  function toggle(fileId: string) {
    setHidden((current) => {
      const next = new Set(current)
      if (!next.delete(fileId)) {
        next.add(fileId)
      }
      return next
    })
  }

  return (
    <ToolResultCard
      ariaLabel={layered ? "Image split into layers" : "Objects cut out of an image"}
      defaultOpen
      details={[
        { label: "Source Image", value: result.input_name },
        { label: layered ? "Layers" : "Cut-Outs", value: countLabel },
      ]}
      heading={<ToolHeading icon={display.icon}>{display.heading}</ToolHeading>}
      trailing={<ActivityStatusBadge status={activity.status} />}
    >
      <div className="grid min-w-0 gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] sm:items-start">
        {layered ? (
          <div
            aria-label="Preview of the visible layers"
            className={cn(
              "relative mx-auto aspect-square w-full max-w-sm overflow-hidden rounded-md border",
              TRANSPARENCY_GRID
            )}
            role="img"
          >
            {result.images
              .filter((image) => !hidden.has(image.file_id))
              .map((image) => (
                <PieceImage
                  className="absolute inset-0 size-full"
                  image={image}
                  key={image.file_id}
                />
              ))}
          </div>
        ) : (
          <div className="grid min-w-0 grid-cols-2 gap-2" role="list">
            {result.images.map((image) => (
              <figure
                className={cn(
                  "relative aspect-square min-w-0 overflow-hidden rounded-md border",
                  TRANSPARENCY_GRID
                )}
                key={image.file_id}
                role="listitem"
              >
                <PieceImage className="size-full" image={image} />
              </figure>
            ))}
          </div>
        )}
        {/* Front layer first, the order design tools list them in. */}
        <ul className="divide-border min-w-0 divide-y">
          {(layered ? result.images.toReversed() : result.images).map((image) => {
            const shown = !hidden.has(image.file_id)
            return (
              <li className="flex min-w-0 items-center gap-1 py-1" key={image.file_id}>
                {layered ? (
                  <Button
                    aria-label={`${shown ? "Hide" : "Show"} ${image.label}`}
                    aria-pressed={shown}
                    onClick={() => {
                      toggle(image.file_id)
                    }}
                    size="icon-sm"
                    type="button"
                    variant="ghost"
                  >
                    {shown ? <EyeIcon /> : <EyeOffIcon className="text-muted-foreground" />}
                  </Button>
                ) : null}
                <div className={cn("min-w-0 flex-1", !shown && "opacity-60")}>
                  <FileEntityRow
                    file={{
                      contentType: image.media_type,
                      fileId: image.file_id,
                      name: image.name,
                      sizeBytes: image.size_bytes,
                    }}
                  />
                </div>
                <Badge className="max-w-32 shrink-0 truncate" variant="secondary">
                  {image.label}
                </Badge>
              </li>
            )
          })}
        </ul>
      </div>
    </ToolResultCard>
  )
}

function PieceImage({ className, image }: { className: string; image: ImagePiece }) {
  const previewQuery = useQuery(filePreviewQueryOptions(image.file_id))
  const previewUrl = previewQuery.data?.preview.url
  if (!previewUrl) {
    return (
      <span
        className={cn(
          "text-muted-foreground flex flex-col items-center justify-center gap-1.5 text-xs",
          className
        )}
      >
        {previewQuery.isPending ? (
          <Loader2Icon
            aria-label={`Loading ${image.label}`}
            className="size-5 animate-spin motion-reduce:animate-none"
          />
        ) : (
          <>
            <ImageOffIcon className="size-5" />
            Preview unavailable
          </>
        )}
      </span>
    )
  }
  return (
    <img
      alt={image.label}
      className={cn("object-contain", className)}
      loading="lazy"
      src={previewUrl}
    />
  )
}
